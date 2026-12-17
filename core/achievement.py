"""بطاقة الإنجاز الشهرية: صورة احتفالية قابلة للمشاركة تلخّص شهر الطفل بلغة الأسرة.

تجمع: المهارات المتقنة، والجلسات المحضورة، وأكبر تقدّم في هدف، وأيام تحدي البيت والممارسة المنزلية.
لا تذكر نسب الأخطاء ولا مشكلات السلوك: البطاقة للاحتفال.
"""
from datetime import date, timedelta

from django.utils import timezone

MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def month_bounds(m):
    start = m.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return start, end


def parse_month(v, default=None):
    try:
        y, mo = str(v).split("-")[:2]
        return date(int(y), int(mo), 1)
    except (ValueError, TypeError):
        return default


def default_month(today=None):
    """الشهر الحالي، أو الماضي في أول 5 أيام من الشهر."""
    today = today or timezone.localdate()
    if today.day <= 5:
        return (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    return today.replace(day=1)


def _short(t, n=70):
    t = (t or "").strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def build(child, m):
    from .models import Appointment, ChallengeDay, FamilyPractice, HomeChallenge, TrialRecord
    start, end = month_bounds(m)
    mastered = [_short(g.title, 40) for g in child.goals.filter(mastered_at__range=(start, end)).order_by("mastered_at")]
    attended = Appointment.objects.filter(child=child, date__range=(start, end), status="attended").count()
    sessions = child.sessions.filter(started_at__date__range=(start, end)).count()

    # أكبر تقدّم: أول جلسة مقابل آخر جلسة في الشهر لكل هدف
    best = None
    by_goal = {}
    for r in (TrialRecord.objects.filter(goal__child=child, recorded_at__date__range=(start, end))
              .select_related("goal").order_by("recorded_at")):
        if r.total or r.value is not None:
            by_goal.setdefault(r.goal_id, []).append(r)
    for recs in by_goal.values():
        if len(recs) < 2:
            continue
        a, b = recs[0].pct, recs[-1].pct
        if b - a >= 10 and (best is None or b - a > best["delta"]):
            best = {"goal": _short(recs[0].goal.title, 60), "from": round(a), "to": round(b), "delta": round(b - a)}

    chs = list(HomeChallenge.objects.filter(child=child, week_start__range=(start - timedelta(days=6), end)))
    home_days = ChallengeDay.objects.filter(challenge__in=chs, date__range=(start, end)).count()
    ch_done = sum(1 for c in chs if c.days.count() >= c.target_days)
    practice = FamilyPractice.objects.filter(family_goal__child=child, date__range=(start, end)).exclude(result="no").count()

    stars = len(mastered) * 3 + (1 if best else 0) + ch_done + min(attended or sessions, 20) // 4
    headline = (f"أتقن {len(mastered)} {'مهارة جديدة' if len(mastered) == 1 else 'مهارات جديدة' if len(mastered) <= 10 else 'مهارة جديدة'}!" if mastered
                else f"تقدّم من {best['from']}٪ إلى {best['to']}٪" if best
                else "شهر من المثابرة والتعلّم" if (attended or sessions) else "")
    return {"child": child, "first": (child.name or "").split()[0] if child.name else "", "month": start,
            "month_label": f"{MONTHS[start.month - 1]} {start.year}", "mastered": mastered[:4], "n_mastered": len(mastered),
            "attended": attended or sessions, "best": best, "home_days": home_days + practice, "ch_done": ch_done,
            "headline": headline, "stars": min(5, max(1, stars)) if headline else 0, "empty": not headline,
            "center": child.center.name if child.center_id else ""}


def months_available(child, n=6, today=None):
    today = today or timezone.localdate()
    out, m = [], today.replace(day=1)
    first = timezone.localtime(child.created_at).date().replace(day=1) if getattr(child, "created_at", None) else None
    for _ in range(n):
        if first and m < first:
            break
        out.append({"m": m, "label": f"{MONTHS[m.month - 1]} {m.year}"})
        m = (m - timedelta(days=1)).replace(day=1)
    return out
