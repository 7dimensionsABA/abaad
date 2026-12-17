"""الانتظام مقابل التقدّم: نسبة الحضور الأسبوعية بجانب متوسط الأداء المستقل في الجلسات.

نقارن التغيّر في الأداء بعد الأسابيع المنتظمة (حضور 80% فأكثر) وغير المنتظمة. هي ملاحظة لا إثبات سبب،
ولا تُكتب إلا إذا توفرت أسابيع كافية في الجهتين.
"""
from datetime import timedelta

from django.utils import timezone

WEEKS = 12
GOOD = 80
MIN_WEEKS = 2


def _wstart(d):
    return d - timedelta(days=(d.weekday() + 1) % 7)


def build(child, weeks=WEEKS, today=None):
    from .models import TrialRecord
    today = today or timezone.localdate()
    start = _wstart(today) - timedelta(weeks=weeks - 1)
    days = [start + timedelta(weeks=i) for i in range(weeks)]
    rate, perf, n_appts = [], [], 0
    appts = list(child.appointments.filter(date__gte=start, date__lte=today).exclude(status="scheduled").values_list("date", "status", "reason"))
    trials = list(TrialRecord.objects.filter(goal__child=child, recorded_at__date__gte=start).exclude(phase="baseline")
                  .select_related("goal"))
    for w in days:
        we = w + timedelta(days=6)
        # غياب بسبب الأخصائي أو المركز لا يُحسب على انتظام الطفل
        wa = [s for d, s, r in appts if w <= d <= we and not (s == "absent" and r in ("therapist", "center"))]
        n_appts += len(wa)
        rate.append(round(sum(1 for s in wa if s == "attended") * 100 / len(wa)) if wa else None)
        wt = [t.pct for t in trials if w <= timezone.localtime(t.recorded_at).date() <= we and (t.total or t.value is not None)]
        perf.append(round(sum(wt) / len(wt)) if wt else None)
    total = [r for r in rate if r is not None]
    overall = None
    if n_appts:
        att = sum(1 for d, s, r in appts if s == "attended")
        counted = sum(1 for d, s, r in appts if not (s == "absent" and r in ("therapist", "center")))
        overall = round(att * 100 / counted) if counted else None
    # التغيّر في الأداء من الأسبوع إلى الذي يليه، مصنّفاً بانتظام الأسبوع
    good, low = [], []
    prev = None
    for i, p in enumerate(perf):
        if p is None:
            continue
        if prev is not None and rate[i] is not None:
            (good if rate[i] >= GOOD else low).append(p - prev)
        prev = p
    insight = None
    if len(good) >= MIN_WEEKS and len(low) >= MIN_WEEKS:
        g, l = sum(good) / len(good), sum(low) / len(low)
        insight = {"good": round(g, 1), "low": round(l, 1), "diff": round(g - l, 1)}
    return {"labels": [f"{w.day}/{w.month}" for w in days], "rate": rate, "perf": perf, "overall": overall,
            "weeks_with_data": len(total), "insight": insight, "enough": len(total) >= 3}


def sentence(data, name="الطفل"):
    """جملة واحدة واضحة، دون ادعاء سببية."""
    if not data or data["overall"] is None:
        return ""
    s = f"نسبة حضور {name} في آخر {WEEKS} أسبوعاً {data['overall']}%."
    ins = data.get("insight")
    if ins:
        if ins["diff"] >= 2:
            s += (f" لوحظ أن الأداء تحسّن في الأسابيع المنتظمة بمتوسط {ins['good']:+g} نقطة أسبوعياً، "
                  f"مقابل {ins['low']:+g} في الأسابيع التي غاب فيها.")
        elif ins["diff"] <= -2:
            s += " لم يظهر أثر واضح للغياب على الأداء في هذه الفترة."
        else:
            s += " كان تغيّر الأداء متقارباً في الأسابيع المنتظمة وغير المنتظمة."
    elif data["overall"] < GOOD:
        s += " الانتظام في الجلسات من أهم ما يساعد على ثبات التقدّم."
    return s
