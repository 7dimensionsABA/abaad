"""قواعد القرار المبنية على البيانات (Data-Based Decision Making).

تُقرأ بيانات كل هدف جلسةً بجلسة، وتُطبّق عليها قواعد ثابتة مأخوذة من ممارسات تحليل السلوك التطبيقي:
استقرار خط الأساس، الإتقان، الاعتماد على التلقين، عدم التقدم، التراجع، التذبذب، وقلة المحاولات.
النتيجة اقتراحات للأخصائي والمشرف، والقرار النهائي لهم دائماً.
"""
from collections import OrderedDict
from statistics import mean, pstdev

from django.utils import timezone

from .models import value_pct

# العتبات المستخدمة في القواعد
BASELINE_MIN = 3          # أقل عدد جلسات لخط الأساس
BASELINE_STABLE_RANGE = 20  # الفرق بين أعلى وأقل نقطة في خط أساس مستقر
NO_PROGRESS_SESSIONS = 5  # جلسات تدريب بلا تقدّم قبل اقتراح تغيير الإجراء
MIN_SLOPE = 2             # أقل ميل (نقطة مئوية لكل جلسة) يُعد تقدماً
DROP_POINTS = 15          # هبوط المتوسط بهذا القدر أو أكثر يُعد تراجعاً
VARIABILITY_SD = 20       # انحراف معياري يدل على تذبذب كبير
PROMPT_SHARE = 40         # نسبة المحاولات الملقّنة التي تدل على الاعتماد على التلقين
ASSISTED_OK = 80          # نسبة النجاح مع التلقين التي تعني أن الطفل يستطيع بالمساعدة
MIN_TRIALS = 5            # أقل متوسط محاولات في الجلسة لقرار موثوق
STALE_DAYS = 14           # أيام بلا تسجيل على هدف نشط

LEVELS = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
LEVEL_LABEL = {"bad": "يحتاج قراراً", "warn": "انتبه", "info": "معلومة", "ok": "جيد"}


def session_points(goal):
    """نقطة لكل جلسة: مجموع سجلات الهدف فيها (كل الأهداف الفرعية معاً)."""
    groups = OrderedDict()
    for r in goal.trials.order_by("recorded_at"):
        if not r.total:
            continue
        key = r.session_id or ("r", r.pk)
        p = groups.get(key)
        if p is None:
            p = groups[key] = {"date": timezone.localtime(r.recorded_at).date(), "phase": r.phase, "session": r.session_id,
                               "c": 0, "i": 0, "pc": 0, "pi": 0}
        if r.value is not None:
            better = (lambda a, b: a < b) if goal.direction == "down" else (lambda a, b: a > b)
            if p.get("value") is None or better(r.value, p["value"]):
                p["value"] = r.value
        p["c"] += r.correct
        p["i"] += r.incorrect
        p["pc"] += r.prompted_correct
        p["pi"] += r.prompted_incorrect
        p["phase"] = r.phase
    out = []
    for p in groups.values():
        t = p["c"] + p["i"] + p["pc"] + p["pi"]
        p["total"] = t
        p["pct"] = round(p["c"] * 100 / t, 1)
        p["assisted"] = round((p["c"] + p["pc"]) * 100 / t, 1)
        p["prompted"] = round((p["pc"] + p["pi"]) * 100 / t, 1)
        if goal.kind == "num":
            p["pct"] = p["assisted"] = value_pct(p.get("value"), goal.target_value, goal.direction)
            p["prompted"] = 0
        out.append(p)
    return out


def slope(values):
    """ميل خط الاتجاه (نقطة مئوية لكل جلسة) بطريقة المربعات الصغرى."""
    n = len(values)
    if n < 2:
        return 0.0
    mx, my = (n - 1) / 2, mean(values)
    den = sum((x - mx) ** 2 for x in range(n))
    return sum((x - mx) * (y - my) for x, y in enumerate(values)) / den if den else 0.0


def _tail_phase(points, phase):
    """آخر سلسلة متصلة من النقاط في المرحلة نفسها."""
    tail = []
    for p in reversed(points):
        if p["phase"] != phase:
            break
        tail.append(p)
    return list(reversed(tail))


