"""اقتراحات تلقائية من السجل النمائي والتشخيصات والخدمات — للفريق، وليست تشخيصاً.

حدود المحطات النمائية من قوائم CDC/AAP 2022 (العمر الذي يبلغ فيه 75% من الأطفال المهارة):
جلس دون مساندة 9 أشهر، أشار ليطلب 15 شهراً، كلمة أو كلمتان 15 شهراً، مشى وحده 18 شهراً، جملة من كلمتين 24 شهراً.
"""
from datetime import date

from .arabic import months as M

MILESTONES = [  # (الحقل، الاسم، العمر المتوقع بالأشهر)
    ("m_sat", "الجلوس دون مساندة", 9),
    ("m_pointed", "الإشارة للطلب أو المشاركة", 15),
    ("m_first_word", "أول كلمة ذات معنى", 15),
    ("m_walked", "المشي دون مساعدة", 18),
    ("m_two_words", "جملة من كلمتين", 24),
]


def months_between(a, b):
    return (b.year - a.year) * 12 + b.month - a.month - (b.day < a.day)


def milestone_rows(h):
    rows = []
    for f, label, exp in MILESTONES:
        v = getattr(h, f) if h else None
        rows.append({"label": label, "value": v, "expected": exp, "late": v is not None and v > exp})
    return rows


def suggestions(child):
    """قائمة (المستوى، النص). المستوى: alert عاجل، warn يُنصح، info معلومة."""
    h = getattr(child, "dev_history", None)
    dx = list(child.diagnoses.all())
    sv = list(child.services.all())
    out = []
    if not h:
        out.append(("info", "لم يُعبّأ السجل النمائي بعد. ابدأ بالمحطات النمائية وفحص السمع والنظر وعمر ملاحظة القلق."))
    if h and h.regression == "yes":
        out.append(("alert", "يوجد تراجع في مهارات مكتسبة: فقدان أي مهارة في أي عمر علامة تستدعي مراجعة طبية نمائية إن لم تتم، وتوثيق العمر والمهارات بدقة."))
    for r in milestone_rows(h):
        if r["late"]:
            out.append(("warn", f"{r['label']} في عمر {M(r['value'])}، بينما يبلغه 75% من الأطفال بعمر {M(r['expected'])} (CDC 2022). يُراعى في التقييم وترتيب الأهداف."))
    names = {d.name for d in dx}
    lang_concern = names & {"asd", "language", "gdd"} or (h and h.m_first_word and h.m_first_word > 15)
    if h and not h.hearing_test and lang_concern:
        out.append(("warn", "لا يوجد فحص سمع موثّق. يُوصى بتقييم السمع لكل طفل لديه تأخر لغوي أو اشتباه طيف توحد قبل بناء أهداف اللغة."))
    elif not h and lang_concern:
        out.append(("warn", "لا يوجد فحص سمع موثّق. يُوصى بتقييم السمع عند وجود تأخر لغوي."))
    if h and h.hearing_test == "concern" and "hearing" not in names:
        out.append(("warn", "فحص السمع فيه ملاحظة: نسّق مع أخصائي السمعيات وراجع أهداف التواصل بناءً على النتيجة."))
    if h and not h.vision_test:
        out.append(("info", "لا يوجد فحص نظر موثّق. يفيد توثيقه خاصة مع المهام البصرية ولوحة التواصل بالصور."))
    if h and h.seizures == "yes":
        out.append(("warn", "توجد نوبات تشنج: أضف إجراءات السلامة في خطة الأزمات، ونسّق مع الطبيب المعالج."))
    if not dx:
        out.append(("info", "لا يوجد تشخيص مسجّل. سجّل التشخيصات بتاريخها والجهة والأداة المستخدمة."))
    for d in dx:
        if d.name == "asd" and not (d.level and d.tools):
            out.append(("info", f"تشخيص «{d.label}»: وثّق مستوى الدعم (DSM-5) وأداة التشخيص (مثل ADOS-2) إن توفرت في التقرير."))
        if d.date and child.age_months is not None and child.age_months < 216 and months_between(d.date, date.today()) >= 36:
            out.append(("info", f"مضى أكثر من 3 سنوات على تشخيص «{d.label}» ({d.date}). قد يفيد تحديث التقييم لتوجيه الخطة الحالية."))
    first_dx = min((d.date for d in dx if d.date), default=None)
    if first_dx and child.birth_date:
        age_dx = months_between(child.birth_date, first_dx)
        txt = f"عمر أول تشخيص: {M(age_dx)}."
        if h and h.first_concern_months is not None and age_dx >= h.first_concern_months:
            txt += f" الفجوة بين ملاحظة القلق والتشخيص: {M(age_dx - h.first_concern_months)}."
        out.append(("info", txt))
    current = [s for s in sv if s.current]
    if not current:
        out.append(("info", "لا توجد خدمات حالية مسجّلة. سجّل كل الخدمات التي يتلقاها الطفل الآن (داخل المركز وخارجه) لتنسيق الأهداف."))
    else:
        hrs = sum(float(s.hours_per_week or 0) for s in current)
        if hrs:
            out.append(("info", f"مجموع ساعات الخدمات الحالية: {hrs:g} ساعة أسبوعياً في {len(current)} خدمة."))
    kinds = [s.kind for s in current]
    if kinds.count("aba") > 1:
        out.append(("warn", "يتلقى الطفل ABA من أكثر من جهة حالياً: نسّق الأهداف وطرق التعزيز بين الجهات لتجنب التعارض."))
    if names & {"asd", "language"} and not any(s.kind == "speech" for s in sv):
        out.append(("info", "لا توجد خدمة نطق ولغة مسجّلة سابقاً أو حالياً. يُنظر في الحاجة لتقييم لغوي وتنسيق أهداف التواصل."))
    if any(s.kind == "speech" for s in current) or any(s.kind == "ot" for s in current):
        out.append(("info", "يوجد أخصائي نطق أو علاج وظيفي حالياً: شارك معه أهداف التواصل والاستقلالية لتعميمها."))
    for s in sv:
        if not s.current and not s.end_reason:
            out.append(("info", f"خدمة «{s.get_kind_display()}» انتهت دون سبب موثّق. توثيق سبب التوقف يفيد عند التخطيط."))
            break
    return out


def timeline(child):
    """أحداث مرتبة زمنياً: التشخيصات وبدء الخدمات وانتهاؤها."""
    ev = []
    for d in child.diagnoses.all():
        if d.date:
            ev.append((d.date, "dx", f"تشخيص: {d.label}" + (f" — {d.facility}" if d.facility else "")))
    for s in child.services.all():
        if s.start_date:
            ev.append((s.start_date, "start", f"بدء {s.get_kind_display()}" + (f" — {s.provider}" if s.provider else "")))
        if s.end_date and s.end_date <= date.today():
            ev.append((s.end_date, "end", f"انتهاء {s.get_kind_display()}" + (f" ({s.end_reason})" if s.end_reason else "")))
    ev.sort(key=lambda x: x[0])
    return [{"date": d, "kind": k, "text": t,
             "age": months_between(child.birth_date, d) if child.birth_date and d >= child.birth_date else None} for d, k, t in ev]
