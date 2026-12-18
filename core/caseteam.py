"""فريق الحالة: الأخصائي المسؤول، والمشاركون، والبديل المؤقت، وتمرير الحالة، ومن يعتمد التقارير.

- المسؤولية تُعيَّن يدوياً (CaseLead) لكل تخصص، ولا تُستمد من الجدولة.
- المشاركون = أخصائيو الطفل (Child.therapists).
- البديل المؤقت: من عنده موعد مع الطفل اليوم وليس من الفريق. يرى الملف يوم الموعد فقط (access.visible_children).
- التمرير (CaseHandover): تغطية مؤقتة بفترة، أو نقل نهائي للمسؤولية.
- كل القواعد قابلة للتخصيص من إعدادات المركز (Center.case_settings)، والقيم الافتراضية في DEFAULTS.
"""
from datetime import date, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from . import permissions as P

ASSIGNER_CHOICES = [("center_admin", "مدير المركز"), ("supervisor", "المشرف"),
                    ("children_manage", "من يملك صلاحية إضافة الأطفال (منسق الاستقبال)")]
EVERY_CHOICES = [(1, "شهرياً"), (3, "كل 3 أشهر"), (6, "كل 6 أشهر")]

DEFAULTS = {
    "assigners": ["center_admin", "supervisor"],  # من يعيّن الأخصائي المسؤول
    "lead_required": False,                        # إلزامي قبل أول جلسة
    "initial_approval": True,                      # التقييم الأولي يحتاج اعتماد المشرف
    "progress_approval": True,                     # تقرير التقدم يحتاج اعتماد المشرف
    "progress_every": 1,                           # استحقاق تقرير التقدم بالأشهر
    "cover_approval": False,                       # التغطية المؤقتة تحتاج اعتماد
    "transfer_approval": True,                     # نقل المسؤولية نهائياً يحتاج اعتماد
    "suggest_after": 3,                            # جلسات البديل في الشهر قبل اقتراح إضافته مشاركاً
    "notice_days": 7,                              # التنبيه قبل استحقاق التقرير بالأيام
}
# ما يتاح تعديله في المحترف (تشغيل/إيقاف). بقية الإعدادات لباقة المؤسسات (تخصيص الصلاحيات)
PRO_KEYS = {"lead_required", "initial_approval", "progress_approval"}


def enabled(center):
    """فريق الحالة يحتاج فريقاً متعدد الحسابات."""
    return center is not None and P.has_feature(center, "team")


def can_customize(center, key):
    if key in PRO_KEYS:
        return P.has_feature(center, "approvals")
    return P.has_feature(center, "custom_roles")


def settings_of(center):
    """الإعدادات الفعلية: تخصيص المركز فيما تسمح به باقته، والافتراضي لغيره."""
    out = dict(DEFAULTS)
    saved = (getattr(center, "case_settings", None) or {}) if center else {}
    for k, v in saved.items():
        if k in DEFAULTS and can_customize(center, k):
            out[k] = v
    return out


def clean_settings(center, post):
    """يقرأ نموذج الإعدادات ويحفظ فقط ما تسمح به الباقة."""
    cur = dict(getattr(center, "case_settings", None) or {})
    for k in ("lead_required", "initial_approval", "progress_approval", "cover_approval", "transfer_approval"):
        if can_customize(center, k):
            cur[k] = bool(post.get(k))
    if can_customize(center, "assigners"):
        roles = [r for r in post.getlist("assigners") if r in dict(ASSIGNER_CHOICES)]
        cur["assigners"] = roles or ["center_admin"]  # مدير المركز يبقى دائماً إن لم يُختر أحد
    for k, lo, hi in (("progress_every", 1, 6), ("suggest_after", 1, 20), ("notice_days", 1, 60)):
        if can_customize(center, k):
            try:
                v = int(post.get(k))
            except (TypeError, ValueError):
                continue
            if k == "progress_every" and v not in dict(EVERY_CHOICES):
                continue
            cur[k] = max(lo, min(hi, v))
    return cur


# ------------------------------------------------------------------ من يفعل ماذا
def can_assign(request):
    if not enabled(request.center):
        return False
    if P.can(request, "settings_manage"):
        return True
    roles = settings_of(request.center)["assigners"]
    u = request.user
    return (u.role in roles and u.role in ("supervisor", "center_admin")) or \
        ("children_manage" in roles and P.can(request, "children_manage"))


def can_decide(request):
    """اعتماد طلبات التمرير: من يعتمد التقارير، أو مدير المركز."""
    return P.can(request, "settings_manage") or P.can(request, "approve")


def needs_approval(center, kind):
    """kind: initial (التقييم الأولي) أو progress (تقرير التقدم). بدون ميزة الاعتماد: من يعدّ يعتمد."""
    if not P.has_feature(center, "approvals"):
        return False
    return bool(settings_of(center)[f"{kind}_approval"])


