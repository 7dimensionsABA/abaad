"""تقييم الأسر للأخصائيين: من يحق للأسرة تقييمه ومتى، والمتوسطات لكل أخصائي ولكل فريق."""
from datetime import timedelta

from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from . import permissions as P
from .models import DISCIPLINES, Appointment, Branch, FamilyRating, RatingSettings, Session, StaffTeam, User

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
    """لكل أخصائي عمل مع الطفل مؤخراً: هل التقييم متاح الآن، أو قابل للتعديل، أو بعد كم جلسة."""
    if not is_on(child.center):
        return []
    rs = settings_for(child.center)
    every = max(rs.every_sessions, 1)
    now, out = timezone.now(), []
    for u in recent_staff(child):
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
