"""أدوات التقييم الوظيفي ومتابعة الخطة: الاستبيان الوظيفي، فرضية الوظيفة بدرجة ثقة، الخريطة الزمنية،
التحقق من تطبيق الخطة، والشدة.
"""
from collections import Counter

from django.utils import timezone

from .services import FN, function_scores, mean

# ---------------------------------------------------------------- الاستبيان الوظيفي
# أسئلة كتبها فريق أبعاد، 4 لكل وظيفة. الإجابة: 0 أبداً، 1 أحياناً، 2 غالباً، 3 دائماً.
QUESTIONS = [
    ("q1", "att", "يحدث السلوك عندما لا يكون أحد منتبهاً له أو مشغولاً عنه."),
    ("q2", "att", "يتوقف السلوك أو يقل عندما يقترب منه أحد ويتحدث معه."),
    ("q3", "att", "يحدث السلوك عندما ينتبه الكبار لطفل آخر أو لشخص آخر."),
    ("q4", "att", "ينظر إلى الكبار أو يراقب ردة فعلهم أثناء السلوك."),
    ("q5", "esc", "يحدث السلوك عندما يُطلب منه عمل شيء أو مهمة صعبة."),
    ("q6", "esc", "يتوقف السلوك عندما تُلغى المهمة أو يُعفى منها."),
    ("q7", "esc", "يحدث السلوك عند الانتقال من نشاط يحبه إلى نشاط مطلوب منه."),
    ("q8", "esc", "يقل السلوك عندما يكون النشاط سهلاً أو من اختياره."),
    ("q9", "tan", "يحدث السلوك عندما يُمنع من شيء يريده (لعبة، طعام، جهاز)."),
    ("q10", "tan", "يتوقف السلوك عندما يحصل على الشيء الذي يريده."),
    ("q11", "tan", "يحدث السلوك عندما يُؤخذ منه شيء مفضل أو ينتهي وقته."),
    ("q12", "tan", "يحدث السلوك عندما يرى شيئاً يريده ولا يستطيع الوصول إليه."),
    ("q13", "sen", "يحدث السلوك حتى عندما يكون وحده دون أحد حوله."),
    ("q14", "sen", "يكرر السلوك بنفس الطريقة كأنه يستمتع بالإحساس الناتج عنه."),
    ("q15", "sen", "يحدث السلوك أكثر عندما لا يكون لديه ما يفعله."),
    ("q16", "sen", "لا يبدو أن السلوك مرتبط بما يفعله الآخرون أو يقولونه."),
]
ANSWERS = [(0, "أبداً"), (1, "أحياناً"), (2, "غالباً"), (3, "دائماً")]


def score_questionnaire(answers):
    sc = {f: 0 for f in ("att", "esc", "tan", "sen")}
    for qid, fn, _ in QUESTIONS:
        try:
            v = int(answers.get(qid, 0))
        except (TypeError, ValueError):
            v = 0
        sc[fn] += max(0, min(3, v))
    return sc


def function_hypothesis(plan):
    """فرضية الوظيفة من مصدرين: سجلات ABC قبل التدخل، وآخر استبيان وظيفي. يعيد الوظيفة الأرجح ودرجة الثقة والنص."""
    recs = plan.child.behavior_records.filter(behavior=plan.behavior, phase="baseline")
    abc, _, _ = function_scores(recs)
    n_abc = recs.filter(measure="abc").count()
    q = plan.questionnaires.first()
    qs = q.scores if q else {}
    abc_top = [f for f, _ in Counter(abc).most_common(2) if abc[f] > 0]
    q_top = sorted([f for f in qs if qs[f] > 0], key=lambda f: -qs[f])[:2]
    if not abc_top and not q_top:
        return None
    total = Counter()
    if abc:
        s = sum(abc.values())
        for f, v in abc.items():
            total[f] += v / s
    if qs and sum(qs.values()):
        s = sum(qs.values())
        for f, v in qs.items():
            total[f] += v / s
    top = [f for f, _ in total.most_common(2) if total[f] > 0]
    main = top[0]
    agree = bool(abc_top and q_top and abc_top[0] == q_top[0])
    if agree and n_abc >= 5:
        conf, why = "high", f"سجلات ABC ({n_abc}) والاستبيان متفقان"
    elif agree or (abc_top and n_abc >= 10 and abc_top[0] == main):
        conf, why = "medium", ("المصدران متفقان لكن سجلات ABC قليلة" if agree else f"من {n_abc} سجل ABC دون استبيان مؤكد")
    else:
        conf = "low"
        if abc_top and q_top:
            why = f"المصدران مختلفان: ABC يرجّح «{FN[abc_top[0]]}» والاستبيان «{FN[q_top[0]]}»"
        elif abc_top:
            why = f"من {n_abc} سجل ABC فقط" + ("؛ أضف استبياناً وظيفياً" if not q else "")
        else:
            why = "من الاستبيان فقط؛ سجّل ABC قبل التدخل لتأكيدها"
    label = {"high": "ثقة عالية", "medium": "ثقة متوسطة", "low": "ثقة منخفضة"}[conf]
    text = (f"الوظيفة المرجّحة: {' ثم '.join(FN[f] for f in top)} ({label}: {why}). "
            "فرضية تُراجع بالملاحظة، وتتأكد بنجاح التدخل المبني عليها.")
    return {"top": top, "conf": conf, "label": label, "why": why, "text": text,
            "abc": dict(abc), "q": qs, "n_abc": n_abc, "has_q": bool(q)}


