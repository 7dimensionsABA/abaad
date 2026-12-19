"""الصلاحيات بطبقتين:

1. الدور: ماذا يستطيع المستخدم أن يفعل (قابلة للتخصيص لكل مركز في الباقات التي تسمح بذلك).
2. الباقة: ما الميزات المتاحة للمركز، وحدود عدد الأطفال والحسابات.

أي عملية تحتاج الاثنين معاً: أن تكون الميزة ضمن باقة المركز، وأن يملك دور المستخدم الصلاحية.
"""
from collections import OrderedDict

# ------------------------------------------------------------------ صلاحيات الأدوار
PERMS = OrderedDict([
    # (المفتاح): (الاسم، المجموعة)
    ("children_view_all", ("رؤية كل أطفال المركز (وليس المسؤول عنهم فقط)", "الأطفال")),
    ("children_manage", ("إضافة الأطفال وتعديل بياناتهم", "الأطفال")),
    ("parents_invite", ("دعوة أولياء الأمور وربطهم بالأطفال", "الأطفال")),
    ("sessions_record", ("تسجيل الجلسات وبيانات السلوك", "التسجيل")),
    ("assessment_edit", ("إجراء التقييم", "التسجيل")),
    ("goals_manage", ("إضافة الأهداف والخطة الفردية وتغيير المراحل", "الخطط")),
    ("goals_delete", ("حذف الأهداف", "الخطط")),
    ("bip_edit", ("إعداد خطط خفض المشاكل السلوكية", "الخطط")),
    ("attendance_manage", ("إدارة الباقات والمواعيد وقرار احتساب الغياب", "الحضور")),
    ("reports_edit", ("إعداد التقارير الشهرية", "التقارير")),
    ("approve", ("اعتماد الخطط والتقارير", "التقارير")),
    ("competency_assess", ("تقييم كفاءة الأخصائيين", "الإدارة")),
    ("integrity_observe", ("ملاحظة سلامة التطبيق وتقديم التغذية الراجعة", "إدارة الأداء")),
    ("supervision_log", ("تسجيل الإشراف ومتابعة نسبته", "إدارة الأداء")),
    ("training_manage", ("إعداد وحدات التدريب وتقييم المتدربين", "إدارة الأداء")),
    ("performance_manage", ("بطاقات الأداء وأهدافه وتشخيص أسبابه", "إدارة الأداء")),
    ("export", ("تصدير البيانات إلى Excel", "التقارير")),
    ("notes_add", ("إضافة التوصيات", "التقارير")),
    ("records_delete_any", ("حذف تسجيلات الآخرين", "الإدارة")),
    ("dashboard_view", ("لوحة المركز والمؤشرات", "الإدارة")),
    ("staff_manage", ("إدارة الفريق والحسابات", "الإدارة")),
    ("skills_manage", ("إدارة بنك المهارات", "الإدارة")),
    ("audit_view", ("سجل العمليات", "الإدارة")),
    ("settings_manage", ("إعدادات المركز والصلاحيات", "الإدارة")),
])

ALL = set(PERMS)
# صلاحيات لا تُمنح إلا لمدير المركز مهما كان التخصيص
ADMIN_ONLY = {"settings_manage"}

ROLE_DEFAULTS = {
    "center_admin": ALL,
    "supervisor": ALL - {"settings_manage"},
    "therapist": {"sessions_record", "assessment_edit", "goals_manage", "bip_edit", "reports_edit", "export", "notes_add"},
    "parent": set(),
}
EDITABLE_ROLES = ["supervisor", "therapist"]

