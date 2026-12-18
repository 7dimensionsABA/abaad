"""تقييم الأسر للأخصائيين: من يحق للأسرة تقييمه ومتى، والمتوسطات لكل أخصائي ولكل فريق."""
import logging
from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from . import permissions as P
from .models import DISCIPLINES, Appointment, Branch, FamilyRating, RatingRequest, RatingSettings, Session, StaffTeam, User

log = logging.getLogger(__name__)
SALT = "abaad.family-rating"
LINK_DAYS = 30            # صلاحية رابط التقييم في الإيميل
REMIND_AFTER_DAYS = 3     # تذكير واحد إن لم تقيّم الأسرة

RECENT_DAYS = 60          # الأخصائي الذي عمل مع الطفل خلال هذه المدة يظهر للأسرة لتقييمه
EDIT_DAYS = 7             # تعديل التقييم متاح خلال هذه المدة ثم يُقفل
ASPECT_KEYS = [k for k, _ in FamilyRating.ASPECTS]
STAFF_ROLES = ("therapist", "supervisor", "center_admin")


def settings_for(center):
    return RatingSettings.for_center(center)


def is_on(center):
    return P.has_feature(center, "family_ratings") and settings_for(center).enabled


# ------------------------------------------------------------------ جهة الأسرة
def contact_dates(child, staff, after=None):
    """أيام عمل فيها الأخصائي مع الطفل: جلسة مسجلة أو موعد حضره الطفل. اليوم الواحد يُحسب مرة."""
    s = Session.objects.filter(child=child, therapist=staff)
    a = Appointment.objects.filter(child=child, therapist=staff, status="attended")
    if after:
        s, a = s.filter(started_at__date__gt=after), a.filter(date__gt=after)
    days = {timezone.localtime(t).date() for t in s.values_list("started_at", flat=True)}
    days |= set(a.values_list("date", flat=True))
    return days


def recent_staff(child):
    """من عمل مع الطفل مؤخراً من موظفي مركزه."""
    since = timezone.localdate() - timedelta(days=RECENT_DAYS)
    ids = set(Session.objects.filter(child=child, started_at__date__gte=since).values_list("therapist_id", flat=True))
    ids |= set(Appointment.objects.filter(child=child, status="attended", date__gte=since).values_list("therapist_id", flat=True))
    ids.discard(None)
    return User.objects.filter(pk__in=ids, center=child.center, role__in=STAFF_ROLES, is_active=True).order_by("display_name", "username")


def parent_options(child, parent):
    """لكل أخصائي عمل مع الطفل مؤخراً: هل التقييم متاح الآن، أو قابل للتعديل، أو بعد كم جلسة.
    طلبات نهاية الباقة المفتوحة تأتي أولاً (state=request)، ولا يتكرر معها الأخصائي نفسه."""
    if not is_on(child.center):
        return []
    rs = settings_for(child.center)
    every = max(rs.every_sessions, 1)
    now, out = timezone.now(), []
    reqs = [r for r in open_requests(child, parent)]
    for r in reqs:
        out.append({"staff": r.staff, "state": "request", "req": r, "url": link(r)})
    if rs.trigger == "package":
        return out
    skip = {r.staff_id for r in reqs}
    for u in recent_staff(child):
        if u.pk in skip:
            continue
        last = FamilyRating.objects.filter(child=child, parent=parent, staff=u).first()
        if last and now < last.editable_until:
            out.append({"staff": u, "state": "edit", "last": last})
            continue
        n = len(contact_dates(child, u, timezone.localtime(last.created_at).date() if last else None))
        if n >= every:
            out.append({"staff": u, "state": "due", "last": last})
        else:
            out.append({"staff": u, "state": "wait", "last": last, "left": every - n})
    return out


def option_for(child, parent, staff_id):
    return next((o for o in parent_options(child, parent) if o["staff"].pk == staff_id and o["state"] in ("due", "edit")), None)


def save_rating(child, parent, staff, data, rating=None, package=None):
    """يحفظ تقييماً جديداً أو يعدّله. يرجع (التقييم، رسالة الخطأ، جديد؟). التنبيه المنخفض للتقييم الجديد فقط."""
    from .models import AuditLog
    from .services import notify

    def star(v):
        try:
            v = int(v)
        except (TypeError, ValueError):
            return None
        return v if 1 <= v <= 5 else None

    stars = star(data.get("stars"))
    if not stars:
        return rating, "اختاروا عدد النجوم للتقييم العام", False
    new = rating is None
    if new:
        rating = FamilyRating(center=child.center, child=child, parent=parent, staff=staff, package=package)
    rating.stars, rating.comment = stars, (data.get("comment") or "").strip()[:1000]
    for k in ASPECT_KEYS:
        setattr(rating, k, star(data.get(k)))
    rating.save()
    AuditLog.objects.create(center=child.center, user=parent, action="family_rating" if new else "family_rating_edit",
                            target=staff.name[:200], detail=f"{stars}/5 · {child.name}" + (" · نهاية باقة" if package else ""))
    alert = settings_for(child.center).alert_at
    if new and alert and stars <= alert:
        for m in managers(child.center):
            notify(m, f"⚠️ تقييم منخفض ({stars}/5) من أسرة {child.name} لـ{staff.name}. تواصلوا مع الأسرة.", f"/ratings/?staff={staff.pk}")
    return rating, None, new