def _s(code, level, title, why, steps=(), action=None, link=None):
    return {"code": code, "level": level, "level_label": LEVEL_LABEL[level], "title": title, "why": why,
            "steps": list(steps), "action": action, "link": link}


def goal_decisions(goal, today=None, points=None):
    """اقتراحات القرار لهدف واحد، مرتبة من الأهم. الأهداف المتقنة والمتوقفة بلا اقتراحات."""
    if goal.status != "active":
        return []
    out = _goal_decisions(goal, today, points)
    if goal.phase != "baseline" and goal.kind != "ta":
        out = _sort(out + target_decisions(goal))
    return out


def target_decisions(goal):
    """الأهداف الفرعية تُتقن مستقلة: اقتراح تعليم كل هدف فرعي وصل المعيار، ثم الهدف كله عند إتقان كل فروعه."""
    from .services import target_rows
    rows = target_rows(goal)
    out = []
    for x in rows:
        if x["met"]:
            out.append(_s("target_mastered", "ok", f"الهدف الفرعي «{x['t'].title}» حقق معيار الإتقان",
                          f"آخر {goal.mastery_sessions} جلسات عليه {goal.mastery_pct}% فأكثر.",
                          ["علّمه متقناً ليختفي من الجلسة الحية وتركّز على الباقي", "أدرجه في اختبارات الاحتفاظ لاحقاً"],
                          action={"action": "target_master", "target": x["t"].pk, "label": f"تعليم «{x['t'].title}» كمتقن"}))
    if rows and all(x["t"].status == "mastered" for x in rows):
        out.append(_s("all_targets", "ok", "كل الأهداف الفرعية متقنة",
                      "أُتقنت جميع الأهداف الفرعية لهذا الهدف.", ["علّم الهدف كمتقن", "أضف أهدافاً فرعية جديدة إن لزم"],
                      action={"action": "master", "label": "تعليم الهدف كمتقن"}))
    return out


