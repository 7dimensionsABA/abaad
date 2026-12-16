"""منطق التحليل: الإتقان، الركود، تجميع بيانات السلوك، خط الأساس، التقييم الوظيفي، التقرير الشهري، مؤشرات الإدارة."""
from collections import Counter, defaultdict, OrderedDict
from datetime import date, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from .models import (FUNCTIONS, INTERVAL_MEASURES, MEASURES, BehaviorPlan, BehaviorRecord, Child, Goal,
                     GoalProbe, Session, TrialRecord, User)

FN = dict(FUNCTIONS)
MEASURE_LABEL = dict(MEASURES)
UNIT = {"freq": "مرات/يوم", "dur": "دقائق/يوم", "lat": "ثانية (متوسط)", "int": "% من الفواصل", "wint": "% من الفواصل",
        "mts": "% من العيّنات", "abc": "حوادث/يوم"}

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
    out["last_total"], out["last_correct"] = recs[-1].total, recs[-1].correct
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


def goal_chart(goal, target=None):
    recs = [r for r in goal_sessions(goal) if r.total and (target is None or r.target_id == target.pk)]
    d = {
        "labels": [timezone.localtime(r.recorded_at).strftime("%m-%d") for r in recs],
        "values": [r.pct for r in recs],
        "phases": [r.phase for r in recs],
        "criterion": goal.mastery_pct,
    }
    if goal.kind == "num":
        unit = goal.get_unit_display() if goal.unit else ""
        d.update({"values": [r.value for r in recs], "criterion": goal.target_value, "unit": unit,
                  "ylabel": (unit or "القيمة") + (" (الأقل أفضل)" if goal.direction == "down" else "")})
    elif goal.kind == "assist":
        d["ylabel"] = "% محاولات بالمستوى المستهدف أو أعلى"
    return d


def score_sequence(goal, raw, phase):
    """يحوّل تسجيل الجلسة لهدف إلى أعداد السجل حسب طريقة القياس. يعيد None إذا لا توجد بيانات."""
    if goal.kind == "num":
        vals = []
        for s in raw:
            try:
                v = float(str(s).lstrip("#"))
            except ValueError:
                continue
            if v >= 0 and v < 1e7:
                vals.append(round(v, 2))
        if not vals:
            return None
        best = min(vals) if goal.direction == "down" else max(vals)
        t = goal.target_value
        ok = sum(1 for v in vals if t is not None and ((v <= t) if goal.direction == "down" else (v >= t)))
        return {"value": best, "correct": ok, "incorrect": len(vals) - ok, "prompted_correct": 0, "prompted_incorrect": 0,
                "sequence": " ".join("#%g" % v for v in vals)[:500]}
    if goal.kind == "assist":
        lv = [int(s[1]) for s in raw if len(s) == 2 and s[0] == "A" and s[1] in "012345"]
        if not lv:
            return None
        tgt = goal.assist_target
        return {"correct": sum(1 for x in lv if x >= tgt), "incorrect": sum(1 for x in lv if x == 0 and tgt > 0),
                "prompted_correct": sum(1 for x in lv if 0 < x < tgt), "prompted_incorrect": 0,
                "sequence": " ".join("A%d" % x for x in lv)[:500]}
    seq = [s for s in raw if s in ("+", "-", "P+", "P-")]
    if phase != "training":
        seq = [s for s in seq if s in ("+", "-")]
    if not seq:
        return None
    return {"correct": seq.count("+"), "incorrect": seq.count("-"), "prompted_correct": seq.count("P+"),
            "prompted_incorrect": seq.count("P-"), "sequence": " ".join(seq)[:500]}


def goal_units(goals, since=None):
    """عدّ الأهداف بالأهداف الفرعية: كل هدف فرعي يُحسب هدفاً مستقلاً، والهدف بلا أهداف فرعية (أو تحليل المهمة) يُحسب واحداً.

    since: لحساب ما أُتقن منذ تاريخ معيّن.
    """
    out = {"main": 0, "sub": 0, "total": 0, "active": 0, "mastered": 0, "paused": 0, "mastered_since": 0}
    for g in goals:
        out["main"] += 1
        ts = list(g.targets.all()) if g.kind != "ta" else []
        units = [(t.status == "mastered" or g.status == "mastered", t.mastered_at or g.mastered_at) for t in ts] or \
                [(g.status == "mastered", g.mastered_at)]
        out["sub"] += len(ts)
        for done, when in units:
            out["total"] += 1
            if done:
                out["mastered"] += 1
                if since and when and when >= since:
                    out["mastered_since"] += 1
            elif g.status == "paused":
                out["paused"] += 1
            else:
                out["active"] += 1
    return out


def target_rows(goal, today=None):
    """أداء كل هدف فرعي مستقلاً: عدد الجلسات، آخر نسبة، وهل حقق معيار الإتقان."""
    if goal.kind == "ta":
        return []
    recs = [r for r in goal_sessions(goal) if r.total and r.target_id]
    out = []
    for t in goal.targets.all():
        rs = [r for r in recs if r.target_id == t.pk]
        tail = [r for r in rs if r.phase != "baseline"][-goal.mastery_sessions:]
        met = len(tail) >= goal.mastery_sessions and all(r.pct >= goal.mastery_pct for r in tail)
        out.append({"t": t, "n": len(rs), "last": rs[-1].pct if rs else None, "last_value": rs[-1].value if rs else None,
                    "met": met and t.status == "active", "chart": goal_chart(goal, t) if rs else None})
    return out


# ---------------------------------------------------------------- السلوك
def behavior_daily(records, measure, rate=False):
    """قيمة يومية واحدة لكل يوم حسب طريقة القياس.

    rate=True مع التكرار: المعدل في الساعة (مجموع المرات ÷ مجموع دقائق الملاحظة × 60)،
    حتى لا تُقارن 6 مرات في نصف ساعة بـ6 مرات في 3 ساعات."""
    days = defaultdict(list)
    for r in records:
        if r.measure != measure:
            continue
        days[timezone.localtime(r.recorded_at).date()].append(r)
    out = []
    for d in sorted(days):
        rs = days[d]
        mins = sum(r.observation_minutes or 0 for r in rs)
        if measure == "freq" and rate and mins > 0:
            v = sum(r.value for r in rs) * 60 / mins
        elif measure in ("freq", "dur"):
            v = sum(r.value for r in rs)
        elif measure == "lat":
            # متوسط الكمون موزوناً بعدد المحاولات (intervals_total = عدد المحاولات المقاسة)
            n = sum(max(r.intervals_total, 1) for r in rs)
            v = sum(r.value * max(r.intervals_total, 1) for r in rs) / n
        elif measure in INTERVAL_MEASURES:
            tot = sum(r.intervals_total for r in rs)
            v = round(sum(r.intervals_yes for r in rs) * 100 / tot, 1) if tot else round(sum(r.value for r in rs) / len(rs), 1)
        else:
            v = len(rs)
        out.append((d, round(v, 2)))
    return out