# ------------------------------------------------------------------ طلب التقييم عند نهاية الباقة
def token(req):
    return signing.dumps({"r": req.pk}, salt=SALT, compress=True)


def from_token(tok):
    """طلب التقييم من رابط الإيميل، أو None إن كان الرابط غير صالح أو انتهت صلاحيته."""
    try:
        data = signing.loads(tok, salt=SALT, max_age=timedelta(days=LINK_DAYS + 1))
    except signing.BadSignature:
        return None
    return RatingRequest.objects.filter(pk=data.get("r")).select_related("child__center", "parent", "staff", "package__service").first()


def link(req, stars=None):
    return f"{settings.APP_URL}/rate/{token(req)}/" + (f"?stars={stars}" if stars else "")


def open_requests(child, parent):
    since = timezone.now() - timedelta(days=LINK_DAYS)
    return list(RatingRequest.objects.filter(child=child, parent=parent, rating__isnull=True, created_at__gt=since)
                .select_related("staff", "package__service"))


def package_staff(pkg):
    """أخصائي الباقة، أو الأكثر حضوراً في مواعيدها إن لم يُحدَّد."""
    if pkg.therapist_id:
        return pkg.therapist
    c = Counter(pkg.appointments.filter(status="attended").exclude(therapist__isnull=True).values_list("therapist_id", flat=True))
    return User.objects.filter(pk=c.most_common(1)[0][0]).first() if c else None


def _vars(req):
    from . import notify as N
    sv = req.package.service.name if req.package_id and req.package.service_id else "الجلسات"
    return {**N.child_vars(req.child), "الخدمة": sv, "الأخصائي": req.staff.name,
            "ولي_الأمر": req.parent.name if req.parent.display_name or req.parent.first_name else "ولي الأمر",
            "رابط_التقييم": link(req)}


def send_request_email(req, key="rating_parent"):
    from . import mailer
    from . import notify as N
    if not req.parent.email:
        return 0
    t = N.template(req.center, key)
    if not t["enabled"]:
        return 0
    ctx = _vars(req)
    try:
        mailer.send(N.render(t["subject"], ctx)[:200], N.render(t["body"], ctx), req.parent.email,
                    button=N.render(t.get("button") or "", ctx) or None, center=req.center.name,
                    stars=[(n, link(req, n)) for n in range(1, 6)])
        return 1
    except Exception:  # البريد لا يوقف العمل أبداً
        log.exception("rating email failed")
        return 0


def on_package_done(pkg):
    """عند احتساب آخر جلسة في الباقة: طلب تقييم لكل ولي أمر (مرة واحدة لكل باقة)، بإيميل فيه النجوم."""
    child = pkg.child
    if not is_on(child.center) or settings_for(child.center).trigger == "sessions":
        return 0
    staff = package_staff(pkg)
    if not staff or staff.center_id != child.center_id:
        return 0
    sent = 0
    for parent in child.parents.filter(is_active=True):
        req, created = RatingRequest.objects.get_or_create(package=pkg, parent=parent, defaults={
            "center": child.center, "child": child, "staff": staff})
        if created:
            sent += send_request_email(req)
    return sent


def send_reminders(now=None):
    """تذكير واحد بعد 3 أيام لطلبات التقييم المفتوحة."""
    now = now or timezone.now()
    qs = RatingRequest.objects.filter(rating__isnull=True, reminded_at__isnull=True, created_at__lte=now - timedelta(days=REMIND_AFTER_DAYS),
                                      created_at__gt=now - timedelta(days=LINK_DAYS)).select_related("center", "child__center", "parent", "staff", "package__service")
    sent = 0
    for req in qs:
        if not is_on(req.center):
            continue
        # يُسجَّل التذكير قبل الإرسال حتى لا يتكرر إن تعطل البريد
        if RatingRequest.objects.filter(pk=req.pk, reminded_at__isnull=True).update(reminded_at=now):
            sent += send_request_email(req, "rating_reminder_parent")
    return sent


def response_rates(center, days=None):
    """لكل أخصائي: (عدد طلبات نهاية الباقة، عدد ما قُيّم منها) في الفترة، والإجمالي."""
    qs = RatingRequest.objects.filter(center=center)
    s = _since(days)
    if s:
        qs = qs.filter(created_at__gte=s)
    per = {r["staff"]: (r["n"], r["done"]) for r in qs.values("staff").annotate(n=Count("id"), done=Count("rating"))}
    n, done = sum(v[0] for v in per.values()), sum(v[1] for v in per.values())
    return per, {"n": n, "done": done, "pct": round(done * 100 / n) if n else None}


def managers(center):
    return User.objects.filter(center=center, is_active=True, role__in=("center_admin", "supervisor"))


