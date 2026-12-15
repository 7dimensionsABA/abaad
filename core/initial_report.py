"""التقرير الأولي: يجمع بيانات الطفل في لقطة، ويصوغ مسودة فقرات بقوالب ثابتة يعدّلها الأخصائي.

لا تخرج أي بيانات من المنصة: الصياغة كلها هنا، بدون خدمات خارجية.
"""
from collections import OrderedDict
from datetime import date

from . import arabic as A
from .models import FUNCTIONS, MEASURES, Diagnosis, ServiceRecord

SECTIONS = [
    ("reason", "سبب الإحالة والهدف من التقرير"),
    ("services", "الخدمات التأهيلية السابقة والحالية"),
    ("assessment", "نتائج التقييم: نقاط القوة والاحتياج"),
    ("behavior", "السلوك والمعززات"),
    ("recommendations", "التوصيات والأهداف المقترحة"),
    ("family", "توصيات للأسرة"),
]
MEASURE_LABEL = dict(MEASURES)
FN_LABEL = dict(FUNCTIONS)


def _age_text(months):
    if months is None:
        return ""
    y, m = divmod(months, 12)
    if y == 0:
        return A.months(m)
    return A.years(y) + (f" و{A.months(m)}" if m else "")


def _weeks(start, end):
    return max(0, (end - start).days) / 7


# ---------------------------------------------------------------- الخدمات: خط زمني بالجرعة
def services_data(child, today=None):
    today = today or date.today()
    rows = []
    for s in ServiceRecord.objects.filter(child=child).order_by("start_date", "id"):
        wh = s.weekly_hours
        end = s.end_date if s.end_date and s.end_date < today else today
        weeks = _weeks(s.start_date, end) if s.start_date else None
        rows.append({
            "kind": s.get_kind_display(), "provider": s.provider, "setting": s.get_setting_display() if s.setting else "",
            "start": s.start_date.isoformat() if s.start_date else "", "end": s.end_date.isoformat() if s.end_date else "",
            "current": s.current, "sessions": s.sessions_per_week, "minutes": s.session_minutes, "weekly_hours": wh,
            "months": round(weeks / 4.345) if weeks is not None else None,
            "total_hours": round(wh * weeks) if (wh is not None and weeks is not None) else None,
            "end_reason": s.end_reason, "outcome": s.outcome,
        })
    dated = [r for r in rows if r["start"]]
    timeline = None
    if dated:
        t0 = date.fromisoformat(min(r["start"] for r in dated))
        span = max(1, (today - t0).days)
        max_wh = max([r["weekly_hours"] or 0 for r in rows] + [1])
        for r in dated:
            s0 = date.fromisoformat(r["start"])
            e0 = date.fromisoformat(r["end"]) if r["end"] and not r["current"] else today
            r["left"] = round((s0 - t0).days / span * 100, 1)
            r["width"] = max(2.0, round((e0 - s0).days / span * 100, 1))
            r["level"] = 0 if not r["weekly_hours"] else min(4, 1 + int(r["weekly_hours"] / max_wh * 3.999))
        years = list(range(t0.year, today.year + 1))
        ticks = [{"label": str(y), "pos": round((date(y, 1, 1) - t0).days / span * 100, 1)} for y in years if date(y, 1, 1) >= t0]
        timeline = {"start": t0.isoformat(), "end": today.isoformat(), "ticks": ticks}
    current = [r for r in rows if r["current"]]
    return {
        "rows": rows, "timeline": timeline,
        "current_weekly": round(sum(r["weekly_hours"] or 0 for r in current), 1),
        "total_hours": sum(r["total_hours"] or 0 for r in rows),
        "n_current": len(current), "n_past": len(rows) - len(current),
    }