# ------------------------------------------------------------------ ميزات الباقات
FEATURES = OrderedDict([
    ("live_session", "الجلسة الحية"),
    ("behavior", "تسجيل السلوك وخطة خفض المشاكل السلوكية"),
    ("reports", "التقارير الشهرية"),
    ("parent_portal", "بوابة ولي الأمر"),
    ("export", "تصدير Excel"),
    ("team", "فريق متعدد الحسابات"),
    ("approvals", "اعتماد المشرف للخطط والتقارير"),
    ("center_dashboard", "لوحة المركز والمؤشرات"),
    ("audit", "سجل العمليات"),
    ("custom_roles", "تخصيص صلاحيات الأدوار"),
    ("migration", "نقل البيانات من النظام السابق"),
    ("priority_support", "دعم بأولوية"),
    ("multi_branch", "فروع متعددة"),
    ("charts", "الرسوم البيانية"),
    ("assessment", "التقييم وبنك المهارات"),
    ("task_analysis", "تحليل المهمة (التسلسل)"),
    ("session_tools", "أدوات الجلسة: لوحة التعزيز الرمزي وأولاً/ثم"),
    ("ioa", "اتفاق المراقبين (IOA)"),
    ("family_report", "تقرير الأسرة"),
    ("maintenance", "اختبارات الاحتفاظ والتعميم"),
    ("competency", "تقييم كفاءة الأخصائيين"),
    ("session_notes", "ملاحظة الجلسة التلقائية"),
    ("decision_rules", "قواعد القرار المبنية على البيانات"),
    ("attendance", "سجل الحضور والباقات (تجريبية — بتفعيل خاص)"),
    ("network_hire", "الشبكة المهنية: معرفة وسيلة تواصل الأخصائيين للتوظيف والتعاون"),
    # إدارة السلوك التنظيمي (OBM)
    ("integrity", "سلامة تطبيق الإجراءات والتغذية الراجعة"),
    ("supervision", "سجل الإشراف ونسبته من ساعات الخدمة"),
    ("bst", "التدريب على المهارات السلوكية (BST)"),
    ("recognition", "الشكر والتقدير بين الفريق"),
    ("scorecard", "بطاقة الأداء الوظيفي والتغذية الراجعة البيانية"),
    ("perf_goals", "أهداف الأداء المتفق عليها"),
    ("pdc", "تشخيص أسباب الأداء (PDC-HS)"),
    ("obm_dashboard", "نظام الأداء في المركز (تحليل الأنظمة السلوكية)"),
    ("evidence_full", "الدليل العلمي المفصّل مع المراجع"),
    ("progress_report", "تقرير التقدم الشامل"),
    # باقة التشغيل: خدمات يقدّمها فريق أبعاد للمركز
    ("integrations", "التكامل التقني والربط مع أنظمة المركز"),
    ("managed_ops", "التشغيل والإعداد الكامل: نقل الملفات، بناء الخطط والقوالب، تدريب الفريق، ومدير حساب مخصص"),
])

# انطلاقة (مجانية): جمع البيانات الأساسي فقط
_FREE = {"live_session", "behavior"}
# المحترف: كل الأدوات السريرية وفريق صغير
_PRO = _FREE | {"charts", "assessment", "task_analysis", "session_tools", "ioa", "reports", "family_report",
                "parent_portal", "export", "team", "approvals", "maintenance", "competency", "session_notes", "decision_rules",
                "network_hire", "integrity", "supervision", "bst", "recognition", "evidence_full", "progress_report"}
# المؤسسات: المحترف + الإدارة والفروع
_CENTER = _PRO | {"center_dashboard", "audit", "custom_roles", "migration", "priority_support", "multi_branch",
                  "scorecard", "perf_goals", "pdc", "obm_dashboard"}
# التشغيل: المؤسسات + التكامل التقني والتشغيل الكامل من فريق أبعاد (بعرض سعر)
_OPS = _CENTER | {"integrations", "managed_ops"}

# الأسعار بالريال لكل طفل نشط، سنوية، غير شاملة ضريبة القيمة المضافة. مطابقة لصفحة «باقات أبعاد وأسعارها» على الموقع
PLANS = OrderedDict([
    # children: حد الأطفال الافتراضي (None = حسب المقاعد المدفوعة في max_children)، staff: حد الحسابات (None = بلا حد)
    # for: أنواع الحسابات التي تُعرض لها الباقة عند التسجيل (solo أخصائي مستقل، center مركز)
    # staff_by_type / children_by_type: الحد حسب نوع الحساب (يتقدّم على staff / children). أولياء الأمور لا يُحسبون
    ("trial", {"name": "تجربة المحترف (14 يوماً)", "features": _PRO, "children": 10, "staff": 5, "year": 0, "days": 14}),
    # تجربة المؤسسات لا تُعرض عند التسجيل (المؤسسات بالتواصل معنا)، ويفعّلها مدير المنصة عند الحاجة
    ("trial_center", {"name": "تجربة المؤسسات (14 يوماً)", "features": _CENTER, "children": 20, "staff": 10, "year": 0, "days": 14}),
    ("free", {"name": "انطلاقة", "features": _FREE, "children": 2, "staff": 1, "year": 0,
              "for": ("solo", "center", "supervision")}),
    # المحترف: المراكز الصغيرة 149 للطفل حتى 30 طفلاً و7 حسابات، والأخصائي المستقل مبلغ ثابت 990 لحسابين حتى 15 طفلاً،
    # ومشترك برنامج الإشراف مجاناً بحساب واحد حتى 15 طفلاً
    ("pro", {"name": "المحترف", "features": _PRO, "children": None, "staff": 7, "year": 149,
             "staff_by_type": {"solo": 2, "supervision": 1}, "children_by_type": {"center": 30, "solo": 15, "supervision": 15},
             "flat_by_type": {"solo": 990, "supervision": 0}, "for": ("solo", "center", "supervision"), "trial": "trial"}),
    # المؤسسات: من 15 طفلاً، والسعر حسب عدد الأطفال
    ("center", {"name": "المؤسسات", "features": _CENTER, "children": None, "staff": None, "min_children": 15,
                "tiers": [(15, 179), (50, 159), (100, 139)], "trial": "trial_center"}),
    # التشغيل: أعلى من المؤسسات، بعرض سعر حسب حجم المركز ونطاق العمل. لا تظهر في التسجيل؛ يفعّلها مدير المنصة بعد الاتفاق
    ("ops", {"name": "التشغيل", "features": _OPS, "children": None, "staff": None, "quote": True}),
])
# خصم التدشين: 30% على السنة الأولى لأول 10 مراكز، في المحترف للمراكز الصغيرة وفي المؤسسات
LAUNCH_DISCOUNT = 30
PLAN_CHOICES = [(k, v["name"]) for k, v in PLANS.items()]
TRIAL_PLANS = {k for k, v in PLANS.items() if v.get("days")}