def replacement_plan(child, name):
    """الخطة التي يكون هذا الاسم سلوكها البديل المقاس (إن وُجدت)."""
    return child.behavior_plans.filter(replacement_name=name).exclude(replacement_name="").first() if name else None


def behavior_phase_for(child, behavior):
    """المرحلة الافتراضية للتسجيل: «بعد التدخل» إذا بدأ التدخل في خطة هذا السلوك (أو الخطة التي هو سلوكها البديل)."""
    p = child.behavior_plans.filter(behavior=behavior).first() or replacement_plan(child, behavior)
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


def plan_uses_rate(recs, measure):
    """التكرار يُحسب معدلاً في الساعة إذا سُجّل زمن الملاحظة في كل التسجيلات."""
    if measure != "freq":
        return False
    rs = [r for r in recs if r.measure == "freq"]
    return bool(rs) and all((r.observation_minutes or 0) > 0 for r in rs)


def desired_down(measure):
    """السلوك المشكل يُراد خفضه؛ الكمون (زمن ما قبل ظهور السلوك) يُراد زيادته."""
    return measure != "lat"


def _slope(vals):
    """ميل خط الاتجاه (لكل نقطة) بالمربعات الصغرى."""
    n = len(vals)
    if n < 2:
        return 0.0
    mx, my = (n - 1) / 2, sum(vals) / n
    den = sum((i - mx) ** 2 for i in range(n))
    return sum((i - mx) * (v - my) for i, v in enumerate(vals)) / den if den else 0.0


def baseline_readiness(vals, down=True):
    """هل خط الأساس كافٍ لبدء التدخل؟ يعيد (الحالة، النص): ready / need / warn."""
    n = len(vals)
    if n < 3:
        return "need", f"سجّل {3 - n} {'جلسة' if 3 - n == 1 else 'جلسات'} أخرى على الأقل قبل بدء التدخل (الحد الأدنى 3، والأفضل 5)."
    m = mean(vals) or 0
    drift = _slope(vals) * (n - 1)  # التغير المقدّر من أول خط الأساس لآخره
    improving = (drift < 0) if down else (drift > 0)
    if m and improving and abs(drift) >= 0.25 * m:
        return "warn", ("السلوك يتحسن قبل التدخل. واصل القياس حتى يستقر، وإلا فقد لا يكون التحسن اللاحق بسبب الخطة.")
    sd = (sum((v - m) ** 2 for v in vals) / n) ** 0.5
    if m and sd / m > 0.5 and n < 5:
        return "warn", "القيم متذبذبة كثيراً. سجّل نقطتين أو أكثر ليتضح المستوى قبل بدء التدخل."
    return "ready", f"{n} {'نقاط' if n <= 10 else 'نقطة'} مستقرة بمتوسط {round(m, 1):g}. يمكنك بدء التدخل."


def _aim_line(dates, start, base_mean, goal, goal_date):
    """خط الهدف: من متوسط خط الأساس عند بدء التدخل إلى القيمة المستهدفة في تاريخ الهدف."""
    if base_mean is None or goal is None or not start or not goal_date or goal_date <= start:
        return [None] * len(dates)
    span = (goal_date - start).days
    out = []
    for d in dates:
        if d < start:
            out.append(None)
        elif d >= goal_date:
            out.append(round(goal, 2))
        else:
            out.append(round(base_mean + (goal - base_mean) * (d - start).days / span, 2))
    return out


def plan_chart(plan):
    """خط الأساس والتدخل حسب مرحلة كل تسجيل (قبل التدخل / بعد التدخل)، مع خط الهدف وتقييم التدخل."""
    recs = plan.child.behavior_records.filter(behavior=plan.behavior)
    rate = plan_uses_rate(recs, plan.measure)
    bd = behavior_daily(recs.filter(phase="baseline"), plan.measure, rate)
    idd = behavior_daily(recs.filter(phase="intervention"), plan.measure, rate)
    points = sorted([(d, 0, round(v, 2)) for d, v in bd] + [(d, 1, round(v, 2)) for d, v in idd])
    rep = replacement_series(plan)
    if rep:  # أيام سُجّل فيها البديل فقط تُضاف محوراً بلا قيمة للسلوك المشكل
        have = {d for d, _, _ in points}
        start0 = plan.intervention_start
        points = sorted(points + [(d, 0 if not start0 or d < start0 else 1, None) for d in rep["days"] if d not in have])
    bm, im = mean([v for _, v in bd]), mean([v for _, v in idd])
    change = round((im - bm) * 100 / bm) if bm and im is not None else None
    first_int = next((i for i, (_, ph, _) in enumerate(points) if ph == 1), None)
    start = plan.intervention_start or (idd[0][0] if idd else None)
    base = [v for _, ph, v in points if ph == 0 and v is not None]
    inter = [v for _, ph, v in points if ph == 1 and v is not None]
    dates = [d for d, _, _ in points]
    aim = _aim_line(dates, start, bm, plan.goal_value, plan.goal_date)
    unit = "مرة/ساعة" if rate else UNIT[plan.measure]
    if rep:
        rep["values"] = [rep["by_day"].get(d) for d in dates]
    ch = {
        "replacement": {"name": rep["name"], "values": rep["values"], "unit": rep["unit"]} if rep else None,
        "labels": [str(d) for d in dates],
        "baseline": [v if ph == 0 else None for _, ph, v in points],
        "intervention": [v if ph == 1 else None for _, ph, v in points],
        "aim": aim if any(v is not None for v in aim) else None,
        "split": first_int if first_int else None,
        "goal": plan.goal_value,
        "base_mean": bm, "int_mean": im, "change": change, "unit": unit, "rate": rate,
    }
    ch["eval"] = evaluate_plan(plan, base, inter, [a for a, (_, ph, v) in zip(aim, points) if ph == 1 and v is not None], ch)
    # تغييرات المراحل والأحداث: خط عمودي عند أول يوم مسجّل في تاريخها أو بعده
    ch["events"] = []
    for e in plan.events.all():
        i = next((k for k, d in enumerate(dates) if d >= e.date), None)
        if i is not None and i > 0:
            ch["events"].append({"i": i, "label": e.label, "kind": e.kind})
    from . import bip_tools as T
    fid = T.fidelity_summary(plan)
    if fid["low"] and inter and (not ch["eval"]["verdict"] or ch["eval"]["verdict"][0] != "good"):
        ch["eval"]["alerts"].insert(0, ("warn", "الالتزام بتطبيق الخطة منخفض",
                                        f"متوسط آخر التحققات {fid['recent']:g}% (المقبول {T.FIDELITY_MIN}% فأكثر). "
                                        "حسّن تطبيق الخطة وتدريب الفريق قبل الحكم عليها أو تغييرها."))
    ch["eval"]["fidelity"] = fid["recent"]
    ch["eval"]["severity"] = T.severity_summary(plan)
    if rep:
        ch["eval"]["replacement"] = evaluate_replacement(plan, rep)
        if ch["eval"]["replacement"] and ch["eval"]["sentence"]:
            ch["eval"]["sentence"] = ch["eval"]["sentence"][:-1] + "، " + ch["eval"]["replacement"]["sentence"] + "."
    return ch