# ------------------------------------------------------------------ المتوسطات
def _since(days):
    return timezone.now() - timedelta(days=days) if days else None


def ratings_qs(center, days=None):
    qs = FamilyRating.objects.filter(center=center)
    s = _since(days)
    return qs.filter(created_at__gte=s) if s else qs


def _fmt(avg):
    return round(avg, 1) if avg is not None else None


def staff_stats(center, days=None):
    """صف لكل موظف قُيّم في الفترة: العدد والمتوسط العام ومتوسط كل جانب وعدد التقييمات المنخفضة."""
    rs = settings_for(center)
    low = rs.alert_at or 2
    rows = (ratings_qs(center, days).values("staff").annotate(
        n=Count("id"), total=Sum("stars"), avg=Avg("stars"), communication=Avg("communication"),
        punctuality=Avg("punctuality"), clarity=Avg("clarity"), low=Count("id", filter=Q(stars__lte=low))))
    users = {u.pk: u for u in User.objects.filter(pk__in=[r["staff"] for r in rows]).select_related("branch")}
    out = []
    for r in rows:
        u = users.get(r["staff"])
        if not u:
            continue
        shown = r["n"] >= rs.min_count
        out.append({"user": u, "n": r["n"], "total": r["total"], "shown": shown, "need": max(rs.min_count - r["n"], 0),
                    "avg": _fmt(r["avg"]) if shown else None,
                    "aspects": [(l, _fmt(r[k]) if shown else None) for k, l in FamilyRating.ASPECTS], "low": r["low"]})
    per, _ = response_rates(center, days)
    for r in out:
        r["req"] = per.get(r["user"].pk)
    known = {r["user"].pk for r in out}
    for uid, v in per.items():  # طلبات بلا تقييمات بعد: تظهر حتى يُرى عدم الاستجابة
        if uid not in known and (u := User.objects.filter(pk=uid).first()):
            out.append({"user": u, "n": 0, "total": 0, "shown": False, "need": rs.min_count, "avg": None,
                        "aspects": [(l, None) for _, l in FamilyRating.ASPECTS], "low": 0, "req": v})
    out.sort(key=lambda x: (not x["shown"], -(x["avg"] or 0), -x["n"]))
    return out


def team_groups(center, rs):
    """[(اسم الفريق، [أرقام الأعضاء])] حسب طريقة تكوين الفرق في الإعدادات."""
    staff = User.objects.filter(center=center, is_active=True, role__in=STAFF_ROLES)
    if rs.team_by == "discipline":
        labels = dict(DISCIPLINES)
        groups = {}
        for uid, d in staff.values_list("pk", "discipline"):
            groups.setdefault(d or "", []).append(uid)
        return [(labels.get(d, "بدون تخصص محدد"), ids) for d, ids in sorted(groups.items(), key=lambda kv: (kv[0] == "", kv[0]))]
    if rs.team_by == "branch":
        out = [(b.name, list(staff.filter(branch=b).values_list("pk", flat=True))) for b in Branch.objects.filter(center=center)]
        rest = list(staff.filter(branch__isnull=True).values_list("pk", flat=True))
        return out + ([("كل الفروع", rest)] if rest else [])
    return [(t.name, list(t.members.values_list("pk", flat=True))) for t in StaffTeam.objects.filter(center=center).prefetch_related("members")]


def team_stats(center, days=None, rows=None):
    """متوسط كل فريق = متوسط كل تقييمات أعضائه في الفترة، مع العدد."""
    rs = settings_for(center)
    rows = staff_stats(center, days) if rows is None else rows
    by_user = {r["user"].pk: r for r in rows}
    out = []
    for name, ids in team_groups(center, rs):
        n = sum(by_user[i]["n"] for i in ids if i in by_user)
        total = sum(by_user[i]["total"] for i in ids if i in by_user)
        shown = n >= rs.min_count
        out.append({"name": name, "members": len(ids), "n": n, "shown": shown, "need": max(rs.min_count - n, 0),
                    "avg": round(total / n, 1) if shown and n else None})
    return out


def my_stats(user, days=None):
    """ما يراه الأخصائي عن نفسه: العدد والمتوسط (بعد الحد الأدنى) والتعليقات بلا اسم الأسرة."""
    rs = settings_for(user.center)
    qs = ratings_qs(user.center, days).filter(staff=user)
    agg = qs.aggregate(n=Count("id"), avg=Avg("stars"), communication=Avg("communication"),
                       punctuality=Avg("punctuality"), clarity=Avg("clarity"))
    shown = agg["n"] >= rs.min_count
    comments = [{"stars": r.stars, "comment": r.comment, "month": r.created_at}
                for r in qs.exclude(comment="")[:50]] if shown else []
    return {"n": agg["n"], "shown": shown, "need": max(rs.min_count - agg["n"], 0), "avg": _fmt(agg["avg"]) if shown else None,
            "aspects": [(l, _fmt(agg[k]) if shown else None) for k, l in FamilyRating.ASPECTS], "comments": comments}
