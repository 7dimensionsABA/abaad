"""الصلاحيات بطبقتين:

1. الدور: ماذا يستطيع المستخدم أن يفعل (قابلة للتخصيص لكل مركز في الباقات التي تسمح بذلك).
2. الباقة: ما الميزات المتاحة للمركز، وحدود عدد الأطفال والحسابات.

أي عملية تحتاج الاثنين معاً: أن تكون الميزة ضمن باقة المركز، وأن يملك دور المستخدم الصلاحية.
"""
from collections import OrderedDict

# ------------------------------------------------------------------ صلاحيات الأدوار
PERMS = OrderedDict([
    # (المفتاح): (الاسم، المجموعة)
    ("children_view_all", ("رؤية كل أطفال المركز (وليس المسندين له فقط)", "الأطفال")),
    ("children_manage", ("إضافة الأطفال وتعديل بياناتهم", "الأطفال")),
    ("sessions_record", ("تسجيل الجلسات وبيانات السلوك", "التسجيل")),
    ("assessment_edit", ("إجراء التقييم", "التسجيل")),
    ("goals_manage", ("إضافة الأهداف والخطة الفردية وتغيير المراحل", "الخطط")),
    ("goals_delete", ("حذف الأهداف", "الخطط")),
    ("bip_edit", ("إعداد خطط خفض المشاكل السلوكية", "الخطط")),
    ("reports_edit", ("إعداد التقارير الشهرية", "التقارير")),
    ("approve", ("اعتماد الخطط والتقارير", "التقارير")),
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
])

_BASIC = {"live_session", "behavior", "reports", "parent_portal", "export"}
_CENTER = _BASIC | {"team", "approvals", "center_dashboard", "audit"}
_PRO = _CENTER | {"custom_roles", "migration", "priority_support"}

PLANS = OrderedDict([
    # المفتاح: الاسم، الميزات، حد الأطفال، حد الحسابات (None = بلا حد)، السعر الشهري
    ("trial", {"name": "تجريبي (14 يوماً)", "features": _PRO, "children": 10, "staff": 5, "price": 0}),
    ("individual", {"name": "الأخصائي المستقل", "features": _BASIC, "children": 12, "staff": 1, "price": 99}),
    ("center", {"name": "المركز", "features": _CENTER, "children": 40, "staff": None, "price": 690}),
    ("pro", {"name": "المركز الاحترافي", "features": _PRO, "children": 100, "staff": None, "price": 1390}),
    ("enterprise", {"name": "المؤسسات والفروع", "features": _PRO | {"multi_branch"}, "children": None, "staff": None, "price": None}),
])
PLAN_CHOICES = [(k, v["name"]) for k, v in PLANS.items()]


# ------------------------------------------------------------------ الحساب
def plan_of(center):
    return PLANS.get(getattr(center, "plan", None) or "trial", PLANS["trial"])


def center_features(center):
    """ميزات المركز = ميزات باقته مع أي استثناءات يضيفها أو يحجبها مدير المنصة."""
    if center is None:
        return set()
    feats = set(plan_of(center)["features"])
    for k, v in (center.features_override or {}).items():
        if k in FEATURES:
            (feats.add if v else feats.discard)(k)
    return feats


def has_feature(center, key):
    return key in center_features(center)


def limit_children(center):
    return center.max_children if center.max_children is not None else plan_of(center)["children"]


def limit_staff(center):
    if center.max_staff is not None:
        return center.max_staff
    if not has_feature(center, "team"):
        return 1
    return plan_of(center)["staff"]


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
    return role_perms(center, user.role)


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
        if k != "trial" and feature in p["features"]:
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