def replacement_series(plan):
    """تسجيلات السلوك البديل المقاس، قيمة يومية بطريقة قياسه."""
    name = (plan.replacement_name or "").strip()
    if not name:
        return None
    recs = list(plan.child.behavior_records.filter(behavior=name).exclude(measure="abc"))
    if not recs:
        return None
    m = Counter(r.measure for r in recs).most_common(1)[0][0]
    rate = plan_uses_rate(recs, m)
    daily = behavior_daily(recs, m, rate)
    return {"name": name, "measure": m, "unit": "مرة/ساعة" if rate else UNIT[m], "days": [d for d, _ in daily],
            "by_day": {d: round(v, 2) for d, v in daily}}


def evaluate_replacement(plan, rep):
    """البديل يُراد زيادته: متوسطه قبل التدخل مقابل بعده."""
    start = plan.intervention_start
    before = [v for d, v in rep["by_day"].items() if not start or d < start]
    after = [v for d, v in rep["by_day"].items() if start and d >= start]
    bm, am = mean(before), mean(after)
    if am is None:
        return None
    u = rep["unit"]
    if bm:
        c = round((am - bm) * 100 / bm)
        word = (f"{'ارتفع' if c > 0 else 'انخفض'} السلوك البديل «{rep['name']}» من {bm:g} إلى {am:g} {u}" if c else
                f"بقي السلوك البديل «{rep['name']}» عند {am:g} {u}")
    else:
        c = None
        word = f"ظهر السلوك البديل «{rep['name']}» بمتوسط {am:g} {u}" + (" بعد أن كان صفراً" if bm == 0 else "")
    good = (c is None and am > 0) or (c is not None and c >= 10)
    return {"before": bm, "after": am, "change": c, "unit": u, "good": good, "sentence": word}


def evaluate_plan(plan, base, inter, aim_int, ch):
    """تقييم التدخل: جاهزية خط الأساس، المستوى، الاتجاه، سرعة الأثر، عدم التداخل، وقواعد القرار."""
    down = desired_down(plan.measure)
    better = (lambda a, b: a < b) if down else (lambda a, b: a > b)
    ev = {"down": down, "readiness": None, "level": ch["change"], "trend": None, "immediacy": None, "pnd": None,
          "alerts": [], "verdict": None, "sentence": ""}
    if base:
        ev["readiness"] = baseline_readiness(base, down)
    if not inter:
        return ev
    bm, im = ch["base_mean"], ch["int_mean"]
    # الاتجاه داخل مرحلة التدخل
    if len(inter) >= 3 and im:
        drift = _slope(inter) * (len(inter) - 1)
        if abs(drift) < 0.1 * max(im, bm or 0, 1e-9):
            ev["trend"] = ("flat", "ثابت")
        elif better(drift, 0):
            ev["trend"] = ("good", "يتحسن")
        else:
            ev["trend"] = ("bad", "يسوء")
    # سرعة الأثر: آخر 3 نقاط قبل التدخل مقابل أول 3 بعده
    if len(base) >= 2 and len(inter) >= 2:
        b3, i3 = mean(base[-3:]), mean(inter[:3])
        if b3:
            ev["immediacy"] = round((i3 - b3) * 100 / b3)
    # عدم التداخل: نسبة نقاط التدخل الأفضل من أفضل نقطة في خط الأساس
    if len(base) >= 3:
        edge = min(base) if down else max(base)
        ev["pnd"] = round(sum(1 for v in inter if better(v, edge)) * 100 / len(inter))
    # قواعد القرار
    n = len(inter)
    if n <= 5 and bm and len(inter) >= 2 and not better(mean(inter[:3]), bm) and abs(mean(inter[:3]) - bm) >= 0.2 * bm:
        ev["alerts"].append(("info", "ارتفاع في بداية التدخل",
                             "قد يكون انفجار انطفاء متوقعاً عند إيقاف التعزيز. لا تتوقف عن الخطة، وطبّق خطة السلامة، وراقب الأيام القادمة."))
    last3 = inter[-3:]
    aim3 = [a for a in aim_int[-3:] if a is not None]
    if n >= 3 and len(aim3) == 3 and all(not better(v, a) and v != a for v, a in zip(last3, aim3)):
        ev["alerts"].append(("warn", "راجع الخطة", "آخر 3 نقاط أسوأ من خط الهدف. تحقق من تطبيق الخطة، ومن فرضية الوظيفة، وقوة المعزز."))
    if plan.goal_value is not None and n >= 3 and all(v == plan.goal_value or better(v, plan.goal_value) for v in last3):
        ev["alerts"].append(("ok", "تحقق الهدف", "آخر 3 نقاط عند الهدف أو أفضل. فكّر في الانتقال للمحافظة وتخفيف جدول التعزيز تدريجياً."))
    elif n >= 6 and ch["change"] is not None and not (ch["change"] <= -10 if down else ch["change"] >= 10):
        ev["alerts"].append(("warn", "لا تحسن واضح", f"بعد {n} أيام تسجيل من التدخل لم يتحسن السلوك عن خط الأساس. راجع الخطة مع المشرف."))
    # الحكم العام
    c = ch["change"]
    if c is not None and n >= 3:
        gain = -c if down else c
        ev["verdict"] = ("good", "تحسن واضح") if gain >= 30 else (("partial", "تحسن جزئي") if gain >= 10 else ("none", "لا تحسن بعد"))
    # جملة للتقرير
    if bm is not None and im is not None:
        u = ch["unit"]
        if c is None:
            word = f"بلغ متوسطه {im:g} {u} بعد التدخل"
        elif (c < 0) == down and c != 0:
            word = f"{'انخفض' if c < 0 else 'ارتفع'} بنسبة {abs(c)}% عن خط الأساس (من {bm:g} إلى {im:g} {u})"
        elif c == 0:
            word = f"بقي عند مستوى خط الأساس ({bm:g} {u})"
        else:
            word = f"{'ارتفع' if c > 0 else 'انخفض'} بنسبة {abs(c)}% عن خط الأساس (من {bm:g} إلى {im:g} {u})، ويحتاج مراجعة الخطة"
        tail = f"، واتجاهه {ev['trend'][1]}" if ev["trend"] else ""
        ev["sentence"] = f"سلوك «{plan.behavior}»: بعد {n} {'أيام' if 3 <= n <= 10 else ('يوماً' if n > 10 else 'يوم')} تسجيل من التدخل {word}{tail}."
    return ev