# supervision: مشترك في برنامج الإشراف (QBA أو QASP-S) يحصل على المحترف مجاناً بحساب واحد. يحدده مدير المنصة، لا يظهر في التسجيل
ACCOUNT_TYPES = [("center", "مركز أو عيادة بفريق"), ("solo", "أخصائي مستقل"), ("supervision", "مشترك برنامج الإشراف")]
SIGNUP_ACCOUNT_TYPES = ACCOUNT_TYPES[:2]

# ما يُعرض في بطاقة كل باقة عند التسجيل، حسب نوع الحساب
SIGNUP_COPY = {
    ("free", "solo"): {"tag": "مجانية دائماً", "price": "مجاناً", "cta": "ابدأ مجاناً",
                       "points": ["حتى طفلين", "الجلسة الحية وتسجيل السلوك", "بلا بطاقة دفع"]},
    ("pro", "solo"): {"tag": "عرض الأخصائي المستقل", "price": "990 ر.س سنوياً · حسابان حتى 15 طفلاً",
                      "cta": "جرّب المحترف 14 يوماً",
                      "points": ["حسابان: لك ولمساعد أو أخصائي ظل", "الرسوم البيانية والتقييم وبنك المهارات", "التقارير الشهرية وتقرير الأسرة",
                                 "بوابة ولي الأمر", "أدوات الجلسة والدليل العلمي المفصّل"]},
    ("free", "center"): {"tag": "مجانية دائماً", "price": "مجاناً", "cta": "ابدأ مجاناً",
                         "points": ["حتى طفلين وحساب واحد", "الجلسة الحية وتسجيل السلوك", "مناسبة للتعرّف على المنصة"]},
    ("pro", "center"): {"tag": "عرض المراكز الصغيرة", "price": "149 ر.س للطفل سنوياً · حتى 30 طفلاً و7 حسابات",
                        "cta": "جرّب المحترف 14 يوماً",
                        "points": ["كل الأدوات السريرية", "فريق حتى 7 حسابات واعتماد المشرف",
                                   "بوابة ولي الأمر والتقارير", "سجل الإشراف وسلامة التطبيق",
                                   f"خصم التدشين {LAUNCH_DISCOUNT}% على السنة الأولى لأول 10 مراكز"]},
}


def can_start_trial(center):
    """زر «ابدأ تجربة المحترف»: لحساب «انطلاقة» لم يجرّب من قبل."""
    return bool(center) and center.plan == "free" and not getattr(center, "trial_used", True)


def plans_for_type(kind):
    """الباقات المناسبة لنوع الحساب (للوحة المنصة): الباقات المعروضة له وتجاربها، و«المؤسسات» وتجربتها للمراكز."""
    keys = []
    for k, v in PLANS.items():
        if kind in v.get("for", ()) or (kind == "center" and k in ("center", "ops")):
            if v.get("trial") and v["trial"] not in keys:
                keys.append(v["trial"])
            keys.append(k)
    return [k for k in PLANS if k in keys]


def signup_plans(kind):
    """الباقات المتاحة لنوع الحساب عند التسجيل، مع الباقة التي يبدأ بها الحساب فعلاً (التجربة للباقات المدفوعة)."""
    out = []
    for k, v in PLANS.items():
        if kind in v.get("for", ()):
            start = v.get("trial") or k
            out.append(dict(SIGNUP_COPY.get((k, kind), {}), key=k, name=v["name"], start=start,
                            days=PLANS[start].get("days", 0)))
    return out


