"""إدارة السلوك التنظيمي (OBM) في أبعاد.

كل المؤشرات تُحسب من بيانات يسجّلها المركز أصلاً (المواعيد، الجلسات، ملاحظات الجلسة، اتفاق الملاحظين،
تقييم الكفاءة، ملاحظات سلامة التطبيق، الإشراف، التدريب)، فلا يحتاج الفريق إدخالاً إضافياً.

المبادئ:
- نقيس سلوك الموظف نفسه (التطبيق، التوثيق، الالتزام)، لا تقدّم الأطفال، حتى لا يُظلم من يعمل مع الحالات الأصعب.
- التغذية الراجعة خاصة بصاحبها وتقارنه بنفسه، ولا يوجد ترتيب علني بين الموظفين.
"""
from collections import OrderedDict
from datetime import date, datetime, timedelta

from django.db.models import Avg, Q, Sum
from django.utils import timezone

from . import permissions as P

# ------------------------------------------------------------------ الإجراءات الافتراضية لسلامة التطبيق
DEFAULT_PROCEDURES = [
    ("المحاولات المنفصلة (DTT)", "تطبيق محاولة كاملة: التعليمة، التلقين، الاستجابة، العاقبة، والفاصل بين المحاولات", [
        "جهّز المواد والمعززات قبل البدء وأبعد المشتتات",
        "تأكد من انتباه الطفل قبل تقديم التعليمة",
        "قدّم التعليمة مرة واحدة بصيغة واضحة ومتسقة مع الخطة",
        "استخدم مستوى التلقين المحدد في الخطة وفي توقيته",
        "قدّم المعزز فوراً (خلال 3 ثوانٍ) بعد الاستجابة الصحيحة",
        "طبّق إجراء تصحيح الخطأ كما هو مكتوب في الخطة",
        "حافظ على فاصل قصير ومناسب بين المحاولات",
        "نوّع ترتيب المثيرات والأهداف ولم يكرر نمطاً متوقعاً",
        "سجّل كل محاولة مباشرة بعد حدوثها",
    ]),
    ("التعليم في البيئة الطبيعية (NET)", "استثمار دافعية الطفل في مواقف اللعب والروتين", [
        "رتّب البيئة لخلق فرص للتواصل والطلب",
        "اتبع اهتمام الطفل وحدد دافعيته قبل تقديم الفرصة",
        "انتظر بادرة الطفل قبل التلقين",
        "قدّم الفرصة التعليمية المرتبطة بالهدف المكتوب",
        "قدّم المعزز الطبيعي المرتبط بالاستجابة مباشرة",
        "وزّع الفرص التعليمية على الجلسة بشكل كافٍ",
        "سجّل الفرص والاستجابات",
    ]),
    ("التلقين وإخفاؤه", "اختيار مستوى التلقين المناسب وإخفاؤه بالتدريج لتجنب الاعتمادية", [
        "استخدم هرمية التلقين المحددة في الخطة (من الأكثر للأقل أو العكس)",
        "قدّم التلقين في التوقيت الصحيح (فوري أو بعد مهلة انتظار محددة)",
        "أخفى التلقين بالتدريج حسب معيار الخطة",
        "عزّز الاستجابة المستقلة أكثر من الاستجابة الملقنة",
        "تجنب التلقين غير المقصود (نظرات، إيماءات)",
        "سجّل مستوى التلقين المستخدم",
    ]),
    ("تحليل المهمة والتسلسل", "تعليم المهارة خطوة بخطوة بطريقة التسلسل المحددة", [
        "التزم بخطوات تحليل المهمة بترتيبها",
        "طبّق طريقة التسلسل المحددة (كلي/أمامي/خلفي)",
        "قدّم المساعدة بالمستوى المحدد لكل خطوة",
        "عزّز إتمام الخطوة المستهدفة أو السلسلة كاملة حسب الخطة",
        "سجّل أداء كل خطوة",
    ]),
    ("تطبيق خطة خفض السلوك", "الالتزام بإجراءات الوقاية والاستجابة في خطة خفض المشاكل السلوكية", [
        "طبّق الاستراتيجيات الوقائية المكتوبة في الخطة",
        "علّم السلوك البديل وعززه عند حدوثه",
        "استجاب للسلوك المستهدف كما تنص الخطة دون تعزيزه",
        "حافظ على هدوئه ولغة جسد محايدة",
        "سجّل حدوث السلوك بطريقة القياس المحددة",
    ]),
    ("تقديم المعززات", "فاعلية التعزيز وجدوله", [
        "تأكد من تفضيل الطفل للمعزز قبل الجلسة",
        "طبّق جدول التعزيز المحدد في الخطة",
        "قرن المعزز بالثناء الوصفي",
        "تجنب الإشباع بكميات مناسبة من المعزز",
        "لم يقدّم المعزز بعد سلوك غير مرغوب",
    ]),
]


