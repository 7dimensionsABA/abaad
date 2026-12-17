"""أسئلة استبيان تقييم البرنامج ومنطق ظهوره بطريقة غير مزعجة."""
from datetime import timedelta

from django.utils import timezone

FIRST_AFTER = timedelta(hours=1)  # يظهر بعد ساعة من انضمام المستخدم، حتى يجرّب البرنامج أولاً
SNOOZE_DAYS = 14          # «لاحقاً» يؤجله أسبوعين
MAX_SNOOZES = 2           # بعد تأجيلين لا يظهر مرة أخرى
HIDE_ON = {"live", "live_session", "survey", "survey_action", "intake_form", "login", "logout"}

# (المفتاح، السؤال، النوع، الأدوار) — النوع: rate (1–5) | choice | text. الأدوار None = للجميع.
STAFF = ("center_admin", "supervisor", "therapist")
SECTIONS = [
    ("tech", "الاستخدام والتقنية", [
        ("ease", "سهولة استخدام البرنامج بشكل عام", "rate", None),
        ("speed", "سرعة فتح الصفحات وحفظ البيانات", "rate", None),
        ("mobile", "العمل على الجوال والجهاز اللوحي", "rate", None),
        ("clarity", "وضوح الواجهة والمصطلحات العربية", "rate", None),
        ("stable", "ثبات البرنامج (بدون أخطاء أو فقدان بيانات)", "rate", None),
        ("learn", "كم احتجت من الوقت لتتعلم الأساسيات؟", "choice", None,
         ["أقل من يوم", "عدة أيام", "أسبوع أو أكثر", "ما زلت أتعلم"]),
    ]),
    ("clinic", "العمل السريري", [
        ("measure", "ملاءمة طرق القياس لأهداف أطفالك", "rate", ("supervisor", "therapist")),
        ("live", "تسجيل البيانات أثناء الجلسة الحية", "rate", ("supervisor", "therapist")),
        ("charts", "فائدة الرسوم البيانية وقواعد القرار في اتخاذ القرار", "rate", ("supervisor", "therapist")),
        ("reports", "جودة التقارير والملاحظات المولّدة تلقائياً", "rate", STAFF),
        ("time", "الوقت الذي تستغرقه في التوثيق مقارنة بطريقتك السابقة", "choice", ("supervisor", "therapist"),
         ["أقل بكثير", "أقل قليلاً", "مماثل", "أكثر"]),
    ]),
    ("admin", "الإدارة والتشغيل", [
        ("perms", "التحكم في الصلاحيات والاعتماد", "rate", ("center_admin", "supervisor")),
        ("team", "متابعة عمل الفريق ومستوى الأطفال", "rate", ("center_admin", "supervisor")),
        ("family", "التواصل مع الأسر ومشاركتها", "rate", STAFF),
        ("value", "قيمة البرنامج مقابل سعره", "rate", ("center_admin",)),
    ]),
    ("parent", "تجربتك كولي أمر", [
        ("p_progress", "وضوح متابعة تقدّم طفلك", "rate", ("parent",)),
        ("p_reports", "فائدة التقارير التي تصلك", "rate", ("parent",)),
        ("p_home", "فائدة التدريب المنزلي والإرشادات", "rate", ("parent",)),
        ("p_contact", "سهولة التواصل مع المركز", "rate", ("parent",)),
    ]),
    ("open", "رأيك بكلماتك", [
        ("liked", "ما أكثر ما أعجبك في أبعاد؟", "text", None),
        ("missing", "ما الذي ينقصه أو تتمنى إضافته؟", "text", None),
    ]),
]
RATE_LABELS = ["ضعيف", "مقبول", "جيد", "جيد جداً", "ممتاز"]


def questions_for(role):
    out = []
    for key, title, qs in SECTIONS:
        items = []
        for q in qs:
            roles = q[3]
            if roles is None or role in roles:
                items.append({"k": q[0], "label": q[1], "type": q[2], "options": q[4] if len(q) > 4 else []})
        if items:
            out.append({"key": key, "title": title, "items": items})
    return out


def all_keys():
    return {q[0]: (q[1], q[2], sec) for sec, _, qs in SECTIONS for q in qs}


def should_show(request):
    u = request.user
    if not u.is_authenticated or u.is_platform or not getattr(u, "is_active", False):
        return False
    rm = getattr(request, "resolver_match", None)
    name = rm.url_name if rm else ""
    if name in HIDE_ON or "print" in (name or "") or request.method != "GET":
        return False
    now = timezone.now()
    if not u.date_joined or u.date_joined > now - FIRST_AFTER:
        return False
    from .models import SurveyResponse
    r = SurveyResponse.objects.filter(user=u).only("status", "snooze_until", "snoozes").first()
    if not r:
        return True
    if r.status != "snoozed" or r.snoozes >= MAX_SNOOZES:
        return False
    return not r.snooze_until or r.snooze_until <= now


def summary(qs):
    """تجميع النتائج لمدير المنصة: متوسط كل سؤال، توزيع الاختيارات، صافي نقاط الترويج."""
    keys = all_keys()
    rate, choice, texts = {}, {}, {"liked": [], "missing": []}
    for r in qs:
        for k, v in (r.answers or {}).items():
            if k not in keys or v in ("", None):
                continue
            label, typ, sec = keys[k]
            if typ == "rate":
                try:
                    rate.setdefault(k, []).append(int(v))
                except (TypeError, ValueError):
                    pass
            elif typ == "choice":
                choice.setdefault(k, {}).setdefault(str(v), 0)
                choice[k][str(v)] += 1
            elif k in texts:
                texts[k].append({"text": str(v), "role": r.role, "center": r.center.name if r.center_id else "", "date": r.submitted_at})
    rows = []
    for sec, title, qs_ in SECTIONS:
        for q in qs_:
            if q[2] == "rate" and q[0] in rate:
                vals = rate[q[0]]
                rows.append({"sec": title, "label": q[1], "n": len(vals), "avg": round(sum(vals) / len(vals), 2),
                             "pct": round(sum(vals) / len(vals) * 20)})
    choices = [{"label": keys[k][0], "counts": sorted(v.items(), key=lambda x: -x[1])} for k, v in choice.items()]
    n = [r.nps for r in qs if r.nps is not None]
    nps = None
    if n:
        nps = round((sum(1 for x in n if x >= 9) - sum(1 for x in n if x <= 6)) * 100 / len(n))
    return {"rows": rows, "choices": choices, "texts": texts, "nps": nps, "nps_n": len(n)}