def default_signup_plan(kind):
    """الباقة المختارة مسبقاً: المحترف لكل الأنواع (المؤسسات بالتواصل معنا)."""
    return "pro"


def yearly_price_per_child(plan_key, n_children):
    p = PLANS.get(plan_key) or {}
    if p.get("tiers"):
        price = p["tiers"][0][1]
        for frm, pr in p["tiers"]:
            if n_children >= frm:
                price = pr
        return price
    return p.get("year", 0)


def yearly_total(plan_key, n_children, kind="center"):
    """إجمالي الاشتراك السنوي (بدون الضريبة وقبل خصم التدشين) لعدد أطفال ونوع حساب.
    الأخصائي المستقل ومشترك الإشراف بمبلغ ثابت، والمؤسسات بحد أدنى 15 طفلاً."""
    p = PLANS.get(plan_key) or {}
    flat = (p.get("flat_by_type") or {}).get(kind)
    if flat is not None:
        return flat
    n = max(n_children, p.get("min_children", 0))
    total = n * yearly_price_per_child(plan_key, n)
    # قاعدة «لن تدفع أكثر من الشريحة التالية»: لا يتجاوز المبلغ سعر أقل عدد في أي شريحة أعلى
    for start, price in p.get("tiers") or []:
        if start > n:
            total = min(total, start * price)
    return total


def launch_price(price):
    """السعر بعد خصم التدشين، مقرّباً لأقرب ريال."""
    return round(price * (100 - LAUNCH_DISCOUNT) / 100)


def price_label(plan):
    if plan.get("quote"):
        return "حسب عرض السعر — تواصل معنا"
    if plan.get("tiers"):
        lo, hi = plan["tiers"][-1][1], plan["tiers"][0][1]
        return f"من {lo} إلى {hi} ر.س للطفل سنوياً (من {plan['min_children']} طفلاً)"
    if not plan.get("year"):
        return "مجاناً"
    s = f"{plan['year']} ر.س للطفل سنوياً"
    solo = (plan.get("flat_by_type") or {}).get("solo")
    if solo:
        s += f" للمراكز الصغيرة · {solo:,} ر.س سنوياً للأخصائي المستقل"
    return s


# ------------------------------------------------------------------ الحساب
def plan_of(center):
    return PLANS.get(getattr(center, "preview_plan", None) or getattr(center, "plan", None) or "trial", PLANS["trial"])


def center_features(center):
    """ميزات المركز = ميزات باقته مع أي استثناءات يضيفها أو يحجبها مدير المنصة.
    في «معاينة الباقة» تُعرض ميزات الباقة المعاينة فقط بلا استثناءات."""
    if center is None:
        return set()
    feats = set(plan_of(center)["features"])
    if getattr(center, "preview_plan", None):
        return feats
    for k, v in (center.features_override or {}).items():
        if k in FEATURES:
            (feats.add if v else feats.discard)(k)
    return feats


def has_feature(center, key):
    return key in center_features(center)


# ميزات «المحترف» التي تظهر مقفلة في الباقة الأساسية: يرى المستخدم عنوانها وبدايتها فقط مع زر مقارنة الباقات.
# الشبكة المهنية مستثناة لأنها مغلقة حالياً
UPSELL = _PRO - _FREE - {"network_hire"}