def ensure_procedures(center):
    from .models import IntegrityProcedure
    if not IntegrityProcedure.objects.filter(center=center).exists():
        IntegrityProcedure.objects.bulk_create([
            IntegrityProcedure(center=center, title=t, description=d, items=list(items), order=i)
            for i, (t, d, items) in enumerate(DEFAULT_PROCEDURES)])
    return IntegrityProcedure.objects.filter(center=center)


def settings_for(center):
    from .models import OBMSettings
    return OBMSettings.objects.get_or_create(center=center)[0]


def checklist_from_post(post, items, prefix="i"):
    """يحوّل إجابات النموذج إلى [{t, v}] ويحسب النسبة من البنود المنطبقة."""
    out = []
    for n, t in enumerate(items):
        raw = post.get(f"{prefix}{n}")
        v = 1 if raw == "1" else (0 if raw == "0" else None)
        out.append({"t": t, "v": v})
    return out, pct_of(out)


def pct_of(items):
    scored = [x["v"] for x in items if x.get("v") is not None]
    return round(sum(scored) * 100 / len(scored), 1) if scored else None


# ------------------------------------------------------------------ مؤشرات بطاقة الأداء
METRICS = OrderedDict([
    ("delivery", {"label": "تنفيذ الجلسات المجدولة", "feature": "attendance", "min": 85, "goal": 98, "w": 2,
                  "help": "الجلسات المنفذة من المجدولة، دون احتساب غياب الأسرة"}),
    ("data_recorded", {"label": "تسجيل بيانات الجلسات", "feature": "attendance", "min": 80, "goal": 100, "w": 2,
                       "help": "الجلسات المنفذة التي سُجلت بياناتها في الجلسة الحية"}),
    ("notes_timely", {"label": "إنهاء ملاحظة الجلسة في وقتها", "feature": "session_notes", "min": 60, "goal": 95, "w": 2,
                      "help": "الجلسات التي أُنهيت ملاحظتها خلال المهلة المحددة"}),
    ("integrity", {"label": "سلامة التطبيق", "feature": "integrity", "min": 70, "goal": 90, "w": 3,
                   "help": "متوسط ملاحظات سلامة تطبيق الإجراءات وخطط السلوك"}),
    ("ioa", {"label": "اتفاق الملاحظين", "feature": "ioa", "min": 70, "goal": 90, "w": 1,
             "help": "متوسط الاتفاق في الجلسات التي كان فيها الملاحِظ الأساسي"}),
    ("supervision", {"label": "الإشراف من ساعات الخدمة", "feature": "supervision", "min": 50, "goal": 100, "w": 1,
                     "help": "ساعات الإشراف المستلمة كنسبة من المطلوب حسب إعداد المركز", "of_goal": True}),
    ("training", {"label": "إتمام التدريبات", "feature": "bst", "min": 50, "goal": 100, "w": 1,
                  "help": "وحدات التدريب المسندة التي أتقنها الموظف"}),
    ("competency", {"label": "تقييم الكفاءة", "feature": "competency", "min": 60, "goal": 90, "w": 2,
                    "help": "نتيجة آخر تقييم كفاءة بالملاحظة المباشرة"}),
])