# ---------------------------------------------------------------- اتفاق المراقبين
def _tokens(s):
    return [t for t in (s or "").replace(",", " ").split() if t]


def compute_ioa(kind, primary_data="", secondary_data="", primary_value=None, secondary_value=None):
    """نسبة الاتفاق بين مراقبين. محاولة بمحاولة / فاصل بفاصل: تطابق كل عنصر بترتيبه.
    العدد الكلي / المدة: الأصغر ÷ الأكبر × 100."""
    if kind in ("trial", "interval"):
        a, b = _tokens(primary_data), _tokens(secondary_data)
        if not a or len(a) != len(b):
            raise ValueError("يجب أن يكون عدد المحاولات أو الفواصل متساوياً عند المراقبين")
        return round(sum(1 for x, y in zip(a, b) if x == y) * 100 / len(a), 1)
    if primary_value is None or secondary_value is None or primary_value < 0 or secondary_value < 0:
        raise ValueError("أدخل قيمة كل مراقب")
    hi, lo = max(primary_value, secondary_value), min(primary_value, secondary_value)
    return 100.0 if hi == 0 else round(lo * 100 / hi, 1)


def ioa_summary(records):
    vals = [r.agreement for r in records]
    return {"n": len(vals), "mean": mean(vals), "below": sum(1 for v in vals if v < 80)}


IOA_MIN_AGREEMENT = 80   # الحد الأدنى المقبول لنسبة الاتفاق
IOA_MIN_COVERAGE = 20    # نسبة الجلسات التي يُوصى بقياس الاتفاق فيها (20–33%)


def ioa_overview(children, days=30):
    """لوحة المشرف لاتفاق الملاحظين: لكل طفل عدد الجلسات وعدد قياسات الاتفاق ونسبة التغطية ومتوسط الاتفاق،
    ولكل ملاحظ عدد مشاركاته ومتوسط اتفاقه، وآخر القياسات المنخفضة."""
    from .models import IOARecord, Session
    since = timezone.localdate() - timedelta(days=days - 1)
    children = list(children)
    ids = [c.pk for c in children]
    recs = list(IOARecord.objects.filter(child_id__in=ids, date__gte=since)
                .select_related("child", "goal", "primary_observer", "secondary_observer"))
    sess = dict(Session.objects.filter(child_id__in=ids, started_at__date__gte=since)
                .values_list("child_id").annotate(n=Count("id")).values_list("child_id", "n"))
    by_child = defaultdict(list)
    for r in recs:
        by_child[r.child_id].append(r)
    rows = []
    for c in children:
        rs, n_s = by_child.get(c.pk, []), sess.get(c.pk, 0)
        avg = mean([r.agreement for r in rs])
        cov = round(len(rs) * 100 / n_s) if n_s else None
        if n_s == 0 and not rs:
            status, tag, rank = "لا جلسات في الفترة", "", 5
        elif not rs:
            status, tag, rank = "لا يوجد قياس اتفاق", "bad", 0
        elif avg is not None and avg < IOA_MIN_AGREEMENT:
            status, tag, rank = "اتفاق منخفض", "bad", 1
        elif cov is not None and cov < IOA_MIN_COVERAGE:
            status, tag, rank = "تغطية أقل من المطلوب", "warn", 2
        else:
            status, tag, rank = "جيد", "ok", 3
        rows.append({"child": c, "sessions": n_s, "n": len(rs), "coverage": cov, "mean": avg,
                     "last": max((r.date for r in rs), default=None), "status": status, "tag": tag, "rank": rank})
    rows.sort(key=lambda x: (x["rank"], -(x["sessions"])))
    obs = defaultdict(list)
    for r in recs:
        for u in {r.primary_observer, r.secondary_observer} - {None}:
            obs[u].append(r.agreement)
    observers = sorted([{"user": u, "n": len(v), "mean": mean(v), "below": sum(1 for x in v if x < IOA_MIN_AGREEMENT)}
                        for u, v in obs.items()], key=lambda x: (x["mean"] or 0))
    total_s = sum(sess.values())
    return {"rows": rows, "observers": observers, "n": len(recs), "mean": mean([r.agreement for r in recs]),
            "below": [r for r in recs if r.agreement < IOA_MIN_AGREEMENT][:20],
            "below_n": sum(1 for r in recs if r.agreement < IOA_MIN_AGREEMENT),
            "coverage": round(len(recs) * 100 / total_s) if total_s else None, "sessions": total_s,
            "missing": sum(1 for x in rows if x["rank"] == 0), "min_agree": IOA_MIN_AGREEMENT, "min_cov": IOA_MIN_COVERAGE}


# ---------------------------------------------------------------- تقييم التفضيلات (العرض الزوجي)
def preference_results(items, trials):
    """نسبة الاختيار لكل عنصر = مرات اختياره ÷ مرات عرضه × 100، مرتبة تنازلياً مع مستوى التفضيل."""
    shown, chosen = [0] * len(items), [0] * len(items)
    for t in trials:
        if not isinstance(t, (list, tuple)) or len(t) != 3:
            continue
        a, b, c = t
        if not (isinstance(a, int) and isinstance(b, int) and 0 <= a < len(items) and 0 <= b < len(items)):
            continue
        shown[a] += 1
        shown[b] += 1
        if c in (a, b):
            chosen[c] += 1
    out = []
    for i, it in enumerate(items):
        pct = round(chosen[i] * 100 / shown[i]) if shown[i] else 0
        level = "عالٍ" if pct >= 80 else ("متوسط" if pct >= 50 else "منخفض")
        out.append({"name": it.get("name", ""), "img": it.get("img", ""), "icon": it.get("icon", ""), "pct": pct, "chosen": chosen[i], "shown": shown[i], "level": level})
    out.sort(key=lambda x: (-x["pct"], x["name"]))
    no_choice = sum(1 for t in trials if isinstance(t, (list, tuple)) and len(t) == 3 and t[2] is None)
    return {"rows": out, "trials": len(trials), "no_choice": no_choice,
            "chart": {"labels": [r["name"] for r in out], "values": [r["pct"] for r in out]}}