def _goal_decisions(goal, today=None, points=None):
    today = today or timezone.localdate()
    pts = session_points(goal) if points is None else points
    out = []
    crit = goal.mastery_pct
    if pts:
        idle = (today - pts[-1]["date"]).days
        if idle >= STALE_DAYS:
            out.append(_s("stale", "warn", f"لم يُدرَّب منذ {idle} يوماً",
                          "الانقطاع الطويل يضعف الاحتفاظ ويجعل البيانات القديمة غير ممثلة للمستوى الحالي.",
                          ["أعد الهدف لجدول الجلسات القادمة", "ابدأ بجلسة قصيرة لقياس المستوى الحالي قبل متابعة التدريب",
                           "إذا لم يعد الهدف أولوية فأوقفه مؤقتاً"]))
    phase_pts = _tail_phase(pts, goal.phase)

    # ---------------------------------------------------------- خط الأساس
    if goal.phase == "baseline":
        n = len(phase_pts)
        if n < BASELINE_MIN:
            out.append(_s("baseline_more", "info", f"أكمل خط الأساس ({n} من {BASELINE_MIN} جلسات)",
                          "ثلاث نقاط على الأقل تكفي لمعرفة مستوى الطفل واتجاهه قبل التدخل."))
        else:
            vals = [p["pct"] for p in phase_pts[-5:]]
            avg = round(mean(vals))
            if avg >= crit:
                out.append(_s("baseline_known", "warn", f"يؤدي المهارة قبل التدريب (متوسط خط الأساس {avg}%)",
                              f"الأداء في خط الأساس وصل معيار الإتقان {crit}%، فلا حاجة لتدريبه عليها.",
                              ["اختبر التعميم مع شخص أو مكان مختلف", "اختر هدفاً أصعب من نفس المجال"],
                              action={"action": "master", "label": "تعليم كمتقن"}))
            elif max(vals) - min(vals) <= BASELINE_STABLE_RANGE and slope(vals) < 5:
                out.append(_s("start_training", "ok", f"خط الأساس مستقر عند {avg}% — ابدأ التدريب",
                              f"{n} جلسات بتذبذب لا يتجاوز {BASELINE_STABLE_RANGE} نقطة وبدون اتجاه صاعد.",
                              action={"action": "phase", "phase": "training", "label": "نقل لمرحلة التدريب"}))
            elif slope(vals) >= 5:
                out.append(_s("baseline_rising", "info", "خط الأساس يتصاعد وحده",
                              "التحسن قبل التدخل يعني أن الطفل يتعلم من مصدر آخر، وبدء التدريب الآن قد ينسب التحسن له خطأً.",
                              ["سجّل جلسة أو جلستين إضافيتين", "إذا استمر الصعود ووصل المعيار فاعتبره متقناً"]))
            else:
                out.append(_s("baseline_variable", "info", "خط الأساس متذبذب",
                              f"الفرق بين أعلى وأقل جلسة {round(max(vals) - min(vals))} نقطة.",
                              ["وحّد ظروف القياس (الوقت، المكان، المثيرات)", "سجّل جلسة إضافية قبل بدء التدريب"],
                              action={"action": "phase", "phase": "training", "label": "بدء التدريب رغم التذبذب"}))
        return _sort(out)

    # ---------------------------------------------------------- المحافظة
    if goal.phase == "maintenance":
        if phase_pts and phase_pts[-1]["pct"] < crit:
            out.append(_s("maintenance_drop", "bad", f"تراجع في المحافظة ({phase_pts[-1]['pct']}%)",
                          f"آخر قياس في مرحلة المحافظة أقل من معيار الإتقان {crit}%.",
                          ["أعد الهدف للتدريب لعدد قليل من الجلسات", "زد فرص الممارسة في البيت والبيئة الطبيعية"],
                          action={"action": "phase", "phase": "training", "label": "إعادة للتدريب"}))
        elif phase_pts:
            out.append(_s("maintenance_ok", "ok", "محافظ على المهارة", f"آخر قياس {phase_pts[-1]['pct']}%."))
        return _sort(out)

    # ---------------------------------------------------------- التدريب
    tr = phase_pts
    k = goal.mastery_sessions
    if len(tr) >= k and all(p["pct"] >= crit for p in tr[-k:]):
        out.append(_s("mastered", "ok", "حقق معيار الإتقان — انقله للمحافظة",
                      f"آخر {k} جلسات تدريب كلها {crit}% فأكثر.",
                      ["سجّل الهدف كمتقن", "اختبارات الاحتفاظ تُجدول تلقائياً بعد أسبوعين وشهر", "اختبر التعميم"],
                      action={"action": "master", "label": "تعليم كمتقن ونقله للمحافظة"}))
        return _sort(out)
    if not tr:
        out.append(_s("training_start", "info", "لا توجد جلسات تدريب بعد", "ابدأ تسجيل جلسات التدريب لتظهر الاقتراحات."))
        return _sort(out)

    last3 = tr[-3:]
    flagged = False
    if len(last3) >= 3:
        ind = mean(p["pct"] for p in last3)
        assisted = mean(p["assisted"] for p in last3)
        prompted = mean(p["prompted"] for p in last3)
        pc, pi = sum(p["pc"] for p in last3), sum(p["pi"] for p in last3)
        if ind < crit and assisted >= ASSISTED_OK and prompted >= PROMPT_SHARE:
            flagged = True
            out.append(_s("prompt_dependence", "warn", "يعتمد على التلقين",
                          f"ينجح مع التلقين بنسبة {round(assisted)}% لكن الاستقلالية {round(ind)}%، و{round(prompted)}% من المحاولات ملقّنة.",
                          ["انتقل لمستوى تلقين أقل (الجسدي ← الإيماءة ← الإشارة)", "استخدم تأخير الوقت: 0 ثم 2 ثم 4 ثوانٍ قبل التلقين",
                           "عزّز الاستجابة المستقلة أكثر من الملقّنة (تعزيز تفاضلي)"]))
        if pc + pi >= 3 and pi * 100 / (pc + pi) >= 40:
            flagged = True
            out.append(_s("prompt_weak", "warn", "التلقين الحالي غير كافٍ",
                          f"{round(pi * 100 / (pc + pi))}% من المحاولات الملقّنة كانت خاطئة رغم التلقين.",
                          ["استخدم تلقيناً أقوى مؤقتاً ثم خفّفه تدريجياً", "تأكد من انتباه الطفل قبل التعليمة",
                           "راجع وضوح التعليمة والمثير"]))
        avg_trials = mean(p["total"] for p in last3)
        if avg_trials < MIN_TRIALS and goal.kind not in ("num", "ta"):
            out.append(_s("few_trials", "info", f"عدد المحاولات قليل (متوسط {round(avg_trials, 1)} في الجلسة)",
                          "المحاولات القليلة تجعل النسبة تقفز كثيراً بين الجلسات.",
                          ["زد المحاولات إلى 10 في الجلسة على الأقل إن أمكن"]))

    vals = [p["pct"] for p in tr]
    if len(tr) >= 6 and mean(vals[-3:]) <= mean(vals[-6:-3]) - DROP_POINTS:
        flagged = True
        out.append(_s("declining", "bad", "تراجع في الأداء",
                      f"متوسط آخر 3 جلسات {round(mean(vals[-3:]))}% مقابل {round(mean(vals[-6:-3]))}% قبلها.",
                      ["راجع ما تغيّر مؤخراً: الأخصائي، المكان، المعزز، صحة الطفل ونومه",
                       "ارجع لمستوى تلقين أعلى مؤقتاً", "سجّل ABC إذا ظهر سلوك أثناء التدريب"]))
    elif len(tr) >= NO_PROGRESS_SESSIONS:
        last = vals[-NO_PROGRESS_SESSIONS:]
        if slope(last) < MIN_SLOPE and mean(last) < crit:
            flagged = True
            out.append(_s("no_progress", "bad", f"لا تقدّم منذ {NO_PROGRESS_SESSIONS} جلسات — غيّر الإجراء",
                          f"المتوسط {round(mean(last))}% والاتجاه {slope(last):+.1f} نقطة لكل جلسة، أقل من معيار {crit}%.",
                          ["أجرِ تقييم تفضيلات جديداً وتأكد من قوة المعزز", "قسّم الهدف لخطوات أصغر أو قلّل عدد المثيرات",
                           "غيّر نوع التلقين أو طريقة التدريس", "تحقق من ثبات التطبيق باتفاق الملاحظين"],
                          link={"tab": "prefs", "label": "تقييم التفضيلات"}))
    if len(tr) >= 5 and pstdev(vals[-5:]) >= VARIABILITY_SD:
        flagged = True
        out.append(_s("variable", "warn", "تذبذب كبير بين الجلسات",
                      f"الانحراف المعياري لآخر 5 جلسات {round(pstdev(vals[-5:]))} نقطة.",
                      ["وحّد ظروف التدريس (الوقت، المكان، المعزز)", "تأكد أن كل الفريق يعرّف الاستجابة الصحيحة بنفس الطريقة",
                       "اقِس اتفاق الملاحظين (IOA)"]))
    if not flagged and len(tr) >= 3:
        s = slope(vals[-5:])
        if s >= MIN_SLOPE:
            out.append(_s("improving", "ok", "يتحسن — استمر بنفس الإجراء", f"الاتجاه {s:+.1f} نقطة لكل جلسة."))
    return _sort(out)


def _sort(items):
    return sorted(items, key=lambda x: LEVELS[x["level"]])


def needs_attention(decisions):
    """هل بين الاقتراحات ما يحتاج تصرفاً (قرار أو تحذير أو إجراء جاهز)؟"""
    return any(d["level"] in ("bad", "warn") or d["action"] for d in decisions)


def overview(children, today=None):
    """كل الأهداف النشطة التي لها اقتراح يحتاج تصرفاً، مجمّعة حسب الأهمية."""
    groups = OrderedDict((k, []) for k in ("bad", "warn", "ok"))
    for c in children.prefetch_related("goals"):
        for g in c.goals.all():
            ds = [d for d in goal_decisions(g, today) if d["level"] != "info" or d["action"]]
            if not needs_attention(ds):
                continue
            top = ds[0]
            groups["ok" if top["level"] in ("ok", "info") else top["level"]].append({"child": c, "goal": g, "top": top, "all": ds})
    return groups
