"""تنبيه الاستمرارية: أطفال انقطعوا عن جلساتهم، أو تغيّر أخصائيهم كثيراً.

- الانقطاع: لا حضور ولا جلسة منذ 14 يوماً أو أكثر، لطفل نشط كان يحضر.
- تغيّر الأخصائي: 3 أخصائيين مختلفين أو أكثر في آخر 6 جلسات حضرها.
"""
from datetime import timedelta

from django.utils import timezone

GAP_DAYS = 14
CHURN_WINDOW = 6
CHURN_DISTINCT = 3


def _activity(child):
    """[(التاريخ، الأخصائي)] من الحضور والجلسات، الأحدث أولاً."""
    rows = [(a.date, a.therapist_id) for a in child.appointments.filter(status="attended").only("date", "therapist_id")]
    rows += [(timezone.localtime(s.started_at).date(), s.therapist_id)
             for s in child.sessions.filter(trials__isnull=False).distinct().only("started_at", "therapist_id")]
    return sorted(rows, key=lambda x: x[0], reverse=True)


def check_child(child, today=None):
    today = today or timezone.localdate()
    act = _activity(child)
    out = []
    if not act:
        return out
    last = act[0][0]
    gap = (today - last).days
    if gap >= GAP_DAYS:
        upcoming = child.appointments.filter(status="scheduled", date__gte=today).order_by("date").first()
        out.append({"kind": "gap", "days": gap, "last": last, "ref": f"{child.pk}:{last}",
                    "text": f"لم يحضر أي جلسة منذ {gap} يوماً (آخر حضور {last.day}/{last.month})"
                            + (f"، وموعده القادم {upcoming.date.day}/{upcoming.date.month}" if upcoming else "، ولا موعد قادم له")})
    # تغيّر الأخصائي: نأخذ آخر 6 أيام حضور مختلفة
    by_day = {}
    for d, t in act:
        if t and d not in by_day:
            by_day[d] = t
    recent = [by_day[d] for d in sorted(by_day, reverse=True)[:CHURN_WINDOW]]
    distinct = len(set(recent))
    if len(recent) >= CHURN_WINDOW // 2 + 1 and distinct >= CHURN_DISTINCT:
        wk = today.isocalendar()
        out.append({"kind": "churn", "n": distinct, "ref": f"{child.pk}:{wk[0]}-{wk[1]}",
                    "text": f"تعامل مع {distinct} أخصائيين مختلفين في آخر {len(recent)} جلسات"})
    return out


def center_alerts(center, visible=None, today=None):
    from .models import Child
    kids = visible if visible is not None else Child.objects.filter(center=center)
    out = []
    for c in kids.filter(is_active=True).prefetch_related("therapists"):
        for issue in check_child(c, today):
            out.append({**issue, "child": c})
    out.sort(key=lambda x: (x["kind"] != "gap", -x.get("days", 0)))
    return out