SKILL_GROUPS = [
    ("good", "يتقدمون بشكل ملحوظ", "أغلب الأهداف ذات البيانات الحديثة تتحسن أو أُتقنت، ولا يوجد هدف راكد أو متراجع.", "ok"),
    ("partial", "تقدم جزئي", "بعض الأهداف تتحسن وبعضها راكد أو متراجع.", "p"),
    ("none", "لا يتقدمون", "لا يوجد هدف يتحسن، وتوجد أهداف راكدة أو متراجعة.", "bad"),
    ("early", "قيد المتابعة (بيانات قليلة)", "أقل من 4 تسجيلات للأهداف، لا يمكن الحكم بعد.", ""),
    ("stale", "بلا بيانات حديثة", "أهداف نشطة لم يُسجَّل لها شيء في الفترة الأخيرة.", "warn"),
]
BEHAVIOR_GROUPS = [
    ("good", "انخفاض ملحوظ", "انخفض السلوك 30% أو أكثر عن خط الأساس.", "ok"),
    ("partial", "انخفاض بسيط", "انخفض السلوك بين 10% و30%.", "p"),
    ("none", "لا انخفاض أو ارتفاع", "لم ينخفض السلوك 10% أو ارتفع بعد التدخل.", "bad"),
    ("early", "قيد المتابعة", "قبل التدخل، أو أقل من 3 أيام تسجيل بعد بدء التدخل.", ""),
    ("stale", "بلا تسجيل حديث", "لم يُسجَّل هذا السلوك في الفترة الأخيرة.", "warn"),
]


def progress_watch(children, days=14):
    """تصنيف الأطفال حسب التقدم في خطط اكتساب المهارات وفي خطط خفض المشاكل السلوكية."""
    today = timezone.localdate()
    since = today - timedelta(days=days)
    skills = {k: [] for k, *_ in SKILL_GROUPS}
    behavior = {k: [] for k, *_ in BEHAVIOR_GROUPS}
    for c in children.prefetch_related("goals", "behavior_plans"):
        active = [g for g in c.goals.all() if g.status == "active"]
        mastered_recent = [g for g in c.goals.all() if g.status == "mastered" and g.mastered_at and g.mastered_at >= today - timedelta(days=30)]
        if active:
            rows, imp, bad, stale, early = [], 0, 0, 0, 0
            for g in active:
                st = goal_status(g)
                if not g.trials.filter(recorded_at__date__gte=since).exists():
                    stale += 1
                    rows.append((g, "بلا بيانات منذ %d يوماً" % days, "warn"))
                elif st["mastery"]:
                    imp += 1
                    rows.append((g, "حقق معيار الإتقان", "ok"))
                elif st["trend"] == "up":
                    imp += 1
                    rows.append((g, "يتحسن", "ok"))
                elif st["stagnant"]:
                    bad += 1
                    rows.append((g, "راكد", "warn"))
                elif st["trend"] == "down":
                    bad += 1
                    rows.append((g, "يتراجع", "bad"))
                else:
                    early += 1
                    rows.append((g, "بيانات قليلة" if st["n"] < 4 else "مستقر", ""))
            recent = len(active) - stale
            imp += len(mastered_recent)
            if recent == 0:
                key = "stale"
            elif imp and not bad and imp * 2 >= recent:
                key = "good"
            elif imp:
                key = "partial"
            elif bad:
                key = "none"
            else:
                key = "early"
            skills[key].append({"child": c, "active": goal_units(active)["active"], "improving": imp, "mastered": mastered_recent, "rows": rows})
        for p in c.behavior_plans.all():
            recs = c.behavior_records.filter(behavior=p.behavior)
            if not recs.exists():
                continue
            item = {"child": c, "plan": p, "text": "", "change": None}
            if not recs.filter(recorded_at__date__gte=since).exists():
                item["text"] = "لا تسجيل منذ %d يوماً" % days
                behavior["stale"].append(item)
                continue
            ch = plan_chart(p) if p.intervention_start else None
            n_int = sum(1 for v in ch["intervention"] if v is not None) if ch else 0
            if not ch or n_int < 3 or ch["change"] is None:
                item["text"] = "قبل التدخل" if not p.intervention_start else "%d يوم تسجيل بعد التدخل" % n_int
                behavior["early"].append(item)
                continue
            item["change"] = ch["change"]
            item["text"] = "%+d%% عن خط الأساس" % ch["change"]
            key = "good" if ch["change"] <= -30 else ("partial" if ch["change"] <= -10 else "none")
            behavior[key].append(item)
    for v in behavior.values():
        v.sort(key=lambda x: (x["change"] if x["change"] is not None else 0))
    return {"skills": [{"key": k, "title": t, "help": h, "tag": tg, "items": skills[k]} for k, t, h, tg in SKILL_GROUPS],
            "behavior": [{"key": k, "title": t, "help": h, "tag": tg, "items": behavior[k]} for k, t, h, tg in BEHAVIOR_GROUPS]}


def family_metrics(child, days=30):
    """تفاعل الأسرة: تقييم الأخصائي بعد الجلسات + الالتزام بممارسة الأهداف المنزلية.
    مؤشر التفاعل (0-100) = متوسط: المشاركة، وتطبيق الواجبات، والالتزام بالممارسة هذا الأسبوع."""
    today = timezone.localdate()
    since = today - timedelta(days=days)
    week = today - timedelta(days=6)
    eng = list(child.family_engagement.filter(date__gte=since).order_by("date", "id"))
    part = mean([e.participation for e in eng])
    home = mean([e.homework for e in eng])
    attended = round(sum(1 for e in eng if e.attended) * 100 / len(eng)) if eng else None
    goals = []
    for fg in child.family_goals.filter(is_active=True):
        wk = list(fg.practices.filter(date__gte=week))
        month = list(fg.practices.filter(date__gte=since))
        adherence = min(100, round(len(wk) * 100 / fg.target_per_week)) if fg.target_per_week else None
        ind = round(sum(1 for x in month if x.result == "ind") * 100 / len(month)) if month else None
        goals.append({"fg": fg, "week": len(wk), "adherence": adherence, "independent": ind, "recent": list(fg.practices.all()[:5])})
    adh = mean([g["adherence"] for g in goals if g["adherence"] is not None])
    parts = [x for x in [part and part * 20, home and home * 20, adh] if x is not None]
    index = round(sum(parts) / len(parts)) if parts else None
    level = None if index is None else ("مرتفع" if index >= 75 else ("متوسط" if index >= 50 else "منخفض"))
    chart = {"labels": [e.date.strftime("%m-%d") for e in eng], "participation": [e.participation for e in eng],
             "homework": [e.homework for e in eng]}
    return {"index": index, "level": level, "participation": part, "homework": home, "attended": attended, "adherence": adh,
            "n_sessions": len(eng), "goals": goals, "log": list(child.family_engagement.select_related("recorded_by")[:20]), "chart": chart}


PREF_EVERY_DAYS = 30