def can_finalize(request, kind):
    """من يستطيع اعتماد التقرير ونشره لولي الأمر."""
    if needs_approval(request.center, kind):
        return P.can_approve(request)
    return P.can(request, "reports_edit") or P.can_approve(request)


def staff(center):
    from .models import User
    return User.objects.filter(center=center, is_active=True, role__in=["therapist", "supervisor", "center_admin"]).order_by("display_name")


# ------------------------------------------------------------------ القراءة
def active_cover(child, discipline, day=None):
    day = day or timezone.localdate()
    return child.handovers.filter(kind="cover", status="approved", discipline=discipline,
                                  start__lte=day, end__gte=day).select_related("to_user").first()


def owner(child, discipline, day=None):
    """من تصله تنبيهات الحالة الآن: البديل في فترة التغطية، وإلا الأخصائي المسؤول."""
    cov = active_cover(child, discipline, day)
    if cov:
        return cov.to_user
    lead = child.leads.filter(discipline=discipline).select_related("user").first()
    return lead.user if lead else None


def approvers(center):
    from .models import User
    return [u for u in User.objects.filter(center=center, is_active=True, role__in=["center_admin", "supervisor", "therapist"])
            if "approve" in P.user_perms(u, center)]


def case_recipients(child, day=None):
    """تنبيهات الحالة: المسؤول (أو البديل في التغطية) لكل تخصص، والمشرفون الذين يعتمدون."""
    out = [owner(child, l.discipline, day) for l in child.leads.all()]
    return [u for u in out if u] + approvers(child.center)


def team(child, day=None):
    """بطاقة فريق الحالة في ملف الطفل."""
    day = day or timezone.localdate()
    leads = list(child.leads.select_related("user", "assigned_by"))
    lead_ids = {l.user_id for l in leads}
    rows = []
    for l in leads:
        rows.append({"lead": l, "cover": active_cover(child, l.discipline, day)})
    members = [u for u in child.therapists.all() if u.pk not in lead_ids]
    pending = list(child.handovers.filter(status="pending").select_related("from_user", "to_user", "requested_by"))
    upcoming = list(child.handovers.filter(kind="cover", status="approved", end__gte=day).select_related("to_user"))
    subs = substitutes(child, day)
    return {"rows": rows, "members": members, "pending": pending, "upcoming": upcoming, "subs": subs,
            "suggest": suggestions(child, day), "missing": not leads}


def substitutes(child, day=None):
    """البديل المؤقت اليوم: عنده موعد مع الطفل وليس من الفريق."""
    from .models import User
    day = day or timezone.localdate()
    team_ids = set(child.therapists.values_list("pk", flat=True))
    ids = set(child.appointments.filter(date=day).exclude(status="absent").exclude(therapist=None)
              .values_list("therapist_id", flat=True)) - team_ids
    return list(User.objects.filter(pk__in=ids))


def suggestions(child, day=None):
    """بدلاء تكررت جلساتهم مع الطفل هذا الشهر حتى بلغوا الحد: يُقترح إضافتهم مشاركين."""
    from .models import User
    day = day or timezone.localdate()
    n = settings_of(child.center)["suggest_after"]
    rows = (child.appointments.filter(date__gte=day.replace(day=1), date__lte=day).exclude(status="absent")
            .exclude(therapist=None).exclude(therapist__in=child.therapists.all())
            .values("therapist").annotate(n=Count("id")).filter(n__gte=n))
    by = {r["therapist"]: r["n"] for r in rows}
    return [{"user": u, "n": by[u.pk]} for u in User.objects.filter(pk__in=by, is_active=True)]


def has_lead(child):
    return child.leads.exists()


# ------------------------------------------------------------------ الكتابة
def assign(request, child, discipline, user):
    from .models import CaseLead
    from .access import audit
    lead, created = CaseLead.objects.get_or_create(child=child, discipline=discipline,
                                                   defaults={"user": user, "assigned_by": request.user})
    old = None
    if not created and lead.user_id != user.pk:
        old = lead.user
        lead.user, lead.assigned_by = user, request.user
        lead.save()
    child.therapists.add(user)
    audit(request, "case_lead_assign", child, f"{lead.get_discipline_display()}: {(old.name + ' ← ') if old else ''}{user.name}")
    notify_lead(child, lead, request.user)
    return lead


def unassign(request, lead):
    from .access import audit
    audit(request, "case_lead_remove", lead.child, f"{lead.get_discipline_display()}: {lead.user.name}")
    lead.delete()


