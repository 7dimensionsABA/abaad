"""منطق التحليل: الإتقان، الركود، تجميع بيانات السلوك، خط الأساس، التقييم الوظيفي، التقرير الشهري، مؤشرات الإدارة."""
from collections import Counter, defaultdict, OrderedDict
from datetime import date, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from .models import (FUNCTIONS, MEASURES, BehaviorPlan, BehaviorRecord, Child, Goal,
                     Session, TrialRecord, User)

FN = dict(FUNCTIONS)
MEASURE_LABEL = dict(MEASURES)
UNIT = {"freq": "مرات/يوم", "dur": "دقائق/يوم", "int": "% من الفواصل", "abc": "حوادث/يوم"}

# خيارات سريعة لتسجيل ABC وما تدل عليه من وظيفة محتملة
ANTECEDENTS = OrderedDict([
    ("طُلبت منه مهمة أو تعليمات", "esc"),
    ("انتقال من نشاط لآخر", "esc"),
    ("انشغال الكبار عنه / تجاهل", "att"),
    ("انتباه موجّه لطفل آخر", "att"),
    ("منع أو سحب شيء يحبه", "tan"),
    ("قول «لا» أو انتهاء وقت اللعب", "tan"),
    ("وحده بدون نشاط", "sen"),
    ("ضوضاء أو مثيرات حسية", "sen"),
])
CONSEQUENCES = OrderedDict([
    ("حصل على انتباه / تهدئة / كلام", "att"),
    ("توبيخ أو نقاش", "att"),
    ("أُوقفت المهمة أو أُجّلت", "esc"),
    ("أُبعد عن الموقف", "esc"),
    ("أُعطي الشيء المطلوب", "tan"),
    ("لم يحدث شيء / استمر السلوك", "sen"),
])

SUGGESTIONS = {
    "att": {
        "pre": ["جدول انتباه منتظم (انتباه غير مشروط كل بضع دقائق)", "مدح السلوك المناسب فوراً", "إشراك الطفل في نشاط مع الكبار"],
        "alt": ["تعليم طلب الانتباه بطريقة مناسبة (نداء، لمسة، بطاقة)"],
        "con": ["تجاهل مخطط للسلوك مع ضمان السلامة", "انتباه فوري عند السلوك البديل"],
    },
    "esc": {
        "pre": ["تقسيم المهمة إلى خطوات قصيرة", "تقديم خيارات للطفل", "جدول بصري وإنذار مسبق قبل الانتقال", "البدء بمهام سهلة ثم الصعبة (الزخم السلوكي)"],
        "alt": ["تعليم طلب استراحة أو مساعدة"],
        "con": ["عدم إنهاء المهمة بسبب السلوك مع توجيه متدرج", "استراحة قصيرة بعد الطلب المناسب"],
    },
    "tan": {
        "pre": ["إنذار مسبق قبل سحب المعزز", "جدول بصري يوضح متى يحصل عليه", "إتاحة بدائل مفضلة"],
        "alt": ["تعليم الطلب المناسب (كلمة، إشارة، بطاقة PECS)", "تعليم الانتظار تدريجياً"],
        "con": ["عدم إعطاء الشيء بعد السلوك", "إعطاؤه فوراً عند الطلب المناسب في البداية"],
    },
    "sen": {
        "pre": ["إثراء البيئة بأنشطة حسية مناسبة", "جدول أنشطة حسية منتظم"],
        "alt": ["تعليم نشاط بديل يعطي نفس الإحساس بطريقة آمنة"],
        "con": ["إعادة التوجيه لنشاط بديل", "تعزيز فترات عدم حدوث السلوك (DRO)"],
    },
}


# ---------------------------------------------------------------- المهارات
def goal_sessions(goal):
    """سجلات الهدف مرتبة زمنياً مع النسبة لكل سجل."""
    return list(goal.trials.order_by("recorded_at"))