def preference_due(child):
    """التفضيلات تتغير، فيُعاد تقييمها كل شهر. يرجع None إذا لم يحن الموعد، وإلا رسالة التنبيه."""
    last = child.preference_assessments.exclude(method="raisd").order_by("-date", "-id").first()
    if not last:
        return "لم يُجرَ تقييم تفضيلات لهذا الطفل بعد"
    days = (timezone.localdate() - last.date).days
    if days >= PREF_EVERY_DAYS:
        return f"آخر تقييم تفضيلات قبل {days} يوماً — يحتاج تقييماً جديداً"
    return None


# ---------------------------------------------------------------- تقرير الأسرة
def family_summary(child, days=30):
    """ملخص بلغة بسيطة لولي الأمر عن آخر فترة: الإنجازات، الأهداف الحالية، السلوك، التوصيات."""
    today = timezone.localdate()
    start = today - timedelta(days=days)
    mastered = list(child.goals.filter(status="mastered", mastered_at__gte=start))
    goals = []
    for g in child.goals.filter(status="active"):
        recs = [r for r in g.trials.filter(recorded_at__date__gte=start) if r.total]
        if not recs:
            continue
        st = goal_status(g)
        first, last = recs[0].pct, recs[-1].pct
        if st["mastery"]:
            word = "وصل لمستوى الإتقان 🎉"
        elif last - first >= 10:
            word = "يتحسن بشكل واضح"
        elif st["stagnant"]:
            word = "نعمل على طريقة جديدة لتعليمه"
        else:
            word = "مستمر في التدريب"
        goals.append({"title": g.title, "first": first, "last": last, "n": len(recs), "word": word})
    behaviors = []
    for p in child.behavior_plans.exclude(intervention_start=None):
        ch = plan_chart(p)
        if ch["base_mean"] is None or ch["int_mean"] is None:
            continue
        if ch["change"] is not None and ch["change"] <= -10:
            word = f"انخفض بنحو {abs(ch['change'])}% منذ بدء الخطة"
        elif ch["change"] is not None and ch["change"] >= 10:
            word = "ما زال يحتاج متابعة، ونراجع الخطة مع الفريق"
        else:
            word = "مستقر، ونواصل تطبيق الخطة"
        behaviors.append({"behavior": p.behavior, "word": word})
    sessions = child.sessions.filter(started_at__date__gte=start).count()
    notes = list(child.child_notes.filter(visible_to_parent=True)[:5])
    return {"start": start, "end": today, "days": days, "sessions": sessions, "mastered": mastered, "goals": goals,
            "behaviors": behaviors, "notes": notes}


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
    u = goal_units(child.goals.prefetch_related("targets"), since=start)
    lines.append(f"عدد الأهداف: {u['total']} (شاملة {u['sub']} هدفاً فرعياً)، قيد التدريب {u['active']}، متقنة {u['mastered']}، "
                 f"أُتقن منها هذا الشهر {u['mastered_since']}.")
    from .models import Target
    done = list(Target.objects.filter(goal__child=child, status="mastered", mastered_at__gte=start, mastered_at__lt=end)
                .select_related("goal").order_by("mastered_at"))
    if done:
        lines.append("الأهداف الفرعية المتقنة هذا الشهر: " + "، ".join(f"{t.title} ({t.goal.title})" for t in done[:40]) + ".")
    lines.append("")
    lines.append("أولاً: المهارات")
    for g in child.goals.all():
        recs = [r for r in g.trials.filter(recorded_at__date__gte=start, recorded_at__date__lt=end) if r.total]
        if not recs:
            continue
        st = goal_status(g)
        if g.kind == "num":
            u = g.get_unit_display() if g.unit else ""
            vals = [r.value for r in recs if r.value is not None]
            best = (min(vals) if g.direction == "down" else max(vals)) if vals else None
            lines.append(f"- {g.title}: {len(recs)} قياس، أفضل قيمة {best:g} {u}، آخر قيمة {recs[-1].value:g} {u}"
                         + (f"، والهدف {g.target_value:g} {u}" if g.target_value is not None else "") + f" — {st['label']}."
                         if vals else f"- {g.title}: {len(recs)} سجل — {st['label']}.")
            continue
        avg = mean([r.pct for r in recs])
        lines.append(f"- {g.title}: {len(recs)} سجل، متوسط الأداء {avg}%، آخر أداء {recs[-1].pct}% — {st['label']}.")
    lines.append("")
    lines.append("ثانياً: السلوك")
    recs = child.behavior_records.filter(recorded_at__date__gte=start, recorded_at__date__lt=end)
    for beh in sorted(set(recs.values_list("behavior", flat=True))):
        br = recs.filter(behavior=beh)
        m = br.first().measure
        daily = behavior_daily(br, m)
        lines.append(f"- {beh} ({MEASURE_LABEL[m]}): {len(daily)} يوم تسجيل، المتوسط {mean([v for _, v in daily])} {UNIT[m]}.")
    evals = [plan_chart(p)["eval"]["sentence"] for p in child.behavior_plans.exclude(intervention_start=None)]
    evals = [e for e in evals if e]
    if evals:
        lines.append("")
        lines.append("تقييم خطط خفض المشاكل السلوكية:")
        lines += [f"- {e}" for e in evals]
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
    units = goal_units(goals.prefetch_related("targets"), since=month_start)
    mastered_month = units["mastered_since"]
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
    pref_due = [c for c in children if preference_due(c)]
    plans_pending = BehaviorPlan.objects.filter(child__center=center, status="draft").count()
    return {
        "children": children.count(), "active_week": active_week, "sessions_month": sessions_month.count(),
        "mastered_month": mastered_month, "active_goals": units["active"], "units": units,
        "therapists": therapists, "alerts": alerts[:30], "inactive": inactive[:30], "plans_pending": plans_pending,
        "pref_due": pref_due[:30],
        "behavior_month": BehaviorRecord.objects.filter(child__center=center, recorded_at__date__gte=month_start).count(),
    }


# ---------------------------------------------------------------- اختبارات الاحتفاظ والتعميم
PROBE_SCHEDULE = [("m2w", 14), ("m1m", 30), ("m3m", 90)]
GEN_TARGET = 2  # عدد أبعاد التعميم المطلوب نجاحها ليُعدّ الهدف معمّماً


