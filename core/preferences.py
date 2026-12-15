"""تقييمات التفضيل: التحقق من البيانات وحساب النتائج لكل طريقة.

الطرق ومراجعها:
- العرض الزوجي (Fisher et al., 1992)
- العرض المتعدد بدون إرجاع MSWO (DeLeon & Iwata, 1996) والمختصر (Carr, Nicolson & Higbee, 2000)
- العمل الحر (Roane, Vollmer, Ringdahl & Marcus, 1998)
- العرض المفرد (Pace, Ivancic, Edwards, Iwata & Page, 1985)
- تقييم المعزز بالنسبة المتصاعدة (Progressive Ratio)
- مقابلة ولي الأمر RAISD (Fisher, Piazza, Bowman & Amari, 1996)
"""
from . import services as S

METHOD_INFO = {
    "raisd": ("غير مباشر — أول خطوة", "مقابلة قصيرة مع ولي الأمر عن الأطعمة والألعاب والأنشطة والأصوات التي يحبها الطفل، لاختيار العناصر التي تُعرض في التقييمات المباشرة. يمكن أن يعبئها ولي الأمر من بوابته."),
    "mswo": ("الأكثر استخداماً", "تُعرض كل العناصر معاً (5–8)، يختار الطفل واحداً فيُسحب، ثم يختار من الباقي حتى تنتهي. يُكرر 3–5 جولات. يعطي ترتيباً كاملاً في وقت أقل من العرض الزوجي."),
    "brief": ("يومي — بداية الجلسة", "نفس MSWO بثلاث جولات سريعة لمعرفة المعزز الأقوى اليوم، لأن التفضيلات تتغير يومياً. يمكن إرسال الأعلى مباشرة للوحة التعزيز."),
    "paired": ("دقيق — عدد محاولات أكبر", "يُعرض عنصران في كل محاولة حتى يُعرض كل عنصر مع كل العناصر الأخرى. مناسب لمن يجد صعوبة في الاختيار من عدة عناصر."),
    "free": ("بدون سحب — مع مشاكل السلوك", "تُترك العناصر متاحة (عادة 5 دقائق) ويُقاس وقت تفاعل الطفل مع كل عنصر. لا يُسحب أي شيء من الطفل، فهو الأنسب عند ظهور مشاكل سلوكية عند السحب."),
    "single": ("لمن لا يستطيع الاختيار بعد", "يُعرض عنصر واحد في كل مرة (عادة 5 مرات لكل عنصر) ويُسجَّل هل اقترب منه الطفل أو تفاعل معه. للأطفال في مستوى نمائي مبكر أو مع صعوبات المسح البصري."),
    "pr": ("تحقق من قوة المعزز", "يتحقق هل العنصر يزيد السلوك فعلاً: يزيد المطلوب قبل الحصول على العنصر تدريجياً (1، 2، 4، 8…) حتى يتوقف الطفل. نقطة التوقف تقيس قوة المعزز."),
}
METHOD_ORDER = ["raisd", "mswo", "brief", "paired", "free", "single", "pr"]

RAISD_QUESTIONS = [
    ("edible", "الأطعمة والمشروبات", "ما الأطعمة أو الحلويات أو المشروبات التي يحبها كثيراً؟"),
    ("toys", "الألعاب والأشياء", "ما الألعاب أو الأشياء التي يلعب بها أو يحملها كثيراً؟"),
    ("visual", "أشياء يحب النظر إليها", "مثل الأضواء، الأشياء التي تدور، الفيديوهات، الكتب المصورة."),
    ("auditory", "أصوات يحب سماعها", "مثل الأغاني، الأناشيد، أصوات الألعاب، صوت شخص معين."),
    ("physical", "حركة ولمس", "مثل الأرجحة، القفز، الدغدغة، الحضن، الماء، الرمل، العجين."),
    ("social", "تفاعل اجتماعي", "مثل المدح، التصفيق، اللعب مع أخ أو قريب، الانتباه من شخص معين."),
    ("activities", "أنشطة وأماكن", "مثل الحديقة، السيارة، السوق، السباحة، الأجهزة اللوحية."),
    ("free_choice", "لو أُعطي حرية الاختيار", "ماذا يختار أن يفعل عادة إذا تُرك بدون توجيه؟"),
]