# ---------------------------------------------------------------- التقييم
def assessment_data(child):
    a = child.assessments.order_by("-date", "-id").first()
    if not a:
        return None
    age = child.age_months
    doms = OrderedDict()
    for it in a.items.select_related("skill__domain").order_by("skill__domain__order", "skill__domain__name", "skill__order", "skill__id"):
        d = doms.setdefault(it.skill.domain.name, {"domain": it.skill.domain.name, "known": 0, "unknown": 0,
                                                   "below_age": [], "next": []})
        if it.status == "known":
            d["known"] += 1
        elif it.status == "unknown":
            d["unknown"] += 1
            sk = it.skill
            if age is not None and sk.age_max_months is not None and sk.age_max_months < age:
                d["below_age"].append(sk.name)
            else:
                d["next"].append(sk.name)
    rows = []
    for d in doms.values():
        tested = d["known"] + d["unknown"]
        if not tested:
            continue
        d["pct"] = round(d["known"] / tested * 100)
        rows.append(d)
    strengths = sorted([r for r in rows if r["pct"] >= 70], key=lambda r: -r["pct"])[:4]
    needs = sorted([r for r in rows if r["pct"] < 50], key=lambda r: r["pct"])[:5]
    suggested = []
    for r in sorted(rows, key=lambda r: r["pct"]):  # نبدأ بالمجالات الأضعف وبما هو أقل من العمر
        for name in r["below_age"] + r["next"]:
            if len(suggested) < 10:
                suggested.append({"domain": r["domain"], "skill": name, "below_age": name in r["below_age"]})
    return {"date": a.date.isoformat(), "assessor": a.assessor.name if a.assessor else "", "rows": rows,
            "strengths": strengths, "needs": needs, "suggested": suggested,
            "known": sum(r["known"] for r in rows), "unknown": sum(r["unknown"] for r in rows)}


# ---------------------------------------------------------------- السلوك والتفضيلات
def behavior_data(child):
    from . import services as S
    out = []
    for p in child.behavior_plans.all():
        fns = [FN_LABEL.get(f, f) for f in p.function_list] if hasattr(p, "function_list") else []
        out.append({"behavior": p.behavior, "definition": p.definition, "measure": MEASURE_LABEL.get(p.measure, ""),
                    "functions": fns, "baseline": p.baseline_summary or S.baseline_summary(child, p.behavior, p.measure) or ""})
    return out


def prefs_data(child):
    from .preferences import results
    a = child.preference_assessments.order_by("-date", "-id").first()
    if not a:
        return None
    r = results(a)
    top = [row.get("name", "") for row in r.get("rows", [])][:5]
    return {"date": a.date.isoformat(), "method": a.get_method_display(), "top": [t for t in top if t]}


def build_data(child):
    dx = [{"name": d.other_name if d.name == "other" and d.other_name else d.get_name_display(),
           "date": d.date.isoformat() if d.date else "", "level": d.level}
          for d in Diagnosis.objects.filter(child=child).order_by("date", "id")]
    return {
        "generated": date.today().isoformat(),
        "child": {"name": child.name, "age": _age_text(child.age_months), "birth": child.birth_date.isoformat() if child.birth_date else "",
                  "diagnosis": child.diagnosis, "gender": child.get_gender_display() if child.gender else "",
                  "school": child.school, "guardian": child.guardian_name},
        "diagnoses": dx, "services": services_data(child), "assessment": assessment_data(child),
        "behaviors": behavior_data(child), "prefs": prefs_data(child),
    }


# ---------------------------------------------------------------- الصياغة
def _join(items):
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return "، ".join(items[:-1]) + " و" + items[-1]