def request_handover(request, child, discipline, kind, to_user, start=None, end=None, note=""):
    """ينشئ طلب تمرير. يُعتمد فوراً إن لم يحتج اعتماداً حسب الإعدادات، أو إن كان الطالب يملك الاعتماد."""
    from .models import CaseHandover
    from .access import audit
    lead = child.leads.filter(discipline=discipline).first()
    h = CaseHandover.objects.create(child=child, discipline=discipline, kind=kind, to_user=to_user,
                                    from_user=lead.user if lead else None, start=start, end=end, note=note[:300],
                                    requested_by=request.user)
    audit(request, f"case_{kind}_request", child, f"{h.get_discipline_display()}: {to_user.name}")
    needs = settings_of(request.center)[f"{kind}_approval"]
    if not needs or can_decide(request):
        decide(request, h, True)
    else:
        from . import notify as N
        N.later(N.case_handover_pending, h)
    return h


def decide(request, h, ok):
    from .access import audit
    h.status = "approved" if ok else "rejected"
    h.decided_by, h.decided_at = request.user, timezone.now()
    h.save(update_fields=["status", "decided_by", "decided_at"])
    if ok:
        if h.kind == "transfer":
            h.child.therapists.add(h.to_user)  # المسؤول الجديد عضو دائم في الفريق
            from .models import CaseLead
            lead, _ = CaseLead.objects.update_or_create(child=h.child, discipline=h.discipline,
                                                        defaults={"user": h.to_user, "assigned_by": request.user})
            # التغطيات القادمة باسم المسؤول السابق تُلغى: المسؤول الجديد يقرر تغطيته
            h.child.handovers.filter(kind="cover", status__in=["pending", "approved"], discipline=h.discipline,
                                     end__gte=timezone.localdate()).exclude(pk=h.pk).update(status="cancelled")
            notify_lead(h.child, lead, request.user, handover=True)
        else:
            from . import notify as N
            N.later(N.case_cover_started, h)
    audit(request, f"case_{h.kind}_{h.status}", h.child, f"{h.get_discipline_display()}: {h.to_user.name}")


def cancel(request, h):
    from .access import audit
    h.status = "cancelled"
    h.save(update_fields=["status"])
    audit(request, f"case_{h.kind}_cancelled", h.child, h.to_user.name)


def summary(child):
    """ملخص الحالة للمسؤول الجديد: الأهداف الحالية، وآخر جلسة، والتقارير المفتوحة."""
    goals = child.goals.filter(status="active").count()
    last = child.sessions.order_by("-started_at").first()
    drafts = child.monthly_reports.filter(status="draft").count() + child.initial_reports.filter(status="draft").count()
    parts = [f"{goals} أهداف حالية"]
    parts.append(f"آخر جلسة {timezone.localtime(last.started_at):%Y-%m-%d}" if last and last.started_at else "لا جلسات بعد")
    if drafts:
        parts.append(f"{drafts} تقارير مسودة بانتظارك")
    return "، ".join(parts)


def notify_lead(child, lead, actor, handover=False):
    from . import notify as N
    if lead.user_id != getattr(actor, "pk", None):
        N.later(N.case_lead_assigned, lead, handover)


# ------------------------------------------------------------------ استحقاق تقرير التقدم
def add_months(d, n):
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return d.replace(year=y, month=m, day=1)


def progress_due(child, today=None):
    """تاريخ استحقاق تقرير التقدم القادم: نهاية الشهر بعد آخر تقرير معتمد بعدد أشهر الإعدادات."""
    today = today or timezone.localdate()
    every = settings_of(child.center)["progress_every"]
    last = child.monthly_reports.filter(status="approved").order_by("-month").first()
    base = last.month if last else (child.created_at.date().replace(day=1) if child.created_at else today.replace(day=1))
    if not last:
        every -= 1  # أول تقرير: نهاية الشهر الأول للطفل ثم كل دورة
    return add_months(base, every + 1) - timedelta(days=1)


def reports_due(center, today=None):
    """التقارير المستحقة قريباً لأطفال المركز الذين لهم أخصائي مسؤول."""
    from .models import Child
    today = today or timezone.localdate()
    days = settings_of(center)["notice_days"]
    out = []
    for child in Child.objects.filter(center=center, is_active=True, transferred_at__isnull=True, leads__isnull=False).distinct():
        due = progress_due(child, today)
        if due <= today + timedelta(days=days):
            out.append({"child": child, "kind": "progress", "due": due})
        if not child.initial_reports.exists():
            first = child.leads.order_by("assigned_at").first()
            if first:
                idue = first.assigned_at.date() + timedelta(days=30)
                if idue <= today + timedelta(days=days):
                    out.append({"child": child, "kind": "initial", "due": idue})
    return out


def due_by_owner(center, today=None):
    """للوحة المشرف: عدد التقارير المستحقة على كل أخصائي."""
    counts = {}
    for x in reports_due(center, today):
        for l in x["child"].leads.all():
            u = owner(x["child"], l.discipline, today)
            if u:
                counts.setdefault(u, 0)
                counts[u] += 1
    return sorted(counts.items(), key=lambda kv: -kv[1])