def probe_status(goal, today=None):
    """حالة اختبارات هدف متقن: لكل اختبار احتفاظ موعده وهل أُجري ونتيجته، وحالة التعميم."""
    today = today or timezone.localdate()
    probes = list(goal.probes.all())
    items = []
    for kind, days in PROBE_SCHEDULE:
        due = goal.mastered_at + timedelta(days=days) if goal.mastered_at else None
        done = next((p for p in probes if p.kind == kind), None)
        if done:
            state = "passed" if done.passed else "failed"
        elif due and due <= today:
            state = "overdue" if (today - due).days > 7 else "due"
        else:
            state = "upcoming"
        items.append({"kind": kind, "due": due, "probe": done, "state": state})
    gen = [p for p in probes if p.kind == "gen"]
    dims = []
    for k, label in GoalProbe.GEN_DIMS[1:]:
        tried = [p for p in gen if p.dimension == k]
        dims.append({"k": k, "label": label, "state": "passed" if any(p.passed for p in tried) else ("failed" if tried else "")})
    nxt = next((it for it in items if it["state"] in ("due", "overdue")), None)
    return {"items": items, "gen": gen, "gen_passed": sum(1 for p in gen if p.passed), "dims": dims,
            "generalized": sum(1 for d in dims if d["state"] == "passed") >= GEN_TARGET,
            "due": nxt, "failed": any(p.kind != "gen" and not p.passed for p in probes[:3])}


def probe_alerts(center, today=None):
    """تنبيه الأخصائيين بالاختبارات المستحقة (مرة واحدة لكل اختبار). يُستدعى عند فتح الصفحات، ويعمل مرة يومياً لكل مركز."""
    from django.core.cache import cache
    from .models import Notification
    today = today or timezone.localdate()
    if not center:
        return 0
    key = f"probe_alerts:{center.pk}:{today}"
    if cache.get(key):
        return 0
    cache.set(key, 1, 60 * 60 * 26)
    n = 0
    goals = (Goal.objects.filter(child__center=center, child__is_active=True, child__transferred_at__isnull=True,
                                 status="mastered", mastered_at__isnull=False)
             .select_related("child").prefetch_related("probes", "child__therapists"))
    for g in goals:
        st = probe_status(g, today)
        it = st["due"]
        if not it:
            continue
        url = f"/children/{g.child_id}/?tab=skills&probe={it['kind']}#g{g.pk}"
        users = [u for u in g.child.therapists.all() if u.is_active] or list(
            User.objects.filter(center=center, is_active=True, role__in=["supervisor", "center_admin"]))
        label = dict(GoalProbe.KINDS)[it["kind"]]
        first = g.child.name.split()[0] if g.child.name else ""
        for u in users:
            if not Notification.objects.filter(user=u, url=url).exists():
                notify(u, f"مستحق: {label} لهدف «{g.title[:80]}» — {first}. سجّله في الجلسة الحية القادمة.", url)
                n += 1
    return n


def probe_failed_alert(goal, probe):
    """تراجع في اختبار احتفاظ أو تعميم: ينبّه الأخصائيين والمشرفين ليقرروا إعادة التدريب."""
    users = set(u for u in goal.child.therapists.all() if u.is_active)
    users |= set(User.objects.filter(center=goal.child.center, is_active=True, role__in=["supervisor", "center_admin"]))
    first = goal.child.name.split()[0] if goal.child.name else ""
    txt = (f"تراجع: {probe.get_kind_display()}{' (' + probe.get_dimension_display() + ')' if probe.dimension else ''} "
           f"لهدف «{goal.title[:70]}» — {first}: {probe.pct:g}% أقل من المعيار {goal.mastery_pct}%. راجع قرار إعادة التدريب.")
    for u in users:
        notify(u, txt, f"/children/{goal.child_id}/?tab=skills#g{goal.pk}")


def probes_due(children, today=None):
    """قائمة الاختبارات المستحقة أو المتأخرة أو الفاشلة للأهداف المتقنة، مرتبة بالأولوية."""
    today = today or timezone.localdate()
    goals = Goal.objects.filter(child__in=children, status="mastered", mastered_at__isnull=False).select_related("child").prefetch_related("probes")
    due, upcoming, failed, gen_missing = [], [], [], []
    for g in goals:
        st = probe_status(g, today)
        for it in st["items"]:
            if it["state"] in ("due", "overdue"):
                due.append({"goal": g, **it})
            elif it["state"] == "upcoming" and it["due"] and it["due"] <= today + timedelta(days=7):
                upcoming.append({"goal": g, **it})
            elif it["state"] == "failed" and it["probe"].date >= today - timedelta(days=30):
                failed.append({"goal": g, **it})
        if not st["gen"] and g.mastered_at <= today - timedelta(days=14):
            gen_missing.append(g)
    due.sort(key=lambda x: x["due"])
    upcoming.sort(key=lambda x: x["due"])
    return {"due": due, "upcoming": upcoming, "failed": failed, "gen_missing": gen_missing}


# ---------------------------------------------------------------- تقييم كفاءة الأخصائيين
COMPETENCIES = [
    ("القياس وتسجيل البيانات", [
        ("m1", "يسجل بيانات المحاولات والسلوك أثناء الجلسة بدقة وفي وقتها"),
        ("m2", "يطبق طريقة القياس المناسبة (التكرار، المدة، الكمون، الفواصل)"),
        ("m3", "يقرأ الرسوم البيانية ويلاحظ تغير الأداء"),
    ]),
    ("التقييم", [
        ("a1", "يجري تقييم التفضيلات لتحديد المعززات"),
        ("a2", "يشارك في تقييم المهارات وفق الإجراءات المحددة"),
    ]),
    ("اكتساب المهارات", [
        ("s1", "يقدم التعليمات بوضوح ويهيئ انتباه الطفل قبلها"),
        ("s2", "يستخدم التلقين المناسب ويخفيه بشكل منظم"),
        ("s3", "يقدم التعزيز فوراً ووفق الجدول المحدد"),
        ("s4", "يطبق إجراء تصحيح الخطأ بشكل صحيح"),
        ("s5", "يطبق التعليم في البيئة الطبيعية واللعب"),
        ("s6", "يطبق تحليل المهام والتسلسل"),
        ("s7", "يخطط لتعميم المهارات والاحتفاظ بها"),
    ]),
    ("خفض المشاكل السلوكية", [
        ("b1", "يطبق الاستراتيجيات الوقائية في خطة السلوك"),
        ("b2", "يطبق الإطفاء والتعزيز التفاضلي كما في الخطة"),
        ("b3", "يتعامل مع الأزمات وفق خطة السلامة"),
    ]),
    ("التوثيق والمهنية", [
        ("p1", "يكتب ملاحظات الجلسة بموضوعية ووضوح"),
        ("p2", "يتواصل مع الأسرة باحترام ومهنية"),
        ("p3", "يلتزم بالسرية والأخلاقيات المهنية"),
        ("p4", "يتقبل التغذية الراجعة ويطبقها"),
        ("p5", "يلتزم بالمواعيد وتجهيز الجلسة"),
    ]),
]
COMPETENCY_LEVELS = [(3, "متقن"), (2, "يؤديه مع ملاحظات"), (1, "يحتاج تدريباً"), (0, "لم يُلاحظ")]
COMPETENCY_KEYS = {k: t for _, items in COMPETENCIES for k, t in items}


