"""الشبكة المهنية: الملف المهني الموثّق، وسجل الإنجاز من أبعاد، وبرنامج الأعضاء المؤسسين.

الخصوصية: لا يخرج من أبعاد إلى الشبكة أي اسم طفل أو بيانه؛ سجل الإنجاز أرقام مجمّعة فقط، وبموافقة الأخصائي.
"""
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .models import Credential, Goal, ProProfile, Session, TrialRecord

FOUNDERS_LIMIT = 500
STAFF_ROLES = ("therapist", "supervisor", "center_admin")


def eligible(user):
    return user.is_authenticated and user.role in STAFF_ROLES and user.is_active


def _slug():
    while True:
        s = "p" + secrets.token_hex(4)
        if not ProProfile.objects.filter(slug=s).exists():
            return s


def profile_for(user, create=True):
    p = ProProfile.objects.filter(user=user).first()
    if p or not create:
        return p
    c = user.center
    return ProProfile.objects.create(user=user, slug=_slug(), discipline=user.discipline or "aba",
                                     country=getattr(c, "country", "SA") or "SA", city=getattr(c, "city", "") or "")


def stats(user):
    """سجل الإنجاز: أرقام مجمّعة من الجلسات التي سجّلها الأخصائي بنفسه في أبعاد."""
    sess = Session.objects.filter(therapist=user)
    n = sess.count()
    if not n:
        return None
    minutes = 0
    for st, en in sess.exclude(ended_at=None).values_list("started_at", "ended_at"):
        d = (en - st).total_seconds() / 60
        if 0 < d <= 240:
            minutes += d
    trials = TrialRecord.objects.filter(session__therapist=user)
    tot = sum(t.correct + t.incorrect + t.prompted_correct + t.prompted_incorrect for t in trials.only(
        "correct", "incorrect", "prompted_correct", "prompted_incorrect"))
    goals = Goal.objects.filter(trials__session__therapist=user).distinct()
    first = sess.order_by("started_at").values_list("started_at", flat=True).first()
    return {"sessions": n, "hours": round(minutes / 60), "children": sess.values("child").distinct().count(),
            "trials": tot, "goals": goals.count(), "mastered": goals.filter(status="mastered").count(),
            "since": first.date() if first else None,
            "recent": sess.filter(started_at__gte=timezone.now() - timedelta(days=90)).count()}


def completion(p):
    items = [("المسمى المهني", bool(p.headline)), ("النبذة", len(p.bio or "") >= 40), ("المدينة", bool(p.city)),
             ("سنوات الخبرة", p.years is not None), ("شهادة مهنية", p.credentials.exists()),
             ("شهادة موثّقة", p.verified)]
    done = sum(1 for _, ok in items if ok)
    return {"pct": round(done * 100 / len(items)), "missing": [k for k, ok in items if not ok]}


@transaction.atomic
def verify(cred, reviewer, ok, note=""):
    cred.status = "verified" if ok else "rejected"
    cred.review_note, cred.reviewed_by, cred.reviewed_at = note[:300], reviewer, timezone.now()
    cred.save()
    p = ProProfile.objects.select_for_update().get(pk=cred.profile_id)
    became_founder = False
    if ok and p.founder_no is None and p.verified:
        last = ProProfile.objects.aggregate(m=Max("founder_no"))["m"] or 0
        if last < FOUNDERS_LIMIT:
            p.founder_no, p.is_featured = last + 1, True
            p.save(update_fields=["founder_no", "is_featured"])
            became_founder = True
    return became_founder


def founders_left():
    return max(0, FOUNDERS_LIMIT - (ProProfile.objects.aggregate(m=Max("founder_no"))["m"] or 0))


def can_view(p, viewer):
    if viewer.is_authenticated and viewer.pk == p.user_id:
        return True
    if p.visibility == "hidden" or not p.user.is_active:
        return False
    if p.visibility == "public":
        return True
    return viewer.is_authenticated and (viewer.is_platform or viewer.role in STAFF_ROLES)