def metric_config(center):
    """المؤشرات المفعّلة للمركز مع أوزانها وحدودها (الافتراضي + تخصيص المركز)، والميزة في الباقة."""
    st = settings_for(center)
    feats = P.center_features(center)
    out = OrderedDict()
    for k, m in METRICS.items():
        c = dict(m, key=k, on=True)
        c.update({x: y for x, y in (st.metrics or {}).get(k, {}).items() if x in ("on", "w", "min", "goal")})
        c["available"] = m["feature"] in feats
        out[k] = c
    return out


def month_bounds(d=None):
    d = d or timezone.localdate()
    start = d.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return start, end


def parse_month(value):
    try:
        return datetime.strptime(value, "%Y-%m").date()
    except (TypeError, ValueError):
        return timezone.localdate()


def _pct(a, b):
    return round(a * 100 / b, 1) if b else None


def service_minutes(center, user, start, end):
    """ساعات الخدمة المباشرة: الجلسات المنفذة في المواعيد، وإلا مدة الجلسات المسجلة."""
    from .models import Appointment, Session
    appts = Appointment.objects.filter(child__center=center, therapist=user, status="attended", date__range=(start, end))
    if appts.exists():
        return sum((a.minutes or (a.package.minutes if a.package_id else 60)) for a in appts.select_related("package"))
    total = 0
    for s in Session.objects.filter(therapist=user, started_at__date__range=(start, end), ended_at__isnull=False):
        total += max(0, int((s.ended_at - s.started_at).total_seconds() // 60))
    return total


def supervision_summary(center, user, start, end):
    from .models import SupervisionLog
    st = settings_for(center)
    logs = SupervisionLog.objects.filter(center=center, supervisee=user, date__range=(start, end))
    sup = logs.aggregate(m=Sum("minutes"))["m"] or 0
    direct = logs.filter(kind="direct").aggregate(m=Sum("minutes"))["m"] or 0
    svc = service_minutes(center, user, start, end)
    pct = round(sup * 100 / svc, 1) if svc else None
    need = round(svc * st.supervision_pct / 100)
    return {"minutes": sup, "direct": direct, "service": svc, "pct": pct, "required_pct": st.supervision_pct,
            "required": need, "short": max(0, need - sup), "of_goal": round(sup * 100 / need, 1) if need else None,
            "unsigned": logs.filter(signed_at__isnull=True).count(), "count": logs.count()}


def metric_value(center, user, key, start, end):
    """قيمة مؤشر لموظف في فترة، أو None إن لم تتوفر بيانات."""
    from .models import Appointment, CompetencyAssessment, FidelityCheck, IntegrityCheck, IOARecord, Session, TrainingAssignment
    if key == "delivery":
        qs = Appointment.objects.filter(child__center=center, therapist=user, date__range=(start, min(end, timezone.localdate())))
        done = qs.filter(status="attended").count()
        missed = qs.filter(status="absent", reason__in=["therapist", "center"]).count()
        missed += qs.filter(status="scheduled", date__lt=timezone.localdate()).count()  # لم يُسجَّل حضوره
        return _pct(done, done + missed)
    if key == "data_recorded":
        qs = Appointment.objects.filter(child__center=center, therapist=user, status="attended", date__range=(start, end))
        return _pct(qs.filter(session__isnull=False).count(), qs.count())
    if key == "notes_timely":
        hours = settings_for(center).note_hours
        sessions = Session.objects.filter(child__center=center, therapist=user, started_at__date__range=(start, end)).select_related("note_doc")
        n = ok = 0
        for s in sessions:
            n += 1
            try:
                doc = s.note_doc
            except Exception:
                doc = None
            if doc and doc.finalized_at and doc.finalized_at - s.started_at <= timedelta(hours=hours):
                ok += 1
        return _pct(ok, n)
    if key == "integrity":
        vals = list(IntegrityCheck.objects.filter(center=center, staff=user, date__range=(start, end)).values_list("pct", flat=True))
        vals += [v for v in FidelityCheck.objects.filter(observed=user, plan__child__center=center, date__range=(start, end),
                                                          pct__isnull=False).values_list("pct", flat=True)]
        return round(sum(vals) / len(vals), 1) if vals else None
    if key == "ioa":
        v = IOARecord.objects.filter(child__center=center, primary_observer=user, date__range=(start, end)).aggregate(a=Avg("agreement"))["a"]
        return round(v, 1) if v is not None else None
    if key == "supervision":
        if user.role not in ("therapist",):
            return None
        v = supervision_summary(center, user, start, end)["of_goal"]
        return min(v, 100.0) if v is not None else None  # اكتمال المطلوب = 100%
    if key == "training":
        qs = TrainingAssignment.objects.filter(module__center=center, staff=user, created_at__date__lte=end)
        return _pct(qs.filter(status="passed").count(), qs.count())
    if key == "competency":
        a = CompetencyAssessment.objects.filter(center=center, staff=user, date__lte=end).first()
        return a.pct if a else None
    return None


def metric_score(value, cfg):
    """تحويل قيمة المؤشر إلى نقاط من 100 بين الحد الأدنى والهدف (مصفوفة الأداء)."""
    if value is None:
        return None
    lo, hi = float(cfg["min"]), float(cfg["goal"])
    if hi <= lo:
        return 100.0 if value >= hi else 0.0
    return round(max(0.0, min(1.0, (value - lo) / (hi - lo))) * 100, 1)


def level(score):
    if score is None:
        return ("لا بيانات", "")
    if score >= 90:
        return ("متميز", "ok")
    if score >= 70:
        return ("جيد", "warn")
    return ("يحتاج دعماً", "bad")


def scorecard(center, user, start, end, cfg=None):
    cfg = cfg or metric_config(center)
    rows, wsum, total = [], 0.0, 0.0
    for k, c in cfg.items():
        if not (c["on"] and c["available"]):
            continue
        v = metric_value(center, user, k, min(start, end), end)
        s = metric_score(v, c)
        if s is not None and float(c["w"]) > 0:
            wsum += float(c["w"])
            total += s * float(c["w"])
        rows.append({"key": k, "label": c["label"], "help": c["help"], "value": v, "score": s, "min": c["min"], "goal": c["goal"],
                     "w": c["w"], "tag": level(s)[1], "of_goal": c.get("of_goal", False)})
    overall = round(total / wsum, 1) if wsum else None
    return {"rows": rows, "overall": overall, "level": level(overall)}


def trend(center, user, months=6, cfg=None):
    """النتيجة العامة وكل مؤشر شهراً بشهر، للتغذية الراجعة البيانية (مقارنة الموظف بنفسه)."""
    cfg = cfg or metric_config(center)
    today = timezone.localdate()
    labels, overall, series = [], [], OrderedDict((k, []) for k, c in cfg.items() if c["on"] and c["available"])
    first = today.replace(day=1)
    for i in range(months - 1, -1, -1):
        y, m = first.year, first.month - i
        while m <= 0:
            y, m = y - 1, m + 12
        s, e = month_bounds(date(y, m, 1))
        sc = scorecard(center, user, s, min(e, today), cfg)
        labels.append(f"{y}-{m:02d}")
        overall.append(sc["overall"])
        by = {r["key"]: r["value"] for r in sc["rows"]}
        for k in series:
            series[k].append(by.get(k))
    return {"labels": labels, "overall": overall,
            "series": [{"key": k, "label": cfg[k]["label"], "data": v} for k, v in series.items()]}


def staff_qs(center):
    from .models import User
    return User.objects.filter(center=center, is_active=True, role__in=["therapist", "supervisor"]).order_by("display_name", "username")


# ------------------------------------------------------------------ التدريب (BST)
def evaluate_assignment(assignment):
    """يحدّث حالة التدريب: أتقن إذا حققت آخر N محاولات معيار الإتقان."""
    m = assignment.module
    atts = list(assignment.attempts.order_by("date", "id"))
    last = atts[-m.mastery_runs:] if m.mastery_runs else atts
    passed = len(last) >= max(1, m.mastery_runs) and all(a.pct >= m.mastery_pct for a in last)
    if passed and assignment.status != "passed":
        assignment.status, assignment.passed_at = "passed", timezone.now()
    elif not passed and atts:
        assignment.status, assignment.passed_at = "in_progress", None
    elif not passed and (assignment.instructions_read_at or assignment.modeled_at):
        assignment.status = "in_progress"
    assignment.save(update_fields=["status", "passed_at"])
    return passed


def assign_required(center, user, by=None):
    """إسناد الوحدات الإلزامية لموظف جديد (أو لمن لم تُسند له بعد)."""
    from .models import TrainingAssignment, TrainingModule
    n = 0
    for m in TrainingModule.objects.filter(center=center, required=True, is_active=True):
        _, created = TrainingAssignment.objects.get_or_create(module=m, staff=user, defaults={
            "assigned_by": by, "due_date": timezone.localdate() + timedelta(days=30)})
        n += created
    return n


# ------------------------------------------------------------------ تشخيص أسباب الأداء (مستوحى من PDC-HS)
# صياغة أبعاد الخاصة لمجالات أداة PDC-HS الأربعة (Carr وزملاؤه، 2013). الإجابة «لا» تشير لسبب محتمل في المجال.
PDC_DOMAINS = OrderedDict([
    ("training", {"name": "التدريب", "questions": [
        ("t1", "هل يستطيع الموظف وصف الأداء المطلوب وخطواته بدقة؟"),
        ("t2", "هل سبق أن أدّى المهمة بشكل صحيح أمام المشرف؟"),
        ("t3", "هل يؤديها بسرعة وطلاقة عندما يُطلب منه ذلك؟"),
        ("t4", "هل تلقى تدريباً عملياً (تمرين وتغذية راجعة) على هذه المهمة تحديداً؟"),
     ], "interventions": [
        "إسناد وحدة تدريب BST للمهمة حتى معيار الإتقان",
        "نمذجة المهمة أمامه ثم تمرين بلعب الأدوار",
        "تدريب في الموقف الفعلي مع تغذية راجعة فورية",
     ]}),
    ("clarity", {"name": "وضوح المهمة والتذكير بها", "questions": [
        ("c1", "هل يعرف الموظف أن هذه المهمة من مسؤولياته وما المتوقع منه فيها؟"),
        ("c2", "هل توجد تعليمات مكتوبة أو قائمة خطوات متاحة له وقت العمل؟"),
        ("c3", "هل يعرف متى يجب أن ينفذها وبأي معيار تُعد منجزة؟"),
        ("c4", "هل توجد تذكيرات أو مثيرات في بيئة العمل تذكّره بأدائها؟"),
     ], "interventions": [
        "توضيح المهمة كتابياً مع معيار الإنجاز وموعده",
        "قائمة تحقق (Checklist) تُستخدم أثناء العمل",
        "تذكيرات مجدولة أو إشعارات في وقت المهمة",
        "تحديد هدف أداء متفق عليه بمستوى واضح",
     ]}),
    ("resources", {"name": "الموارد والأدوات والإجراءات", "questions": [
        ("r1", "هل تتوفر الأدوات والمواد اللازمة للمهمة عند الحاجة إليها؟"),
        ("r2", "هل الوقت المتاح كافٍ لأداء المهمة ضمن جدول الموظف؟"),
        ("r3", "هل خطوات العمل منظمة بحيث لا تعيقها مهام أو إجراءات أخرى؟"),
        ("r4", "هل يمكن أداء المهمة دون جهد زائد أو خطوات غير ضرورية؟"),
     ], "interventions": [
        "توفير الأدوات والمواد وتنظيم مكانها",
        "إعادة توزيع الجدول أو تخفيف المهام المتعارضة",
        "تبسيط خطوات العمل وإزالة الخطوات غير الضرورية",
     ]}),
    ("consequences", {"name": "العواقب والجهد والتنافس", "questions": [
        ("q1", "هل يحصل الموظف على تغذية راجعة منتظمة عن أدائه في هذه المهمة؟"),
        ("q2", "هل يلاحظ المشرف الأداء الجيد ويشيد به عند حدوثه؟"),
        ("q3", "هل يرى الموظف نتيجة أدائه (بيانات أو رسم بياني)؟"),
        ("q4", "هل يخلو أداء المهمة من عواقب غير مرغوبة له (تأخير، لوم، عبء إضافي)؟"),
        ("q5", "هل المهمة أسهل أو أهم عنده من مهام أخرى تنافسها على وقته؟"),
     ], "interventions": [
        "تغذية راجعة بيانية أسبوعية مع مراقبة ذاتية",
        "إشادة وصفية فورية عند الأداء الصحيح",
        "إزالة العواقب غير المرغوبة المرتبطة بالأداء",
        "ربط الأداء بتقدير أو حافز يتفق عليه المركز",
     ]}),
])


def pdc_score(answers):
    """لكل مجال: عدد المؤشرات السلبية (لا) من البنود المجاب عنها. المجال الأعلى = السبب الأرجح."""
    scores = OrderedDict()
    for k, d in PDC_DOMAINS.items():
        ans = [answers.get(q) for q, _ in d["questions"] if answers.get(q) in ("yes", "no")]
        no = sum(1 for a in ans if a == "no")
        scores[k] = {"name": d["name"], "issues": no, "answered": len(ans), "pct": round(no * 100 / len(ans)) if ans else 0}
    return scores


def pdc_recommendations(scores):
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1]["pct"], -kv[1]["issues"]))
    return [{"key": k, "name": s["name"], "pct": s["pct"], "issues": s["issues"], "interventions": PDC_DOMAINS[k]["interventions"]}
            for k, s in ranked if s["issues"] > 0]