def default_framework():
    return {"domains": [{"name": g, "items": [{"k": k, "t": t} for k, t in items]} for g, items in COMPETENCIES],
            "levels": [{"v": v, "l": l} for v, l in COMPETENCY_LEVELS], "high": 90, "mid": 75}


def center_framework(center):
    """بنود المركز المخصصة إن وُجدت، وإلا الافتراضية."""
    from .models import CompetencyFramework
    fw = CompetencyFramework.objects.filter(center=center).first() if center else None
    return fw.data if fw and fw.data.get("domains") else default_framework()


def fw_items(fw):
    return {i["k"]: i["t"] for d in fw["domains"] for i in d["items"]}


def fw_max(fw):
    return max([lv["v"] for lv in fw["levels"]] or [1]) or 1


def competency_score(scores, fw=None):
    """النسبة = مجموع الدرجات ÷ (أعلى درجة × عدد البنود المقيّمة) × 100؛ الدرجة 0 («لم يُلاحظ») لا تدخل في الحساب."""
    fw = fw or default_framework()
    keys, valid, top = fw_items(fw), {lv["v"] for lv in fw["levels"]}, fw_max(fw)
    vals = [int(v) for k, v in scores.items() if k in keys and str(v).isdigit() and int(v) in valid and int(v) > 0]
    return round(sum(vals) * 100 / (top * len(vals)), 1) if vals else 0


def domain_scores(scores, fw):
    top, out = fw_max(fw), []
    for d in fw["domains"]:
        vals = [int(scores[i["k"]]) for i in d["items"] if str(scores.get(i["k"], "")).isdigit() and int(scores[i["k"]]) > 0]
        out.append({"name": d["name"], "pct": round(sum(vals) * 100 / (top * len(vals)), 1) if vals else None})
    return out


def competency_level(pct, fw=None):
    fw = fw or default_framework()
    return ("متقن", "ok") if pct >= fw.get("high", 90) else (("كفء", "p") if pct >= fw.get("mid", 75) else ("يحتاج خطة تطوير", "bad"))


def parse_framework(post, old):
    """يبني البنود من النموذج: لكل مجال اسم وبنود (سطر لكل بند). يحافظ على مفاتيح البنود التي لم يتغير نصها
    حتى تبقى المقارنة مع التقييمات السابقة صحيحة."""
    old_keys = {t: k for k, t in fw_items(old).items()}
    used, n = set(old_keys.values()), 0
    domains = []
    for name, text in zip(post.getlist("dname"), post.getlist("ditems")):
        name = name.strip()[:120]
        lines = [x.strip()[:300] for x in text.splitlines() if x.strip()]
        if not name or not lines:
            continue
        items = []
        for t in lines:
            k = old_keys.get(t)
            if not k or any(i["k"] == k for d in domains for i in d["items"]) or any(i["k"] == k for i in items):
                while True:
                    n += 1
                    k = f"c{n}"
                    if k not in used:
                        break
                used.add(k)
            items.append({"k": k, "t": t})
        domains.append({"name": name, "items": items})
    levels = []
    for v, l in zip(post.getlist("lval"), post.getlist("llabel")):
        if str(v).strip().isdigit() and l.strip() and int(v) <= 10 and int(v) not in [x["v"] for x in levels]:
            levels.append({"v": int(v), "l": l.strip()[:60]})
    levels.sort(key=lambda x: -x["v"])

    def num(k, d):
        try:
            return min(100, max(0, int(post.get(k))))
        except (TypeError, ValueError):
            return d
    high, mid = num("high", 90), num("mid", 75)
    if not domains:
        raise ValueError("أضف مجالاً واحداً على الأقل فيه بند واحد")
    if not [x for x in levels if x["v"] > 0]:
        raise ValueError("أضف درجة واحدة على الأقل أكبر من صفر")
    if mid > high:
        raise ValueError("حد «كفء» يجب أن يكون أقل من حد «متقن»")
    return {"domains": domains, "levels": levels, "high": high, "mid": mid}


def notify(user, text, url=""):
    from .models import Notification
    if user and user.is_active:
        Notification.objects.create(user=user, text=text[:300], url=url[:300])


def family_explain(goal, st, chart, first_name="طفلك"):
    """شرح الرسم البياني لولي الأمر بلغة بسيطة، من الأرقام فقط (بدون ذكاء اصطناعي)."""
    vals = [v for v in chart.get("values", []) if v is not None]
    name = first_name or "طفلك"
    if goal.status == "mastered":
        return f"أتقن {name} هذه المهارة 🎉 ويستمر المركز في التأكد من احتفاظه بها واستخدامها في أماكن ومع أشخاص مختلفين."
    if not vals:
        return f"بدأ العمل على هذه المهارة مؤخراً، وستظهر هنا صورة تقدّم {name} بعد الجلسات الأولى."
    if goal.kind == "num":
        unit = chart.get("unit") or ""
        better = (vals[-1] < vals[0]) if goal.direction == "down" else (vals[-1] > vals[0])
        txt = f"في آخر جلسة كانت النتيجة {vals[-1]:g} {unit}" + (f"، والهدف {goal.target_value:g} {unit}." if goal.target_value is not None else ".")
        if len(vals) >= 2:
            txt += f" بدأت عند {vals[0]:g} {unit}، " + ("وهذا تحسّن واضح." if better else "ونحتاج مزيداً من التدريب.")
        return txt
    n, last, crit = len(vals), round(vals[-1]), goal.mastery_pct
    what = "من المحاولات بالمستوى المطلوب" if goal.kind == "assist" else "من المحاولات صحيحة بدون مساعدة"
    txt = f"في آخر جلسة نجح {name} في {last}% {what}. نعتبر المهارة متقنة عند {crit}% في {goal.mastery_sessions} جلسات متتالية."
    if n >= 2:
        start = round(vals[0])
        if last - start >= 10:
            txt += f" بدأ عند {start}% قبل {n} جلسات، وهذا تقدّم جيد 👏"
        elif start - last >= 10:
            txt += f" كان عند {start}% في البداية، والفريق يراجع طريقة التدريب لمساعدته."
        else:
            txt += " الأداء ثابت تقريباً حتى الآن، والتكرار في البيت يساعد كثيراً."
    if st.get("mastery"):
        txt += " وصل للمعيار، وسيقرر الأخصائي نقله لمرحلة المحافظة."
    elif n and last >= crit:
        txt += " وصل للمعيار في هذه الجلسة، ونحتاج أن يتكرر ذلك في الجلسات القادمة."
    return txt
