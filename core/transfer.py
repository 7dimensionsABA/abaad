"""نقل طفل بين المراكز.

- المركز الجديد يطلب النقل بجوال ولي الأمر وتاريخ ميلاد الطفل.
- ولي الأمر يوافق من رابط (آخر 4 أرقام من جواله) ويختار الأقسام التي تُنقل.
- يُنشأ ملف جديد في المركز الجديد بنسخة من الأقسام المختارة.
- الملف القديم يبقى في مركزه أرشيفاً للقراءة فقط حتى تاريخ النقل، ولا يرى المركز القديم أي شيء بعده.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import invites as I
from .models import (AuditLog, BehaviorPlan, BehaviorRecord, Child, ChildTransfer, CommBoard, DevelopmentalHistory,
                     Diagnosis, Goal, IEP, PreferenceAssessment, ServiceRecord, Session, User)

TRANSFER_HOURS = 72
MAX_ATTEMPTS = 5

SECTIONS = [
    ("history", "السجل النمائي والتشخيصات والخدمات السابقة"),
    ("assessment", "تقييمات المهارات (ما يتقنه الطفل)"),
    ("goals", "الخطة الفردية والأهداف"),
    ("sessions", "سجل الجلسات ونتائج المحاولات"),
    ("behavior", "خطط السلوك وسجلاته"),
    ("prefs", "تقييمات التفضيل ولوحة التواصل"),
]
SECTION_KEYS = [k for k, _ in SECTIONS]

CONSENT_TEXT = ("أوافق على نقل ملف طفلي المحدد أعلاه إلى المركز الجديد على منصة أبعاد. أفهم أن الأقسام التي اخترتها تُنسخ إلى "
                "المركز الجديد، وأن المركز السابق يحتفظ بسجلاته حتى تاريخ النقل للقراءة فقط ولا يرى أي بيانات تُسجَّل بعده.")


def child_phones(child):
    phones = {I.normalize_phone(child.guardian_phone)}
    phones |= {I.normalize_phone(p.phone) for p in child.parents.all()}
    phones.discard("")
    return phones


def find_child(phone, birth_date, exclude_center):
    """الملف المطابق في مركز آخر: نفس تاريخ الميلاد ونفس جوال ولي الأمر. لا نخمّن عند التكرار."""
    phone = I.normalize_phone(phone)
    if not phone or not birth_date:
        return None
    qs = (Child.objects.filter(is_active=True, transferred_at__isnull=True, birth_date=birth_date,
                               center__is_active=True).exclude(center=exclude_center).prefetch_related("parents"))
    found = [c for c in qs if phone in child_phones(c)]
    return found[0] if len(found) == 1 else None


def parent_email(child):
    for p in child.parents.all():
        if p.email and p.is_active:
            return p.email
    return ""


def new_link(tr):
    """رمز جديد مع كل إرسال؛ الروابط السابقة تبطل."""
    raw, h = I.new_token()
    tr.token_hash, tr.sent_at = h, timezone.now()
    tr.expires_at = tr.sent_at + timedelta(hours=TRANSFER_HOURS)
    tr.attempts = 0
    tr.save(update_fields=["token_hash", "sent_at", "expires_at", "attempts"])
    return raw


def message(tr, link):
    first = tr.from_child.name.split()[0] if tr.from_child.name else ""
    return (f"مرحباً،\n{tr.to_center.name} يطلب نقل ملف {first} إليه على منصة أبعاد.\n"
            f"راجع الطلب واختر ما يُنقل، ثم وافق أو ارفض من هذا الرابط (صالح {TRANSFER_HOURS} ساعة):\n{link}")


# ---------------------------------------------------------------- النسخ
def _clone(obj, **over):
    """نسخة من السجل بكل حقوله، مع الإبقاء على تواريخه الأصلية. over بأسماء الأعمدة (مثل child_id)."""
    M = type(obj)
    data = {f.attname: getattr(obj, f.attname) for f in M._meta.concrete_fields if not f.primary_key}
    data.update(over)
    new = M(**data)
    new.save()
    keep = {f.attname: getattr(obj, f.attname) for f in M._meta.concrete_fields
            if getattr(f, "auto_now", False) or getattr(f, "auto_now_add", False)}
    if keep:
        M.objects.filter(pk=new.pk).update(**keep)
    return new


def _copy_sections(old, new, sections):
    sess_map, goal_map, target_map = {}, {}, {}
    if "history" in sections:
        h = DevelopmentalHistory.objects.filter(child=old).first()
        if h:
            _clone(h, child_id=new.pk)
        for d in Diagnosis.objects.filter(child=old):
            _clone(d, child_id=new.pk)
        for s in ServiceRecord.objects.filter(child=old):
            _clone(s, child_id=new.pk)
    if "assessment" in sections:
        for a in old.assessments.all():
            na = _clone(a, child_id=new.pk)
            for it in a.items.all():
                _clone(it, assessment_id=na.pk)
    if "sessions" in sections:
        for s in Session.objects.filter(child=old):
            sess_map[s.pk] = _clone(s, child_id=new.pk).pk
    if "goals" in sections:
        iep_map = {i.pk: _clone(i, child_id=new.pk).pk for i in IEP.objects.filter(child=old)}
        for g in Goal.objects.filter(child=old):
            ng = _clone(g, child_id=new.pk, iep_id=iep_map.get(g.iep_id))
            goal_map[g.pk] = ng.pk
            for t in g.targets.all():
                target_map[t.pk] = _clone(t, goal_id=ng.pk).pk
            for p in g.probes.all():
                _clone(p, goal_id=ng.pk)
        if "sessions" in sections:
            for g in Goal.objects.filter(child=old):
                for tr in g.trials.all():
                    _clone(tr, goal_id=goal_map[g.pk], session_id=sess_map.get(tr.session_id),
                           target_id=target_map.get(tr.target_id))
    if "behavior" in sections:
        for p in BehaviorPlan.objects.filter(child=old):
            # الخطة تُراجع وتُعتمد من جديد في المركز الجديد
            _clone(p, child_id=new.pk, status="draft", approved_by_id=None, approved_at=None)
        for r in BehaviorRecord.objects.filter(child=old):
            _clone(r, child_id=new.pk, session_id=sess_map.get(r.session_id))
    if "prefs" in sections:
        for a in PreferenceAssessment.objects.filter(child=old):
            _clone(a, child_id=new.pk)
        b = CommBoard.objects.filter(child=old).first()
        if b:
            nb = _clone(b, child_id=new.pk)
            for c in b.cards.all():
                _clone(c, board_id=nb.pk)


@transaction.atomic
def perform(tr, sections, ip=None):
    """ينفذ النقل بعد موافقة ولي الأمر. يعيد الملف الجديد."""
    tr = ChildTransfer.objects.select_for_update().get(pk=tr.pk)
    old = Child.objects.select_for_update().get(pk=tr.from_child_id)
    if tr.status != "pending" or old.transferred_at:
        raise ValueError("already handled")
    sections = [k for k in SECTION_KEYS if k in sections]
    now = timezone.now()
    new = Child.objects.create(center=tr.to_center, name=old.name, birth_date=old.birth_date, gender=old.gender,
                               diagnosis=old.diagnosis, school=old.school, guardian_name=old.guardian_name,
                               guardian_phone=old.guardian_phone)
    _copy_sections(old, new, sections)
    for p in old.parents.all():
        new.parents.add(p)
        # ولي الأمر يتبع المركز الجديد إن لم يبق له طفل نشط في مركز آخر
        if p.center_id != tr.to_center_id and not p.parent_children.filter(is_active=True).exclude(center=tr.to_center).exclude(pk=old.pk).exists():
            p.center = tr.to_center
            p.save(update_fields=["center"])
    old.is_active, old.transferred_at, old.transferred_to = False, now, tr.to_center
    old.save(update_fields=["is_active", "transferred_at", "transferred_to"])
    tr.status, tr.new_child, tr.sections, tr.decided_at, tr.decided_ip, tr.token_hash = "accepted", new, sections, now, ip, ""
    tr.save(update_fields=["status", "new_child", "sections", "decided_at", "decided_ip", "token_hash"])
    AuditLog.objects.create(center=tr.from_center, action="child_transfer_out", target=old.name[:200],
                            detail=f"إلى {tr.to_center.name} · " + "، ".join(sections))
    AuditLog.objects.create(center=tr.to_center, action="child_transfer_in", target=new.name[:200],
                            detail=f"من مركز آخر · " + "، ".join(sections))
    from .services import notify
    labels = dict(SECTIONS)
    for u in User.objects.filter(center=tr.from_center, role="center_admin", is_active=True):
        notify(u, f"نُقل ملف {old.name} إلى مركز آخر بموافقة ولي الأمر. يبقى سجله عندكم للقراءة فقط.", f"/children/{old.pk}/")
    if tr.requested_by:
        notify(tr.requested_by, f"وافق ولي الأمر على نقل {new.name}: " + "، ".join(labels[k] for k in sections),
               f"/children/{new.pk}/")
    return new