# ---------------------------------------------------------------- الخريطة الزمنية
DAYS = [(6, "الأحد"), (0, "الاثنين"), (1, "الثلاثاء"), (2, "الأربعاء"), (3, "الخميس"), (4, "الجمعة"), (5, "السبت")]
BANDS = [(0, 8, "قبل 8"), (8, 10, "8–10"), (10, 12, "10–12"), (12, 14, "12–2"), (14, 16, "2–4"), (16, 18, "4–6"), (18, 24, "بعد 6")]


def scatterplot(plan):
    """متى يحدث السلوك: أيام الأسبوع × فترات اليوم، بعدد مرات السلوك (التكرار) أو عدد التسجيلات."""
    grid = Counter()
    for r in plan.child.behavior_records.filter(behavior=plan.behavior):
        t = timezone.localtime(r.recorded_at)
        band = next(i for i, (a, b, _) in enumerate(BANDS) if a <= t.hour < b)
        grid[(t.weekday(), band)] += r.value if r.measure == "freq" else 1
    if not grid:
        return None
    hi = max(grid.values()) or 1
    rows = []
    for wd, name in DAYS:
        cells = []
        for bi in range(len(BANDS)):
            v = grid.get((wd, bi), 0)
            cells.append({"v": (int(v) if v == int(v) else round(v, 1)) if v else "", "lvl": 0 if not v else min(4, 1 + int(v * 4 / hi - 1e-9))})
        if any(c["v"] != "" for c in cells):
            rows.append({"day": name, "cells": cells})
    peak = max(grid, key=grid.get)
    return {"bands": [b[2] for b in BANDS], "rows": rows,
            "peak": f"{dict(DAYS)[peak[0]]}، {BANDS[peak[1]][2]}"}


# ---------------------------------------------------------------- التحقق من تطبيق الخطة
FIDELITY_MIN = 80


def fidelity_items(plan):
    """بنود التحقق من إجراءات الخطة: كل سطر في الاستراتيجيات والسلوك البديل والتعزيز، باسمه المختصر."""
    out, seen = [], set()
    for field in ("antecedent_strategies", "replacement_behavior", "consequence_strategies", "reinforcers"):
        for line in (getattr(plan, field) or "").splitlines():
            t = line.strip().lstrip("-•*–").strip()
            if not t:
                continue
            t = t.split(":")[0].strip()[:90]
            if t and t not in seen:
                seen.add(t)
                out.append(t)
    return out[:20]


def fidelity_pct(items):
    done = [i for i in items if i.get("v") in (0, 1)]
    return round(sum(i["v"] for i in done) * 100 / len(done)) if done else None


def fidelity_summary(plan):
    checks = list(plan.fidelity_checks.select_related("observed")[:30])
    for c in checks:
        c.missed = [i.get("label") for i in c.items if i.get("v") == 0]
    vals = [c.pct for c in checks if c.pct is not None]
    recent = mean(vals[:5])
    return {"checks": checks, "recent": recent, "n": len(checks),
            "low": recent is not None and recent < FIDELITY_MIN,
            "series": {"labels": [str(c.date) for c in reversed(checks) if c.pct is not None],
                       "values": [c.pct for c in reversed(checks) if c.pct is not None]}}


# ---------------------------------------------------------------- الشدة
def severity_summary(plan):
    recs = plan.child.behavior_records.filter(behavior=plan.behavior)
    b = [r.severity for r in recs.filter(phase="baseline") if r.severity]
    i = [r.severity for r in recs.filter(phase="intervention") if r.severity]
    inj_b = recs.filter(phase="baseline", injury=True).count()
    inj_i = recs.filter(phase="intervention", injury=True).count()
    if not b and not i and not inj_b and not inj_i:
        return None
    return {"before": mean(b), "after": mean(i), "inj_before": inj_b, "inj_after": inj_i}
