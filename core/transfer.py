"""نقل طفل بين المراكز أو مشاركته معها.

- نقل: ملف جديد في المركز الجديد بالأقسام المختارة، والقديم أرشيف للقراءة فقط.
- مشاركة: ملف واحد يعمل عليه المركزان، ويوقفها ولي الأمر أو المركز الشريك.
- يبدؤه المركز الجديد (بجوال ولي الأمر وتاريخ الميلاد) ويوافق ولي الأمر من رابط،
  أو يبدؤه ولي الأمر من حسابه برمز المركز ويقبله المركز.
- المركز الجديد يطلب النقل بجوال ولي الأمر وتاريخ ميلاد الطفل.
- ولي الأمر يوافق من رابط (آخر 4 أرقام من جواله) ويختار الأقسام التي تُنقل.
- يُنشأ ملف جديد في المركز الجديد بنسخة من الأقسام المختارة.
- الملف القديم يبقى في مركزه أرشيفاً للقراءة فقط حتى تاريخ النقل، ولا يرى المركز القديم أي شيء بعده.
"""
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import invites as I
from .models import (AuditLog, BehaviorPlan, BehaviorRecord, Center, Child, ChildShare, ChildTransfer, CommBoard, DevelopmentalHistory,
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

SHARE_CONSENT_TEXT = ("أوافق على مشاركة ملف طفلي المحدد أعلاه مع المركز المذكور على منصة أبعاد، فيطّلع فريقه على الملف كاملاً ويسجّل عليه "
                      "بجانب المركز الحالي. أستطيع إيقاف المشاركة في أي وقت من حسابي، ويبقى ما سجّله المركز الشريك في الملف.")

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
                               center__is_active=True).exclude(center=exclude_center)
          .exclude(shares__center=exclude_center, shares__is_active=True).prefetch_related("parents"))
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


def center_code(center):
    """رمز قصير يعطيه المركز لأولياء الأمور ليرسلوا له طلب نقل أو مشاركة."""
    if not center.share_code:
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        while True:
            code = "AB-" + "".join(secrets.choice(alphabet) for _ in range(5))
            if not Center.objects.filter(share_code=code).exists():
                break
        center.share_code = code
        center.save(update_fields=["share_code"])
    return center.share_code


def find_center(code):
    code = (code or "").strip().upper().replace(" ", "")
    if code and not code.startswith("AB-"):
        code = "AB-" + code.removeprefix("AB")
    return Center.objects.filter(share_code=code, is_active=True).first() if code else None


def active_share(child, center):
    return ChildShare.objects.filter(child=child, center=center, is_active=True).first()


def message(tr, link):
    first = tr.from_child.name.split()[0] if tr.from_child.name else ""
    if tr.mode == "share":
        return (f"مرحباً،\n{tr.to_center.name} يطلب مشاركة ملف {first} معه على منصة أبعاد ليعمل الفريقان على نفس الملف.\n"
                f"راجع الطلب ثم وافق أو ارفض من هذا الرابط (صالح {TRANSFER_HOURS} ساعة):\n{link}")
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
    if tr.status not in ("pending", "awaiting") or old.transferred_at or not old.is_active:
        raise ValueError("already handled")
    now = timezone.now()
    from .services import notify
    if tr.mode == "share":
        sh = active_share(old, tr.to_center) or ChildShare.objects.create(child=old, center=tr.to_center)
        tr.status, tr.new_child, tr.sections, tr.decided_at, tr.token_hash = "accepted", old, [], now, ""
        if ip:
            tr.decided_ip = ip
        tr.save(update_fields=["status", "new_child", "sections", "decided_at", "decided_ip", "token_hash"])
        AuditLog.objects.create(center=tr.from_center, action="child_share_start", target=old.name[:200], detail=tr.to_center.name)
        AuditLog.objects.create(center=tr.to_center, action="child_share_start", target=old.name[:200])
        for u in User.objects.filter(center=tr.from_center, role="center_admin", is_active=True):
            notify(u, f"شارك ولي الأمر ملف {old.name} مع {tr.to_center.name}. يعمل الفريقان الآن على نفس الملف.", f"/children/{old.pk}/")
        if tr.requested_by and not tr.requested_by.is_parent:
            notify(tr.requested_by, f"تمت مشاركة ملف {old.name} مع مركزكم.", f"/children/{old.pk}/")
        return old
    sections = [k for k in SECTION_KEYS if k in sections]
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
    old.shares.filter(is_active=True).update(is_active=False, ended_at=now)  # المشاركات تنتهي مع النقل
    tr.status, tr.new_child, tr.sections, tr.decided_at, tr.token_hash = "accepted", new, sections, now, ""
    if ip:
        tr.decided_ip = ip
    tr.save(update_fields=["status", "new_child", "sections", "decided_at", "decided_ip", "token_hash"])
    AuditLog.objects.create(center=tr.from_center, action="child_transfer_out", target=old.name[:200],
                            detail=f"إلى {tr.to_center.name} · " + "، ".join(sections))
    AuditLog.objects.create(center=tr.to_center, action="child_transfer_in", target=new.name[:200],
                            detail=f"من مركز آخر · " + "، ".join(sections))
    labels = dict(SECTIONS)
    for u in User.objects.filter(center=tr.from_center, role="center_admin", is_active=True):
        notify(u, f"نُقل ملف {old.name} إلى مركز آخر بموافقة ولي الأمر. يبقى سجله عندكم للقراءة فقط.", f"/children/{old.pk}/")
    if tr.requested_by and not tr.requested_by.is_parent:
        notify(tr.requested_by, f"وافق ولي الأمر على نقل {new.name}: " + "، ".join(labels[k] for k in sections),
               f"/children/{new.pk}/")
    return new


def end_share(share, user):
    """إيقاف المشاركة: يفقد المركز الشريك الوصول، ويبقى ما سجّله في الملف."""
    from .services import notify
    if not share.is_active:
        return
    share.is_active, share.ended_at, share.ended_by = False, timezone.now(), user
    share.save(update_fields=["is_active", "ended_at", "ended_by"])
    child = share.child
    # أخصائيو المركز الشريك لم يعودوا مسندين
    child.therapists.remove(*child.therapists.filter(center=share.center))
    who = "ولي الأمر" if user and user.is_parent else share.center.name
    for c in (child.center, share.center):
        AuditLog.objects.create(center=c, user=user, action="child_share_end", target=child.name[:200], detail=who)
    for u in User.objects.filter(center__in=[child.center, share.center], role="center_admin", is_active=True):
        notify(u, f"أوقف {who} مشاركة ملف {child.name} مع {share.center.name}.", "")