def level(pct):
    return "عالٍ" if pct >= 80 else ("متوسط" if pct >= 50 else "منخفض")


def _rows(items, scores, label_fn, pct_fn):
    out = []
    for i, it in enumerate(items):
        pct = pct_fn(i)
        out.append({"name": it.get("name", ""), "img": it.get("img", ""), "icon": it.get("icon", ""), "pct": pct,
                    "score": label_fn(i), "level": level(pct)})
    out.sort(key=lambda x: (-x["pct"], x["name"]))
    return out


def mswo_results(items, rounds):
    """نسبة الاختيار = مرات الاختيار ÷ مرات الإتاحة (DeLeon & Iwata, 1996). توقف الجولة = إتاحة واحدة للعناصر الباقية."""
    n = len(items)
    avail, chosen = [0] * n, [0] * n
    for r in rounds:
        left = list(range(n))
        for c in r.get("order", []):
            for j in left:
                avail[j] += 1
            if c in left:
                chosen[c] += 1
                left.remove(c)
        if left and r.get("stopped"):
            for j in left:
                avail[j] += 1
    pct = [round(chosen[i] * 100 / avail[i]) if avail[i] else 0 for i in range(n)]
    return _rows(items, None, lambda i: f"{chosen[i]} / {avail[i]}", lambda i: pct[i])


def free_results(items, secs, total):
    total = max(1, total or sum(secs))
    return _rows(items, None, lambda i: f"{secs[i] // 60}:{secs[i] % 60:02d} د", lambda i: min(100, round(secs[i] * 100 / total)))


def single_results(items, trials):
    n = len(items)
    shown, yes = [0] * n, [0] * n
    for i, ok in trials:
        shown[i] += 1
        yes[i] += 1 if ok else 0
    return _rows(items, None, lambda i: f"{yes[i]} / {shown[i]}", lambda i: round(yes[i] * 100 / shown[i]) if shown[i] else 0)


def pr_results(items, runs):
    bp = [0] * len(items)
    for r in runs:
        bp[r["item"]] = max(bp[r["item"]], r["breakpoint"])
    top = max(bp) or 1
    rows = _rows(items, None, lambda i: f"نقطة التوقف {bp[i]}", lambda i: round(bp[i] * 100 / top))
    for r in rows:
        r["level"] = "أقوى معزز" if r["pct"] == 100 and top > 0 else ("قوي" if r["pct"] >= 50 else "ضعيف")
    return rows


def results(a):
    """نتيجة موحدة لأي طريقة: صفوف مرتبة + بيانات الرسم + وصف المقياس."""
    m, d, items = a.method, a.data or {}, a.items or []
    if m == "paired":
        r = S.preference_results(items, a.trials)
        for row in r["rows"]:
            row["score"] = f"{row['chosen']} / {row['shown']}"
        return {"rows": r["rows"], "chart": r["chart"], "measure": "% مرات الاختيار من مرات العرض",
                "summary": f"{r['trials']} محاولة" + (f" · {r['no_choice']} بدون اختيار" if r["no_choice"] else "")}
    if m == "raisd":
        top = [{"name": x, "img": "", "icon": "", "pct": 0, "score": "", "level": ""} for x in d.get("top", [])]
        return {"rows": top, "chart": None, "answers": [(lbl, d.get("answers", {}).get(k, "")) for k, lbl, _ in RAISD_QUESTIONS],
                "measure": "", "summary": "بواسطة ولي الأمر" if d.get("by_parent") else "مقابلة مع ولي الأمر"}
    if m in ("mswo", "brief"):
        rows = mswo_results(items, d.get("rounds", []))
        measure, summary = "% مرات الاختيار من مرات الإتاحة", f"{len(d.get('rounds', []))} جولات"
    elif m == "free":
        rows = free_results(items, d.get("secs", []), d.get("duration", 0))
        measure, summary = "% من وقت الملاحظة", f"مدة الملاحظة {round((d.get('duration') or 0) / 60, 1)} دقيقة"
    elif m == "single":
        rows = single_results(items, d.get("trials", []))
        measure, summary = "% مرات الاقتراب من مرات العرض", f"{len(d.get('trials', []))} عرضاً"
    else:
        rows = pr_results(items, d.get("runs", []))
        measure, summary = "نقطة التوقف (% من الأعلى)", (f"المهمة: {d.get('task')}" if d.get("task") else "")
    return {"rows": rows, "chart": {"labels": [r["name"] for r in rows], "values": [r["pct"] for r in rows], "measure": measure},
            "measure": measure, "summary": summary}


