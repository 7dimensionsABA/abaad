"""ملاحظة الجلسة التلقائية: مسودة تُكتب من بيانات الجلسة، يراجعها الأخصائي ويعتمدها."""
from collections import Counter, OrderedDict
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import decisions as D
from .models import ASSIST_LEVELS, PHASES, BehaviorRecord
from .services import MEASURE_LABEL, UNIT, behavior_daily

PHASE_LABEL = dict(PHASES)


def _goal_blocks(sess):
    """تجميع سجلات الجلسة حسب الهدف."""
    blocks = OrderedDict()
    for r in sess.trials.select_related("goal", "target").order_by("recorded_at", "id"):
        b = blocks.setdefault(r.goal_id, {"goal": r.goal, "phase": r.phase, "c": 0, "i": 0, "pc": 0, "pi": 0, "targets": [],
                                          "values": [], "levels": [], "tstats": OrderedDict()})
        if r.value is not None:
            b["values"].append(r.value)
        b["levels"] += [int(x[1]) for x in r.sequence.split() if len(x) == 2 and x[0] == "A" and x[1].isdigit()]
        if r.target:
            ts = b["tstats"].setdefault(r.target.title, [0, 0])
            ts[0] += r.correct
            ts[1] += r.total
        b["c"] += r.correct
        b["i"] += r.incorrect
        b["pc"] += r.prompted_correct
        b["pi"] += r.prompted_incorrect
        if r.target and r.target.title not in b["targets"]:
            b["targets"].append(r.target.title)
    return blocks


def _compare(goal, sess, pct):
    """مقارنة أداء الهدف في هذه الجلسة بالجلسة السابقة له."""
    pts = D.session_points(goal)
    idx = next((i for i, p in enumerate(pts) if p["session"] == sess.pk), None)
    if not idx:
        return "", pts
    prev = pts[idx - 1]["pct"]
    diff = round(pct - prev)
    if diff >= 5:
        return f"تحسّن من {prev}% في الجلسة السابقة", pts
    if diff <= -5:
        return f"انخفض من {prev}% في الجلسة السابقة", pts
    return f"مستقر مقارنة بالجلسة السابقة ({prev}%)", pts


def _behavior_lines(sess):
    day = timezone.localtime(sess.started_at).date()
    recs = BehaviorRecord.objects.filter(Q(session=sess) | Q(session__isnull=True, child=sess.child, recorded_at__date=day,
                                                                recorded_by=sess.therapist_id)).distinct()
    lines = []
    for name in sorted(set(recs.values_list("behavior", flat=True))):
        rs = list(recs.filter(behavior=name))
        m = rs[0].measure
        if m == "abc":
            ants = Counter(r.antecedent for r in rs if r.antecedent).most_common(1)
            lines.append(f"- {name}: {len(rs)} حادثة مسجلة بطريقة ABC" + (f"، أكثر ما سبقها: {ants[0][0]}." if ants else "."))
            continue
        daily = behavior_daily(rs, m)
        v = daily[0][1] if daily else 0
        lines.append(f"- {name} ({MEASURE_LABEL[m]}): {v:g} {UNIT[m]}.")
    return lines


def _comm_lines(sess):
    evs = list(sess.comm_events.all())
    if not evs:
        return []
    ind = sum(1 for e in evs if e.independent)
    top = "، ".join(f"{w} ({n})" for w, n in Counter(e.label for e in evs).most_common(5))
    return [f"- {len(evs)} طلباً من لوحة التواصل، منها {ind} باستقلالية ({round(ind * 100 / len(evs))}%).",
            f"- أكثر الكلمات استخداماً: {top}."]


def _family_lines(sess):
    fe = getattr(sess, "family_engagement", None)
    if not fe:
        return []
    lines = [f"- حضور الأسرة: {'نعم' if fe.attended else 'لا'} · المشاركة {fe.participation}/5 · تطبيق الواجبات {fe.homework}/5."]
    if fe.notes:
        lines.append(f"- {fe.notes}")
    return lines