def draft_sections(d):
    c, sv, a = d["child"], d["services"], d["assessment"]
    first = c["name"].split()[0] if c["name"] else "الطفل"
    s = OrderedDict()

    dx = _join([x["name"] + (f" ({x['level']})" if x["level"] else "") + (f" بتاريخ {x['date']}" if x["date"] else "") for x in d["diagnoses"]]) or c["diagnosis"]
    s["reason"] = (f"{first}{' عمره ' + c['age'] if c['age'] else ''}"
                   + (f"، شُخّص بـ{dx}" if dx else "") + ". "
                   "يهدف هذا التقرير إلى وصف مستواه الحالي في المهارات والسلوك، وتحديد احتياجاته، "
                   "واقتراح أهداف وتوصيات تبنى عليها الخطة الفردية.")

    if sv["rows"]:
        cur = [r for r in sv["rows"] if r["current"]]
        past = [r for r in sv["rows"] if not r["current"]]
        parts = [f"تلقى {first} {A.count(len(sv['rows']), 'خدمة واحدة', 'خدمتين', 'خدمات', 'خدمة')} تأهيلية وتعليمية"
                 + (f"، بإجمالي تقديري يقارب {sv['total_hours']} ساعة" if sv["total_hours"] else "") + "."]
        if cur:
            parts.append("يتلقى حالياً: " + _join([r["kind"] + (f" ({r['weekly_hours']:g} ساعة أسبوعياً)" if r["weekly_hours"] else "") for r in cur])
                         + (f"، بجرعة أسبوعية إجمالية {sv['current_weekly']:g} ساعة." if sv["current_weekly"] else "."))
        if past:
            parts.append("ومن الخدمات السابقة: " + _join([r["kind"] + (f" لمدة {A.months(r['months'])}" if r["months"] else "")
                                                         + (f" (توقفت: {r['end_reason']})" if r["end_reason"] else "") for r in past]) + ".")
        s["services"] = " ".join(parts)
    else:
        s["services"] = "لم تُسجل خدمات تأهيلية أو تعليمية سابقة أو حالية."

    if a:
        txt = [f"قُيّم {first} بتاريخ {a['date']}{' بواسطة ' + a['assessor'] if a['assessor'] else ''} "
               f"على {a['known'] + a['unknown']} مهارة، أتقن منها {a['known']}."]
        if a["strengths"]:
            txt.append("تظهر نقاط قوته في: " + _join([f"{r['domain']} ({r['pct']}%)" for r in a["strengths"]]) + ".")
        if a["needs"]:
            txt.append("ويحتاج إلى دعم أكبر في: " + _join([f"{r['domain']} ({r['pct']}%)" for r in a["needs"]]) + ".")
        below = sum(len(r["below_age"]) for r in a["rows"])
        if below:
            txt.append(f"ومن المهارات غير المتقنة {below} مهارة أقل من عمره الزمني، وهي أولوية في الخطة.")
        s["assessment"] = " ".join(txt)
    else:
        s["assessment"] = "لم يُسجل تقييم مهارات بعد. يُنصح بإجراء التقييم قبل اعتماد التقرير."

    b, p = d["behaviors"], d["prefs"]
    bt = []
    for x in b:
        line = f"السلوك المستهدف «{x['behavior']}»"
        if x["functions"]:
            line += f"، ووظيفته المحتملة: {_join(x['functions'])}"
        if x["baseline"]:
            line += f". {x['baseline']}"
        bt.append(line.rstrip(".") + ".")
    if not bt:
        bt.append("لم تُسجل سلوكيات مستهدفة.")
    if p and p["top"]:
        bt.append(f"أظهر تقييم التفضيلات ({p['method']}، {p['date']}) أن أقوى المعززات: {_join(p['top'])}.")
    s["behavior"] = " ".join(bt)

    rec = []
    if a and a["suggested"]:
        rec.append("يُقترح أن تبدأ الخطة بالأهداف التالية:")
        rec += [f"- {g['skill']} ({g['domain']}){' — أقل من عمره' if g['below_age'] else ''}" for g in a["suggested"]]
    rec.append("الجرعة المقترحة: [يحددها الأخصائي: عدد الساعات أسبوعياً ومكان الخدمة].")
    s["recommendations"] = "\n".join(rec)

    fam = ["متابعة الأهداف المنزلية التي يسندها الأخصائي وتسجيلها من بوابة ولي الأمر."]
    if p and p["top"]:
        fam.append(f"استخدام المعززات المفضلة ({_join(p['top'][:3])}) بعد السلوك المرغوب مباشرة، وحجبها في غير ذلك.")
    if b:
        fam.append("تطبيق الاستراتيجيات الوقائية المتفق عليها في خطة السلوك بنفس الطريقة في المنزل.")
    s["family"] = "\n".join(f"- {x}" for x in fam)
    return dict(s)