def clean_items(raw):
    items = []
    for i in raw or []:
        if not (isinstance(i, dict) and str(i.get("name", "")).strip()):
            continue
        img = str(i.get("img") or "")
        if not (img.startswith("data:image/jpeg;base64,") or img.startswith("data:image/png;base64,")) or len(img) > 200_000:
            img = ""
        if i.get("type") == "img" and not img:
            continue
        items.append({"type": "img" if img else "name", "name": str(i["name"]).strip()[:60], "img": img})
    return items


def _int(x, lo=0, hi=10**6):
    try:
        v = int(x)
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None


def clean_data(method, d, n):
    """يتحقق من بيانات الطريقة ويعيد (data, خطأ)."""
    if method in ("mswo", "brief"):
        rounds = []
        for r in (d.get("rounds") or [])[:10]:
            if not isinstance(r, dict):
                continue
            order, seen = [], set()
            for c in r.get("order") or []:
                c = _int(c, 0, n - 1)
                if c is not None and c not in seen:
                    order.append(c)
                    seen.add(c)
            if order or r.get("stopped"):
                rounds.append({"order": order, "stopped": bool(r.get("stopped")) and len(order) < n})
        return ({"rounds": rounds}, None) if rounds else (None, "لا توجد جولات مسجلة")
    if method == "free":
        secs = [(_int(x, 0, 7200) or 0) for x in (d.get("secs") or [])][:n]
        secs += [0] * (n - len(secs))
        dur = _int(d.get("duration"), 1, 7200)
        if not dur:
            return None, "مدة الملاحظة غير صحيحة"
        return {"secs": secs, "duration": dur}, None
    if method == "single":
        trials = []
        for t in (d.get("trials") or [])[:500]:
            if isinstance(t, list) and len(t) == 2 and _int(t[0], 0, n - 1) is not None:
                trials.append([int(t[0]), bool(t[1])])
        return ({"trials": trials}, None) if trials else (None, "لا توجد محاولات")
    if method == "pr":
        runs = []
        for r in (d.get("runs") or [])[:20]:
            if isinstance(r, dict) and _int(r.get("item"), 0, n - 1) is not None:
                runs.append({"item": int(r["item"]), "breakpoint": _int(r.get("breakpoint"), 0, 10000) or 0,
                             "schedule": str(r.get("schedule") or "")[:10]})
        return ({"runs": runs, "task": str(d.get("task") or "")[:120]}, None) if runs else (None, "لا توجد نتائج")
    return None, "طريقة غير معروفة"


def clean_raisd(post):
    answers = {k: str(post.get(k) or "").strip()[:500] for k, _, _ in RAISD_QUESTIONS}
    top = [str(post.get(f"top{i}") or "").strip()[:60] for i in (1, 2, 3, 4, 5)]
    top = [t for t in top if t]
    if not any(answers.values()) and not top:
        return None, "اكتب إجابة واحدة على الأقل"
    return {"answers": answers, "top": top}, None