def draft_note(sess, with_decisions=True):
    """نص ملاحظة الجلسة من بياناتها."""
    child = sess.child
    start = timezone.localtime(sess.started_at)
    end = timezone.localtime(sess.ended_at) if sess.ended_at else None
    mins = int((end - start) / timedelta(minutes=1)) if end and end > start else None
    therapist = sess.therapist.name if sess.therapist else "—"
    when = start.strftime("%Y-%m-%d") + " · " + start.strftime("%H:%M") + (f" – {end.strftime('%H:%M')}" if end else "")
    lines = [f"ملاحظة جلسة — {child.name}",
             f"التاريخ والوقت: {when}" + (f" ({mins} دقيقة)" if mins and mins < 600 else ""),
             f"المكان: {sess.get_location_display()} · الأخصائي: {therapist}", ""]

    lines.append("أولاً: الأهداف المهارية")
    blocks = _goal_blocks(sess)
    recs = []
    for b in blocks.values():
        g, t = b["goal"], b["c"] + b["i"] + b["pc"] + b["pi"]
        if not t:
            continue
        pct = round(b["c"] * 100 / t, 1)
        unit = "خطوة" if g.kind == "ta" else "محاولة"
        parts = [f"{t} {unit}", f"صحيح مستقل {b['c']} ({pct:g}%)"]
        if g.kind == "num" and b["values"]:
            best = min(b["values"]) if g.direction == "down" else max(b["values"])
            u = g.get_unit_display() if g.unit else ""
            parts = [f"{t} قياس", f"أفضل قيمة {best:g} {u}".strip(), f"الهدف {g.target_value:g} {u}".strip() if g.target_value is not None else ""]
            parts = [x for x in parts if x]
            pct = (100.0 if (best <= g.target_value if g.direction == "down" else best >= g.target_value) else 0) if g.target_value else 0
        elif g.kind == "assist":
            names = dict(ASSIST_LEVELS)
            common = Counter(b["levels"]).most_common(1)
            parts = [f"{t} محاولة", f"بالمستوى المستهدف أو أعلى {b['c']} ({pct:g}%)"]
            if common:
                parts.append(f"المستوى الأكثر: {names.get(common[0][0], '')}")
        elif b["pc"] or b["pi"]:
            parts.append(f"صحيح بتلقين {b['pc']}")
            if b["pi"]:
                parts.append(f"خطأ رغم التلقين {b['pi']}")
        if b["i"]:
            parts.append(f"خطأ {b['i']}")
        title = g.title + (f" ({'، '.join(b['targets'][:4])})" if b["targets"] and g.kind != "ta" else "")
        cmp, pts = _compare(g, sess, pct)
        lvl = f" · المستوى: {g.get_speech_level_display()}" if g.speech_level else ""
        line = f"- {title} — {PHASE_LABEL.get(b['phase'], b['phase'])}{lvl}: " + "، ".join(parts) + "."
        if len(b["tstats"]) > 1:
            line += " الأهداف الفرعية: " + "، ".join(f"{k} {round(v[0] * 100 / v[1])}%" for k, v in b["tstats"].items() if v[1]) + "."
        if cmp:
            line += f" {cmp}."
        if g.kind != "num" and pct >= g.mastery_pct or g.kind == "num" and pct >= 100:
            line += f" وصل معيار الإتقان ({g.mastery_pct}%) في هذه الجلسة."
        lines.append(line)
        if with_decisions:
            for d in D.goal_decisions(g, points=pts):
                if d["level"] in ("bad", "warn") or d["action"]:
                    recs.append(f"- {g.title}: {d['title']}." + (f" المقترح: {d['steps'][0]}." if d["steps"] else ""))
                    break
    if len(lines) and lines[-1] == "أولاً: الأهداف المهارية":
        lines.append("- لم تُسجَّل محاولات على أهداف مهارية في هذه الجلسة.")

    beh = _behavior_lines(sess)
    if beh:
        lines += ["", "ثانياً: السلوك"] + beh
    comm = _comm_lines(sess)
    if comm:
        lines += ["", "التواصل"] + comm
    fam = _family_lines(sess)
    if fam:
        lines += ["", "مشاركة الأسرة"] + fam
    lines += ["", "ملاحظات الأخصائي", sess.notes.strip() or "- "]
    lines += ["", "توصيات للجلسة القادمة"] + (recs or ["- الاستمرار في الخطة الحالية."])
    lines += ["", "أُعدّت هذه الملاحظة آلياً من بيانات الجلسة، ويراجعها الأخصائي قبل اعتمادها."]
    return "\n".join(lines)