# بداية وصف كل ميزة مقفلة، تظهر تحت عنوانها
FEATURE_TEASERS = {
    "charts": "رسم بياني لكل هدف وسلوك يتحدّث مع كل جلسة، بخطوط المراحل والإتقان، لتعرف فوراً هل الطفل يتقدم",
    "assessment": "تقييم المهارات وبنك أهداف جاهز تختار منه وتبني الخطة الفردية في دقائق",
    "task_analysis": "تقسيم المهارة إلى خطوات متسلسلة وتسجيل كل خطوة على حدة",
    "session_tools": "لوحة التعزيز الرمزي ولوحة أولاً/ثم ولوحة التواصل داخل الجلسة",
    "ioa": "قياس اتفاق ملاحظَين على نفس الجلسة للتحقق من دقة البيانات",
    "reports": "تقرير شهري لكل طفل يُبنى من بيانات الجلسات، ويُعتمد ويُرسل لولي الأمر",
    "family_report": "تقرير مبسّط للأسرة يشرح تقدم طفلها بلغة واضحة",
    "parent_portal": "بوابة لولي الأمر يتابع فيها تقدم طفله وتقاريره ويتواصل مع الفريق",
    "export": "تنزيل بيانات الطفل وأهدافه وجلساته في ملف Excel",
    "team": "فريق بأكثر من حساب: أخصائيون ومشرف يعملون على نفس الملفات",
    "approvals": "يرفع الأخصائي الخطط والتقارير، فيراجعها المشرف ويعتمدها قبل وصولها للأسرة",
    "maintenance": "جدولة اختبارات الاحتفاظ والتعميم للأهداف المتقنة حتى لا تُنسى",
    "competency": "تقييم كفاءة الأخصائيين في المهارات العملية ومتابعة تطورهم",
    "session_notes": "ملاحظة الجلسة تُكتب تلقائياً من البيانات المسجلة، وتراجعها ثم تعتمدها",
    "decision_rules": "اقتراحات مبنية على البيانات: متى تنقل الهدف للمرحلة التالية ومتى تعدّل الإجراء",
    "integrity": "ملاحظة سلامة تطبيق الإجراءات مع تغذية راجعة مكتوبة للأخصائي",
    "supervision": "سجل جلسات الإشراف ونسبتها من ساعات الخدمة لكل أخصائي",
    "bst": "تدريب الفريق بالتعليمات والنمذجة والتمرين والتغذية الراجعة حتى الإتقان",
    "recognition": "لوحة شكر وتقدير بين أفراد الفريق تعزّز الأداء المتميز",
    "evidence_full": "الدليل العلمي المفصّل لكل أداة مع المراجع",
    "progress_report": "تقرير شامل بتاريخ اليوم لكل أهداف الطفل ورسومها، جاهز للطباعة والاجتماعات",
}


def is_locked(center, key):
    """ميزة من «المحترف» غير مفعّلة في باقة المركز: تُعرض مقفلة بدل إخفائها."""
    return center is not None and key in UPSELL and not has_feature(center, key)


def _plan_children(center):
    plan = plan_of(center)
    return (plan.get("children_by_type") or {}).get(getattr(center, "account_type", ""), plan["children"])


def limit_children(center):
    if getattr(center, "preview_plan", None):
        return _plan_children(center)
    return center.max_children if center.max_children is not None else _plan_children(center)


def limit_staff(center):
    if center.max_staff is not None and not getattr(center, "preview_plan", None):
        return center.max_staff
    if not has_feature(center, "team"):
        return 1
    plan = plan_of(center)
    return (plan.get("staff_by_type") or {}).get(getattr(center, "account_type", ""), plan["staff"])


def role_perms(center, role):
    """صلاحيات الدور في هذا المركز: الافتراضي، ثم تخصيص المركز إن كانت باقته تسمح."""
    perms = set(ROLE_DEFAULTS.get(role, set()))
    if center is not None and role in EDITABLE_ROLES and has_feature(center, "custom_roles"):
        custom = (center.role_perms or {}).get(role)
        if isinstance(custom, list):
            perms = {p for p in custom if p in ALL and p not in ADMIN_ONLY}
    return perms


def user_perms(user, center):
    if not user.is_authenticated:
        return set()
    if user.is_platform:
        return set(ALL)
    perms = role_perms(center, user.role)
    if getattr(user, "all_children", False) and user.role != "parent":
        perms = perms | {"children_view_all"}  # منحت عند الدعوة أو من تعديل المستخدم
    # صلاحية الاعتماد لكل مستخدم بقرار مدير المركز؛ مدير المركز نفسه يعتمد دائماً
    ap = getattr(user, "approver", None)
    if user.role in ("supervisor", "therapist") and ap is not None:
        perms = (perms | {"approve"}) if ap else (perms - {"approve"})
    return perms


def can(request, perm):
    if not hasattr(request, "_perms"):
        request._perms = user_perms(request.user, request.center)
    return perm in request._perms


def can_approve(request):
    """مع ميزة الاعتماد: يحتاج صلاحية «اعتماد». بدونها (الأخصائي المستقل): من يعدّ التقرير يعتمده."""
    if has_feature(request.center, "approvals"):
        return can(request, "approve")
    return can(request, "reports_edit") or can(request, "bip_edit")


def required_plan_for(feature):
    """أرخص باقة تحتوي الميزة، لعرض «متاح في باقة كذا»."""
    for k, p in PLANS.items():
        if k not in TRIAL_PLANS and feature in p["features"]:
            return p["name"]
    return None


class Gate:
    """يُمرَّر للقوالب: {% if can.approve %} و {% if feat.behavior %}."""

    def __init__(self, fn):
        self._fn = fn

    def __getattr__(self, key):
        if key.startswith("_"):
            raise AttributeError(key)
        return self._fn(key)