def goal_status(goal):
    """تحليل الهدف: آخر نسبة، الاتجاه، اقتراح الإتقان، تنبيه الركود."""
    recs = [r for r in goal_sessions(goal) if r.total]
    out = {"n": len(recs), "last": recs[-1].pct if recs else None, "mastery": False, "stagnant": False, "trend": "", "label": "لا توجد بيانات"}
    if not recs:
        return out
    k = goal.mastery_sessions
    tail = [r for r in recs if r.phase != "baseline"][-k:]
    if len(tail) >= k and all(r.pct >= goal.mastery_pct for r in tail):
        out["mastery"] = True
    last5 = [r.pct for r in recs[-5:]]
    if len(last5) >= 4:
        first, second = sum(last5[: len(last5) // 2]) / (len(last5) // 2), sum(last5[len(last5) // 2:]) / (len(last5) - len(last5) // 2)
        diff = second - first
        out["trend"] = "up" if diff > 5 else ("down" if diff < -5 else "flat")
        if out["trend"] != "up" and second < goal.mastery_pct and not out["mastery"]:
            out["stagnant"] = True
    if goal.status == "mastered":
        out["label"] = "متقن"
    elif out["mastery"]:
        out["label"] = "حقق معيار الإتقان — يُقترح نقله للمحافظة"
    elif out["stagnant"]:
        out["label"] = "راكد — يحتاج مراجعة طريقة التدريس أو التلقين"
    elif len(recs) < 3:
        out["label"] = "بيانات قليلة"
    elif out["trend"] == "up":
        out["label"] = "يتحسن"
    else:
        out["label"] = "مستمر"
    return out


def goal_chart(goal):
    recs = [r for r in goal_sessions(goal) if r.total]
    return {
        "labels": [timezone.localtime(r.recorded_at).strftime("%m-%d") for r in recs],
        "values": [r.pct for r in recs],
        "phases": [r.phase for r in recs],
        "criterion": goal.mastery_pct,
    }


# ---------------------------------------------------------------- السلوك
def behavior_daily(records, measure):
    """قيمة يومية واحدة لكل يوم حسب طريقة القياس."""
    days = defaultdict(list)
    for r in records:
        if r.measure != measure:
            continue
        days[timezone.localtime(r.recorded_at).date()].append(r)
    out = []
    for d in sorted(days):
        rs = days[d]
        if measure in ("freq", "dur"):
            v = sum(r.value for r in rs)
        elif measure == "int":
            tot = sum(r.intervals_total for r in rs)
            v = round(sum(r.intervals_yes for r in rs) * 100 / tot, 1) if tot else round(sum(r.value for r in rs) / len(rs), 1)
        else:
            v = len(rs)
        out.append((d, round(v, 2)))
    return out


def behavior_phase_for(child, behavior):
    """المرحلة الافتراضية للتسجيل: «بعد التدخل» إذا بدأ التدخل في خطة هذا السلوك."""
    p = child.behavior_plans.filter(behavior=behavior).first()
    return "intervention" if p and p.intervention_start and p.intervention_start <= timezone.localdate() else "baseline"


def split_phases(daily, start):
    base = [v for d, v in daily if not start or d < start]
    inter = [v for d, v in daily if start and d >= start]
    return base, inter


def mean(xs):
    return round(sum(xs) / len(xs), 2) if xs else None


def baseline_summary(child, behavior, measure, start=None):
    """ملخص خط الأساس من التسجيلات المعلَّمة «قبل التدخل»."""
    recs = child.behavior_records.filter(behavior=behavior, phase="baseline")
    base = behavior_daily(recs, measure)
    if not base:
        return None
    vals = [v for _, v in base]
    return (f"خط الأساس من {len(base)} يوم تسجيل ({base[0][0]} إلى {base[-1][0]}) بطريقة {MEASURE_LABEL[measure]}: "
            f"المتوسط {mean(vals)} {UNIT[measure]}، الأدنى {min(vals)}، الأعلى {max(vals)}.")


def function_scores(records):
    sc = Counter()
    ants, cons = Counter(), Counter()
    for r in records:
        if r.measure != "abc":
            continue
        if r.antecedent:
            ants[r.antecedent] += 1
            if r.antecedent in ANTECEDENTS:
                sc[ANTECEDENTS[r.antecedent]] += 1
        if r.consequence:
            cons[r.consequence] += 1
            if r.consequence in CONSEQUENCES:
                sc[CONSEQUENCES[r.consequence]] += 2  # العاقبة أقوى دلالة على الوظيفة
    return sc, ants, cons


def fba_text(records):
    sc, ants, cons = function_scores(records)
    if not sc:
        return None, []
    top = [f for f, _ in sc.most_common(2)]
    txt = ("من سجلات ABC: أكثر ما يسبق السلوك: " + "، ".join(f"{a} ({n})" for a, n in ants.most_common(3)) +
           ". أكثر ما يتبعه: " + "، ".join(f"{c} ({n})" for c, n in cons.most_common(3)) +
           ". الوظيفة المرجّحة: " + " ثم ".join(FN[f] for f in top) + " (فرضية تحتاج تأكيد بالملاحظة).")
    return txt, top


def plan_chart(plan):
    """خط الأساس والتدخل حسب مرحلة كل تسجيل (قبل التدخل / بعد التدخل)."""
    recs = plan.child.behavior_records.filter(behavior=plan.behavior)
    bd = behavior_daily(recs.filter(phase="baseline"), plan.measure)
    idd = behavior_daily(recs.filter(phase="intervention"), plan.measure)
    points = sorted([(d, 0, v) for d, v in bd] + [(d, 1, v) for d, v in idd])
    base, inter = [v for _, _, v in bd], [v for _, _, v in idd]
    bm, im = mean(base), mean(inter)
    change = round((im - bm) * 100 / bm) if bm and im is not None else None
    first_int = next((i for i, (_, ph, _) in enumerate(points) if ph == 1), None)
    return {
        "labels": [str(d) for d, _, _ in points],
        "baseline": [v if ph == 0 else None for _, ph, v in points],
        "intervention": [v if ph == 1 else None for _, ph, v in points],
        "split": first_int if first_int else None,
        "goal": plan.goal_value,
        "base_mean": bm, "int_mean": im, "change": change, "unit": UNIT[plan.measure],
    }


# ---------------------------------------------------------------- التقرير الشهري
def month_bounds(month):
    start = month.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    return start, end


def draft_monthly_report(child, month):
    start, end = month_bounds(month)
    lines = [f"التقرير الشهري — {child.name} — {start.strftime('%Y-%m')}", ""]
    sessions = child.sessions.filter(started_at__date__gte=start, started_at__date__lt=end)
    lines.append(f"عدد الجلسات: {sessions.count()}")
    lines.append("")
    lines.append("أولاً: المهارات")
    for g in child.goals.all():
        recs = [r for r in g.trials.filter(recorded_at__date__gte=start, recorded_at__date__lt=end) if r.total]
        if not recs:
            continue
        avg = mean([r.pct for r in recs])
        st = goal_status(g)
        lines.append(f"- {g.title}: {len(recs)} سجل، متوسط الأداء {avg}%، آخر أداء {recs[-1].pct}% — {st['label']}.")
    lines.append("")
    lines.append("ثانياً: السلوك")
    recs = child.behavior_records.filter(recorded_at__date__gte=start, recorded_at__date__lt=end)
    for beh in sorted(set(recs.values_list("behavior", flat=True))):
        br = recs.filter(behavior=beh)
        m = br.first().measure
        daily = behavior_daily(br, m)
        lines.append(f"- {beh} ({MEASURE_LABEL[m]}): {len(daily)} يوم تسجيل، المتوسط {mean([v for _, v in daily])} {UNIT[m]}.")
    lines += ["", "ثالثاً: التوصيات", "- ", "", "أُعد هذا التقرير آلياً من بيانات الجلسات ويُراجع من الأخصائي والمشرف قبل الاعتماد."]
    return "\n".join(lines)


# ---------------------------------------------------------------- مؤشرات الإدارة
def center_kpis(center):
    today = timezone.localdate()
    month_start = today.replace(day=1)
    week_ago = today - timedelta(days=7)
    children = Child.objects.filter(center=center, is_active=True)
    sessions_month = Session.objects.filter(child__center=center, started_at__date__gte=month_start)
    active_week = children.filter(Q(sessions__started_at__date__gte=week_ago) | Q(behavior_records__recorded_at__date__gte=week_ago)).distinct().count()
    goals = Goal.objects.filter(child__center=center)
    mastered_month = goals.filter(status="mastered", mastered_at__gte=month_start).count()
    therapists = (User.objects.filter(center=center, role__in=["therapist", "supervisor", "center_admin"])
                  .annotate(n=Count("session", filter=Q(session__started_at__date__gte=month_start)))
                  .order_by("-n"))
    alerts = []
    for g in goals.filter(status="active").select_related("child")[:400]:
        st = goal_status(g)
        if st["mastery"]:
            alerts.append(("ok", g, "حقق معيار الإتقان"))
        elif st["stagnant"]:
            alerts.append(("warn", g, "راكد"))
    inactive = [c for c in children if not c.sessions.filter(started_at__date__gte=week_ago).exists()]
    plans_pending = BehaviorPlan.objects.filter(child__center=center, status="draft").count()
    return {
        "children": children.count(), "active_week": active_week, "sessions_month": sessions_month.count(),
        "mastered_month": mastered_month, "active_goals": goals.filter(status="active").count(),
        "therapists": therapists, "alerts": alerts[:30], "inactive": inactive[:30], "plans_pending": plans_pending,
        "behavior_month": BehaviorRecord.objects.filter(child__center=center, recorded_at__date__gte=month_start).count(),
    }