# ------------------------------------------------------------------ أهداف الأداء
def goal_progress(goal):
    """القيمة الحالية لهدف الأداء ونسبة التقدم نحوه."""
    if goal.metric:
        end = min(goal.end_date, timezone.localdate())
        cur = metric_value(goal.center, goal.staff, goal.metric, goal.start_date, end)
    else:
        cur = goal.current
    if cur is None:
        return {"current": None, "pct": None, "met": False}
    base = goal.baseline if goal.baseline is not None else 0
    span = goal.target - base
    pct = 100 if span == 0 else round(max(0, min(1, (cur - base) / span)) * 100)
    return {"current": cur, "pct": pct, "met": cur >= goal.target if span >= 0 else cur <= goal.target}


# ------------------------------------------------------------------ نظام الأداء في المركز (BSA / TPS)
def system_overview(center):
    """صورة المركز كنظام: المدخلات ← العمليات ← المخرجات، وحلقات التغذية الراجعة، مع تنبيهات وتوصيات."""
    from .models import (Appointment, Child, CompetencyAssessment, IntegrityCheck, PerformanceDiagnosis, PerformanceFeedback,
                         PerformanceGoal, Recognition, Session, SupervisionLog, TrainingAssignment)
    from . import services as S
    feats = P.center_features(center)
    st = settings_for(center)
    today = timezone.localdate()
    m_start, _ = month_bounds(today)
    d30, d90 = today - timedelta(days=30), today - timedelta(days=90)
    staff = list(staff_qs(center))
    therapists = [u for u in staff if u.role == "therapist"] or staff
    n_staff = len(staff)
    kids = Child.objects.filter(center=center, is_active=True).count()
    flags = []

    def flag(level_, text, fix, url=""):
        flags.append({"level": level_, "text": text, "fix": fix, "url": url})

    # المدخلات
    inputs = [{"label": "الفريق النشط", "value": n_staff}, {"label": "الأطفال النشطون", "value": kids},
              {"label": "أطفال لكل أخصائي", "value": round(kids / len(therapists), 1) if therapists else "-"}]
    if "bst" in feats:
        req = TrainingAssignment.objects.filter(module__center=center, module__required=True, staff__in=staff)
        trained = _pct(req.filter(status="passed").count(), req.count())
        inputs.append({"label": "إتمام التدريبات الإلزامية", "value": trained, "pct": True, "goal": 100})
        overdue = req.exclude(status="passed").filter(due_date__lt=today).count()
        if overdue:
            flag("warn", f"{overdue} تدريباً إلزامياً تجاوز موعده", "تابع المتدربين وحدد مواعيد التمرين", "training_list")
    if "competency" in feats:
        latest = [CompetencyAssessment.objects.filter(center=center, staff=u).first() for u in staff]
        vals = [a.pct for a in latest if a]
        inputs.append({"label": "متوسط الكفاءة", "value": round(sum(vals) / len(vals), 1) if vals else None, "pct": True, "goal": 90})
        never = sum(1 for a in latest if not a)
        if never:
            flag("warn", f"{never} من الفريق بلا تقييم كفاءة", "جدول تقييماً بالملاحظة المباشرة", "competency_list")

    # العمليات
    processes = []
    if "integrity" in feats:
        v = IntegrityCheck.objects.filter(center=center, date__gte=d90).aggregate(a=Avg("pct"))["a"]
        observed = IntegrityCheck.objects.filter(center=center, date__gte=d30).values("staff").distinct().count()
        processes.append({"label": "متوسط سلامة التطبيق (90 يوماً)", "value": round(v, 1) if v is not None else None, "pct": True,
                          "goal": st.integrity_goal})
        processes.append({"label": "من لوحظ تطبيقه آخر 30 يوماً", "value": _pct(observed, len(therapists)), "pct": True, "goal": 100})
        if v is not None and v < st.integrity_goal:
            flag("bad", f"سلامة التطبيق {round(v)}% أقل من معيار المركز {st.integrity_goal}%",
                 "شخّص السبب (تدريب أم وضوح أم موارد أم عواقب) قبل اختيار التدخل", "pdc_list" if "pdc" in feats else "integrity_list")
        if therapists and observed < len(therapists):
            flag("warn", f"{len(therapists) - observed} أخصائياً لم يُلاحَظ تطبيقه منذ 30 يوماً", "جدول ملاحظة مباشرة قصيرة لكل منهم",
                 "integrity_list")
    if "ioa" in feats:
        ov = S.ioa_overview(Child.objects.filter(center=center, is_active=True), days=90)
        processes.append({"label": "متوسط اتفاق الملاحظين", "value": ov.get("mean"), "pct": True, "goal": st.ioa_goal})
    if "supervision" in feats:
        sums = [supervision_summary(center, u, m_start, today) for u in therapists]
        svc = sum(x["service"] for x in sums)
        sup = sum(x["minutes"] for x in sums)
        processes.append({"label": "الإشراف من ساعات الخدمة هذا الشهر", "value": _pct(sup, svc), "pct": True, "goal": st.supervision_pct})
        short = sum(1 for x in sums if x["service"] and x["minutes"] < x["required"])
        if short and today.day >= 20:
            flag("warn", f"{short} أخصائياً لم يكتمل إشرافهم المطلوب هذا الشهر", "جدول جلسات إشراف قبل نهاية الشهر", "supervision_list")
    if "session_notes" in feats:
        vals = [metric_value(center, u, "notes_timely", m_start, today) for u in therapists]
        vals = [x for x in vals if x is not None]
        processes.append({"label": "ملاحظات الجلسات في وقتها", "value": round(sum(vals) / len(vals), 1) if vals else None, "pct": True, "goal": 95})

    # المخرجات (على مستوى المركز فقط، لا تُستخدم لتقييم الأفراد)
    outputs = [{"label": "جلسات هذا الشهر", "value": Session.objects.filter(child__center=center, started_at__date__gte=m_start).count()}]
    if "attendance" in feats:
        ap = Appointment.objects.filter(child__center=center, date__range=(m_start, today))
        att, fam = ap.filter(status="attended").count(), ap.filter(status="absent", reason="family").count()
        miss = ap.filter(status="absent", reason__in=["therapist", "center"]).count()
        outputs.append({"label": "تنفيذ الجلسات المجدولة", "value": _pct(att, att + miss), "pct": True, "goal": 98})
        outputs.append({"label": "غياب الأسر", "value": _pct(fam, att + fam + miss), "pct": True})
        if miss and _pct(att, att + miss) < 90:
            flag("bad", f"{miss} جلسة أُلغيت هذا الشهر لأسباب من المركز أو الأخصائي", "راجع الجدول والإجازات وتوزيع الحالات", "schedule")
    from .models import Goal
    units = S.goal_units(Goal.objects.filter(child__center=center).prefetch_related("targets"), since=m_start)
    outputs.append({"label": "أهداف أتقنها الأطفال هذا الشهر", "value": units["mastered_since"]})

    # حلقات التغذية الراجعة
    fb = PerformanceFeedback.objects.filter(center=center, date__gte=d30)
    praise = fb.filter(kind__in=["praise", "both"]).count()
    corrective = fb.filter(kind__in=["corrective", "both"]).count()
    loops = [{"label": "تغذية راجعة لكل موظف (30 يوماً)", "value": round(fb.count() / n_staff, 1) if n_staff else "-"},
             {"label": "نسبة الإشادة إلى التصحيح", "value": f"{praise}:{corrective}"}]
    if n_staff and fb.count() < n_staff:
        flag("warn", "التغذية الراجعة أقل من مرة لكل موظف شهرياً", "اجعل لكل موظف تغذية راجعة أسبوعية قصيرة من بطاقة أدائه",
             "performance_team" if "scorecard" in feats else "integrity_list")
    if corrective and praise < corrective:
        flag("warn", "التصحيح أكثر من الإشادة", "ابدأ كل تغذية راجعة بما أُحسن تطبيقه؛ الإشادة الوصفية تُبقي الأداء الجيد", "")
    if "perf_goals" in feats:
        loops.append({"label": "أهداف أداء جارية", "value": PerformanceGoal.objects.filter(center=center, status="active").count()})
    if "pdc" in feats:
        open_d = PerformanceDiagnosis.objects.filter(center=center, status="open")
        loops.append({"label": "تشخيصات أداء قيد المتابعة", "value": open_d.count()})
        late = open_d.filter(follow_up__lt=today).count()
        if late:
            flag("warn", f"{late} تشخيص أداء تجاوز موعد متابعته", "قيّم أثر التدخل وأغلق التشخيص أو عدّل الخطة", "pdc_list")
    if "recognition" in feats:
        loops.append({"label": "شكر وتقدير (30 يوماً)", "value": Recognition.objects.filter(center=center, created_at__date__gte=d30).count()})
    if "supervision" in feats:
        unsigned = SupervisionLog.objects.filter(center=center, signed_at__isnull=True, date__lt=today - timedelta(days=7)).count()
        if unsigned:
            flag("warn", f"{unsigned} سجل إشراف لم يوقّعه الموظف منذ أكثر من أسبوع", "ذكّر الموظفين بالتوقيع من «أدائي»", "supervision_list")
    order = {"bad": 0, "warn": 1}
    flags.sort(key=lambda f: order.get(f["level"], 2))
    return {"inputs": inputs, "processes": processes, "outputs": outputs, "loops": loops, "flags": flags}
