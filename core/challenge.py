"""تحدي البيت الأسبوعي: مهارة واحدة من المركز تمارسها الأسرة في البيت أياماً محددة خلال الأسبوع.

الأسبوع من الأحد إلى السبت. تسجّل الأسرة كل يوم بضغطة (بنفسه ← بمساعدة ← إلغاء)،
وعند بلوغ الأيام المطلوبة يكتمل التحدي ويصل للفريق إشعار، وتُحسب سلسلة الأسابيع المتتالية.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import ChallengeDay, HomeChallenge

DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
HOW_DEFAULT = ("اختاروا وقتاً يومياً مناسباً (الأكل، اللعب، قبل النوم) وهيّئوا موقفاً يحتاج فيه {الطفل} للمهارة.\n"
               "انتظروا قليلاً ليحاول بنفسه، وساعدوه إن احتاج، وامدحوه فور نجاحه.")


def week_start(d):
    return d - timedelta(days=(d.weekday() + 1) % 7)


def current(child, today=None):
    today = today or timezone.localdate()
    return child.challenges.filter(week_start=week_start(today)).prefetch_related("days").first()


def _done(ch, days=None):
    days = list(ch.days.all()) if days is None else days
    return len(days)


def state(ch, today=None):
    today = today or timezone.localdate()
    marks = {x.date: x.result for x in ch.days.all()}
    days = []
    for i in range(7):
        d = ch.week_start + timedelta(days=i)
        days.append({"date": d, "name": DAYS[d.weekday()], "short": DAYS[d.weekday()][:2] if i else "أحد",
                     "result": marks.get(d, ""), "today": d == today, "future": d > today})
    done = len(marks)
    ind = sum(1 for r in marks.values() if r == "ind")
    return {"ch": ch, "days": days, "done": done, "ind": ind, "target": ch.target_days,
            "complete": done >= ch.target_days, "left": max(0, ch.target_days - done),
            "pct": min(100, round(done * 100 / ch.target_days)) if ch.target_days else 0}


def streak(child, today=None):
    """عدد الأسابيع المتتالية المكتملة، حتى هذا الأسبوع (إن اكتمل) أو الأسبوع الماضي."""
    today = today or timezone.localdate()
    ws = week_start(today)
    chs = {c.week_start: c for c in child.challenges.filter(week_start__lte=ws).prefetch_related("days")[:60]}
    n, w = 0, ws
    cur = chs.get(ws)
    if not (cur and _done(cur) >= cur.target_days):
        w = ws - timedelta(days=7)
    while w in chs and _done(chs[w]) >= chs[w].target_days:
        n += 1
        w -= timedelta(days=7)
    return n


def history(child, today=None, n=8):
    today = today or timezone.localdate()
    out = []
    for c in child.challenges.filter(week_start__lt=week_start(today)).prefetch_related("days")[:n]:
        d = _done(c)
        out.append({"ch": c, "done": d, "complete": d >= c.target_days})
    return out


def suggest(child, limit=4):
    """مهارات تستحق النقل للبيت: المتقنة حديثاً (تعميم) ثم القريبة من الإتقان."""
    from . import services as S
    since = timezone.localdate() - timedelta(days=60)
    out, seen = [], set()
    for g in child.goals.filter(status="mastered", mastered_at__gte=since).order_by("-mastered_at")[:limit]:
        out.append({"goal": g, "why": "أتقنها في المركز حديثاً: الخطوة التالية تعميمها في البيت"})
        seen.add(g.pk)
    if len(out) < limit:
        near = []
        for g in child.goals.filter(status="active").exclude(pk__in=seen):
            st = S.goal_status(g)
            pct = st.get("last")
            if pct is not None and pct >= 50:
                near.append((round(pct), g))
        for pct, g in sorted(near, key=lambda x: -x[0])[:limit - len(out)]:
            out.append({"goal": g, "why": f"قريب من الإتقان ({pct}٪ في آخر جلسة)"})
    return out


def mark(ch, d, user, result=None):
    """يسجّل يوماً أو يبدّله: فارغ ← بنفسه ← بمساعدة ← فارغ. يعيد True إن اكتمل التحدي بهذه الضغطة."""
    if not (ch.week_start <= d <= ch.week_start + timedelta(days=6)) or d > timezone.localdate():
        return False
    with transaction.atomic():
        HomeChallenge.objects.select_for_update().filter(pk=ch.pk).first()
        before = ch.days.count()
        x = ch.days.filter(date=d).first()
        if result is None:
            result = "ind" if not x else ("help" if x.result == "ind" else "")
        if not result:
            if x:
                x.delete()
        elif x:
            x.result = result
            x.save(update_fields=["result"])
        else:
            ChallengeDay.objects.create(challenge=ch, date=d, result=result, recorded_by=user)
        after = ch.days.count()
    return before < ch.target_days <= after


def streak_label(n):
    if n <= 0:
        return ""
    return "أسبوع مكتمل" if n == 1 else "أسبوعان متتاليان" if n == 2 else f"{n} أسابيع متتالية" if n <= 10 else f"{n} أسبوعاً متتالياً"
