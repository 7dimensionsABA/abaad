"""تحضير الجلسة: ما يحتاجه الأخصائي قبل أن يبدأ، من بيانات الطفل نفسها.

أهداف اليوم مرتبة (ما يحتاج قراراً أولاً)، وما توقفت عنده الجلسة السابقة، وتذكير خطة السلوك،
والمعززات المفضلة، وممارسة الأسرة في البيت، وأدوات الجلسة.
"""
from datetime import timedelta

from django.utils import timezone

from . import scheduling as SC
from . import services as S

PRIORITY = {"mastery": 0, "stagnant": 1, "training": 2, "baseline": 3, "maintenance": 4}


def _first_line(text, n=160):
    t = (text or "").strip().split("\n")[0].strip().lstrip("-•*·– ").strip()
    return t[:n] + ("…" if len(t) > n else "")


def goals_today(child):
    out = []
    for g in child.goals.filter(status="active").prefetch_related("targets"):
        st = S.goal_status(g)
        if st.get("mastery"):
            flag, key = "حقق معيار الإتقان: قرّر نقله للمحافظة", "mastery"
        elif st.get("stagnant"):
            flag, key = "راكد: راجع طريقة التدريس أو مستوى التلقين", "stagnant"
        else:
            flag, key = "", g.phase
        out.append({"g": g, "last": st.get("last"), "trend": st.get("trend"), "n": st.get("n"), "flag": flag, "key": key,
                    "phase": g.get_phase_display(), "planned": g.trials_planned})
    out.sort(key=lambda x: (PRIORITY.get(x["key"], 5), x["g"].pk))
    return out


def last_session(child, before=None):
    qs = child.sessions.filter(trials__isnull=False).select_related("therapist").distinct()
    if before:
        qs = qs.filter(started_at__lt=before)
    sess = qs.first()
    if not sess:
        return None
    rows, seen = [], set()
    for r in sess.trials.select_related("goal", "target").order_by("recorded_at"):
        if r.goal_id in seen:
            continue
        seen.add(r.goal_id)
        rows.append({"goal": r.goal.title, "pct": round(r.pct), "target": r.target.title if r.target_id else "",
                     "phase": r.get_phase_display()})
    note = getattr(sess, "note_doc", None)
    note_text = note.text if note and note.status == "final" else sess.notes
    return {"s": sess, "rows": rows, "note": _first_line(note_text, 300), "days": (timezone.localdate() - timezone.localtime(sess.started_at).date()).days}


def behavior_reminders(child):
    out = []
    for p in child.behavior_plans.all():
        out.append({"behavior": p.behavior, "replacement": p.replacement_name,
                    "prevent": _first_line(p.antecedent_strategies), "respond": _first_line(p.consequence_strategies),
                    "reinforcers": _first_line(p.reinforcers), "crisis": bool((p.crisis_plan or "").strip())})
    return out[:4]


def top_preferences(child):
    from .initial_report import prefs_data
    try:
        d = prefs_data(child)
    except Exception:
        d = None
    return d


def family_week(child):
    since = timezone.localdate() - timedelta(days=7)
    out = []
    for fg in child.family_goals.filter(is_active=True):
        pr = list(fg.practices.filter(date__gte=since))
        out.append({"title": fg.title, "done": len(pr), "target": fg.target_per_week,
                    "ind": sum(1 for x in pr if x.result == "ind"), "note": next((x.notes for x in pr if x.notes), "")})
    from . import challenge as C
    ch = C.current(child)
    if ch:
        st = C.state(ch)
        out.insert(0, {"title": "تحدي الأسبوع: " + ch.title, "done": st["done"], "target": st["target"], "ind": st["ind"], "note": ""})
    return out


def build(child, appt=None):
    from . import permissions as P
    ctx = {"child": child, "appt": appt, "goals": goals_today(child), "last": last_session(child),
           "behaviors": behavior_reminders(child) if P.has_feature(child.center, "behavior") else [],
           "prefs": top_preferences(child), "family": family_week(child),
           "board": getattr(child, "comm_board", None)}
    if appt:
        ctx["service"] = SC.service_of(appt)
        ctx["end"] = SC.to_time(SC.mins(appt.time) + SC.duration(appt)) if appt.time else None
    ctx["decisions"] = sum(1 for g in ctx["goals"] if g["key"] in ("mastery", "stagnant"))
    return ctx
