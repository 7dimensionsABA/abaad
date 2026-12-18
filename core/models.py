"""نماذج بيانات منصة أبعاد.

كل سجل يتبع مركزاً (Center) حتى تبقى بيانات كل مركز منفصلة عن غيره.
"""
from datetime import date

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

from .permissions import ACCOUNT_TYPES, PLAN_CHOICES, TRIAL_PLANS

PHASES = [("baseline", "خط الأساس"), ("training", "التدريب"), ("maintenance", "المحافظة")]
MEASURES = [("freq", "التكرار"), ("dur", "المدة"), ("lat", "الكمون"), ("int", "الفواصل الجزئية"), ("wint", "الفواصل الكلية"),
            ("mts", "العيّنة اللحظية"), ("abc", "ABC")]
# طرق القياس المبنية على الفواصل: القيمة = نسبة الفواصل التي سُجل فيها السلوك
INTERVAL_MEASURES = ("int", "wint", "mts")
GOAL_KINDS = [("dtt", "محاولات منفصلة (نسبة الدقة)"), ("ta", "تحليل مهمة"), ("assist", "مستوى المساعدة"),
              ("num", "قياس رقمي (زمن، مسافة، تكرار، درجات)")]
DISCIPLINES = [("aba", "تحليل السلوك التطبيقي"), ("slp", "التخاطب والنطق"), ("ot", "العلاج الوظيفي"), ("pt", "العلاج الطبيعي"),
               ("edu", "التربية الخاصة")]
UNITS = [("sec", "ثانية"), ("min", "دقيقة"), ("m", "متر"), ("cm", "سم"), ("rep", "تكرار"), ("deg", "درجة"), ("count", "مرة"),
         ("pts", "نقطة")]
DIRECTIONS = [("up", "الأعلى أفضل"), ("down", "الأقل أفضل")]
# سلّم مستوى المساعدة: 5 = مستقل تماماً، 0 = مساعدة كاملة أو لم ينفذ
ASSIST_LEVELS = [(5, "مستقل"), (4, "إشراف أو تلميح لفظي"), (3, "مساعدة خفيفة (≈25%)"), (2, "مساعدة متوسطة (≈50%)"),
                 (1, "مساعدة كبيرة (≈75%)"), (0, "مساعدة كاملة / لم ينفذ")]
SPEECH_LEVELS = [("sound", "صوت منفرد"), ("syllable", "مقطع"), ("word", "كلمة"), ("phrase", "عبارة"), ("sentence", "جملة"),
                 ("reading", "قراءة"), ("conv", "حديث تلقائي")]
CHAINING = [("total", "تسلسل كلي"), ("forward", "تسلسل أمامي"), ("backward", "تسلسل خلفي")]
IOA_KINDS = [("trial", "محاولة بمحاولة"), ("interval", "فاصل بفاصل"), ("total", "العدد الكلي"), ("duration", "المدة")]
BEHAVIOR_PHASES = [("baseline", "قبل التدخل"), ("intervention", "بعد التدخل")]
FUNCTIONS = [("att", "الانتباه"), ("esc", "الهروب/التجنب"), ("tan", "الحصول على شيء ملموس"), ("sen", "حسي/آلي")]


STAFF_ROLES = ("center_admin", "supervisor", "therapist")


def ref_code(center, kind, seq, width):
    p = getattr(center, "prefix", None)
    return f"{p + '-' if p else ''}{kind}-{seq:0{width}d}"


def next_seq(model, **flt):
    return (model.objects.filter(**flt).aggregate(m=models.Max("seq"))["m"] or 0) + 1


class Center(models.Model):
    name = models.CharField("اسم المركز", max_length=200)
    country = models.CharField("الدولة", max_length=2, default="SA")
    city = models.CharField("المدينة", max_length=100, blank=True)
    phones = models.CharField("رقم التواصل", max_length=200, blank=True, help_text="بدون مفتاح الدولة، مثل 5XXXXXXXX")
    phone2 = models.CharField("رقم تواصل إضافي", max_length=40, blank=True, help_text="بدون مفتاح الدولة")
    website = models.URLField("الموقع الإلكتروني", max_length=200, blank=True, help_text="اختياري، مثل https://www.example.com")
    rights_text = models.CharField("حقوق المنشأة", max_length=300, blank=True)
    logo = models.TextField("الشعار", blank=True, help_text="صورة الشعار (data URL) تظهر في رأس التقارير")
    plan = models.CharField("الباقة", max_length=12, choices=PLAN_CHOICES, default="trial")
    account_type = models.CharField("نوع الحساب", max_length=12, choices=ACCOUNT_TYPES, default="center",
                                    help_text="يحدد الباقات المعروضة له. الأخصائي المستقل لا تظهر له باقة المؤسسات.")
    max_children = models.PositiveIntegerField("حد الأطفال (استثناء)", null=True, blank=True, help_text="فارغ = حد الباقة")
    max_staff = models.PositiveIntegerField("حد الحسابات (استثناء)", null=True, blank=True, help_text="فارغ = حد الباقة. أولياء الأمور لا يُحسبون")
    features_override = models.JSONField("استثناءات الميزات", default=dict, blank=True, help_text='مثال: {"migration": true, "audit": false}')
    role_perms = models.JSONField("تخصيص صلاحيات الأدوار", default=dict, blank=True)
    subscription_ends = models.DateField("نهاية الاشتراك", null=True, blank=True)
    is_active = models.BooleanField("مفعّل", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    terms_url = models.URLField("رابط شروط وأحكام الخدمة", blank=True,
                                help_text="يظهر للأسرة عند الاعتذار عن موعد، ويُستند إليه في قرار احتساب الغياب.")
    reminder_hours = models.PositiveSmallIntegerField("التذكير قبل الموعد (ساعة)", default=24,
                                                      help_text="يُرسل للأسرة تذكير بالبريد قبل الموعد بهذه المدة. 0 = بلا تذكير.")
    daily_hour = models.PositiveSmallIntegerField("وقت ملخص الأخصائي اليومي", default=7,
                                                  help_text="الساعة التي يصل فيها لكل أخصائي جدول يومه بالبريد (0–23).")
    notice_hours = models.PositiveSmallIntegerField("مهلة الاعتذار حسب الشروط (ساعة)", default=24,
                                                    help_text="اعتذار الأسرة قبل الموعد بهذه المدة أو أكثر يُقترح «متوافقاً مع الشروط».")
    share_code = models.CharField("رمز المركز لأولياء الأمور", max_length=12, null=True, blank=True, unique=True)
    ai_enabled = models.BooleanField("تفعيل المساعد الذكي", default=False,
                                     help_text="يقترح صياغة الملاحظات والتقارير وأهدافاً من التقييم. لا يُرسل اسم الطفل ولا بيانات الأسرة، "
                                               "ولا يُحفظ شيء إلا بعد مراجعة الأخصائي.")
    prefix = models.CharField("رمز المركز", max_length=6, null=True, blank=True, unique=True,
                              help_text="حروف إنجليزية أو أرقام (2–6)، مثل 7D. تبدأ به رموز الأطفال (7D-C-0001) والموظفين (7D-S-001).")
    # الإحالات
    referral_code = models.CharField("رمز الإحالة", max_length=12, null=True, blank=True, unique=True, editable=False)
    referred_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="referrals",
                                    verbose_name="أحاله مركز")
    referral_rewarded_at = models.DateField("تاريخ مكافأة الإحالة", null=True, blank=True, editable=False)
    referral_credit_days = models.PositiveIntegerField("أيام مكافأة مؤجلة", default=0,
                                                       help_text="أيام مجانية من إحالات تُضاف عند أول اشتراك مدفوع")

    class Meta:
        verbose_name = "مركز"
        verbose_name_plural = "المراكز"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.referral_code:
            from .referrals import new_code
            self.referral_code = new_code()
        super().save(*args, **kwargs)

    def expire_trial_if_due(self):
        """التجربة المنتهية تعود إلى «انطلاقة» المجانية بدل إيقاف الحساب، وتبقى البيانات كما هي."""
        if self.plan in TRIAL_PLANS and self.subscription_ends and self.subscription_ends < date.today():
            self.plan, self.subscription_ends = "free", None
            self.save(update_fields=["plan", "subscription_ends"])
            return True
        return False

    @property
    def subscription_ok(self):
        return self.is_active and (self.subscription_ends is None or self.subscription_ends >= date.today())


class ReferralLead(models.Model):
    """طلب تجربة وصل عن طريق رابط إحالة مركز."""
    referrer = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="referral_leads", verbose_name="المركز المُحيل")
    center_name = models.CharField("اسم المركز", max_length=200)
    contact_name = models.CharField("اسم المسؤول", max_length=150)
    phone = models.CharField("رقم الجوال", max_length=40)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    city = models.CharField("المدينة", max_length=100, blank=True)
    children_count = models.PositiveIntegerField("عدد الأطفال تقريباً", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    converted_center = models.ForeignKey(Center, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                         verbose_name="المركز بعد التسجيل")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "طلب عبر إحالة"
        verbose_name_plural = "طلبات الإحالة"

    def __str__(self):
        return f"{self.center_name} ← {self.referrer}"


class PendingSignup(models.Model):
    """تسجيل ذاتي ينتظر تأكيد البريد. لا يُنشأ المركز ولا الحساب قبل التأكيد."""
    token = models.CharField(max_length=64, unique=True)
    center_name = models.CharField("اسم المركز", max_length=200)
    account_type = models.CharField("نوع الحساب", max_length=12, choices=ACCOUNT_TYPES, default="center")
    plan = models.CharField("الباقة التي يبدأ بها", max_length=12, choices=PLAN_CHOICES, default="trial")
    name = models.CharField("الاسم", max_length=150)
    email = models.EmailField("البريد الإلكتروني")
    phone = models.CharField("الجوال", max_length=30)
    country = models.CharField("الدولة", max_length=2, default="SA")
    city = models.CharField("المدينة", max_length=100, blank=True)
    password_hash = models.CharField(max_length=256)
    referrer = models.ForeignKey(Center, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تسجيل ينتظر التأكيد"
        verbose_name_plural = "تسجيلات تنتظر التأكيد"


class Branch(models.Model):
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="branches", verbose_name="المركز")
    name = models.CharField("اسم الفرع", max_length=150)
    city = models.CharField("المدينة", max_length=100, blank=True)

    class Meta:
        verbose_name = "فرع"
        verbose_name_plural = "الفروع"
        ordering = ["name"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    ROLES = [
        ("platform", "مدير المنصة"),
        ("center_admin", "مدير المركز"),
        ("supervisor", "مشرف"),
        ("therapist", "أخصائي"),
        ("parent", "ولي أمر"),
    ]
    center = models.ForeignKey(Center, null=True, blank=True, on_delete=models.CASCADE, related_name="users", verbose_name="المركز")
    role = models.CharField("الدور", max_length=20, choices=ROLES, default="therapist")
    display_name = models.CharField("الاسم الظاهر", max_length=150, blank=True)
    phone = models.CharField("الجوال", max_length=30, blank=True)
    calendar_key = models.CharField("مفتاح رابط التقويم", max_length=40, blank=True, editable=False,
                                    help_text="لرابط اشتراك ولي الأمر في مواعيد طفله من تقويم الجوال. تغييره يوقف الرابط القديم.")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="users", verbose_name="الفرع",
                               help_text="فارغ = كل الفروع")
    discipline = models.CharField("التخصص", max_length=5, choices=DISCIPLINES, blank=True,
                                  help_text="يحدد التخصص الافتراضي لأهدافه وبنك المهارات الذي يظهر له أولاً")
    all_children = models.BooleanField("يرى كل أطفال المركز", default=False,
                                       help_text="للأخصائي: بدونها يرى الأطفال المسندين إليه فقط. المشرف والمدير يريان الكل دائماً.")
    approver = models.BooleanField("صلاحية اعتماد التقارير والخطط", null=True, blank=True,
                                   help_text="يحددها مدير المركز. «حسب الدور»: المشرف يعتمد والأخصائي لا.")
    seq = models.PositiveIntegerField("تسلسل الموظف في المركز", null=True, blank=True, editable=False)
    guide_seen = models.DateField("آخر اطلاع على «ما الجديد»", null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "مستخدم"
        verbose_name_plural = "المستخدمون"

    def __str__(self):
        return self.name

    @property
    def name(self):
        return self.display_name or self.get_full_name() or self.username

    @property
    def is_platform(self):
        return self.is_superuser or self.role == "platform"

    @property
    def is_manager(self):
        return self.is_platform or self.role in ("center_admin", "supervisor")

    @property
    def can_approve(self):
        return self.is_manager

    @property
    def is_parent(self):
        return self.role == "parent"

    @property
    def ref(self):
        """رمز الموظف (أخصائي/مشرف/مدير): 7D-S-001."""
        return ref_code(self.center, "S", self.seq, 3) if self.seq and self.center_id else ""

    def save(self, *args, **kwargs):
        if self.seq is None and self.center_id and self.role in STAFF_ROLES:
            self.seq = next_seq(User, center_id=self.center_id)
        super().save(*args, **kwargs)


class Child(models.Model):
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="children", verbose_name="المركز")
    name = models.CharField("اسم الطفل", max_length=200)
    code = models.CharField("رقم الطفل", max_length=50, blank=True)
    birth_date = models.DateField("تاريخ الميلاد", null=True, blank=True)
    gender = models.CharField("الجنس", max_length=10, choices=[("m", "ذكر"), ("f", "أنثى")], blank=True)
    diagnosis = models.CharField("التشخيص", max_length=200, blank=True)
    school = models.CharField("المدرسة/الجهة", max_length=200, blank=True)
    guardian_name = models.CharField("اسم ولي الأمر", max_length=150, blank=True)
    guardian_phone = models.CharField("جوال ولي الأمر", max_length=30, blank=True)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="children", verbose_name="الفرع")
    notes = models.TextField("ملاحظات", blank=True)
    therapists = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="assigned_children", verbose_name="الأخصائيون")
    parents = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="parent_children", verbose_name="أولياء الأمور (حسابات)")
    is_active = models.BooleanField("نشط", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # النقل لمركز آخر: الملف القديم يبقى أرشيفاً للقراءة فقط في مركزه
    transferred_at = models.DateTimeField("تاريخ النقل", null=True, blank=True)
    transferred_to = models.ForeignKey(Center, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="نُقل إلى")
    seq = models.PositiveIntegerField("تسلسل الطفل في المركز", null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "طفل"
        verbose_name_plural = "الأطفال"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def ref(self):
        """رمز الطفل (الحالة): 7D-C-0142."""
        return ref_code(self.center, "C", self.seq, 4) if self.seq else ""

    def save(self, *args, **kwargs):
        if self.seq is None and self.center_id:
            self.seq = next_seq(Child, center_id=self.center_id)
        super().save(*args, **kwargs)

    @property
    def age(self):
        if not self.birth_date:
            return None
        t = date.today()
        return t.year - self.birth_date.year - ((t.month, t.day) < (self.birth_date.month, self.birth_date.day))

    @property
    def age_months(self):
        if not self.birth_date:
            return None
        t = date.today()
        return (t.year - self.birth_date.year) * 12 + t.month - self.birth_date.month - (t.day < self.birth_date.day)


class SkillDomain(models.Model):
    center = models.ForeignKey(Center, null=True, blank=True, on_delete=models.CASCADE, verbose_name="المركز (فارغ = عام لكل المراكز)")
    name = models.CharField("المجال", max_length=150)
    order = models.PositiveIntegerField("الترتيب", default=0)
    discipline = models.CharField("التخصص", max_length=5, choices=DISCIPLINES, default="aba")

    class Meta:
        verbose_name = "مجال مهارات"
        verbose_name_plural = "مجالات المهارات"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Skill(models.Model):
    domain = models.ForeignKey(SkillDomain, on_delete=models.CASCADE, related_name="skills", verbose_name="المجال")
    name = models.CharField("المهارة", max_length=300)
    order = models.PositiveIntegerField("الترتيب", default=0)
    age_min_months = models.PositiveSmallIntegerField("العمر النمائي من (شهر)", null=True, blank=True)
    age_max_months = models.PositiveSmallIntegerField("العمر النمائي إلى (شهر)", null=True, blank=True)
    kind = models.CharField("طريقة القياس المقترحة", max_length=6, choices=GOAL_KINDS, blank=True)
    unit = models.CharField("الوحدة", max_length=6, choices=UNITS, blank=True)
    direction = models.CharField("الاتجاه", max_length=4, choices=DIRECTIONS, blank=True)
    targets_hint = models.TextField("أهداف فرعية مقترحة", blank=True, help_text="كل هدف فرعي في سطر، مثل العناصر التي يسميها الطفل")

    @property
    def target_list(self):
        return [x.strip() for x in self.targets_hint.splitlines() if x.strip()]

    @property
    def age_label(self):
        """الفئة العمرية المقترحة: بالأشهر حتى سنتين، وبالسنوات بعدها."""
        lo, hi = self.age_min_months, self.age_max_months
        if lo is None or hi is None:
            return ""
        if hi <= 24:
            return f"{lo}–{hi} شهراً"
        f = lambda m: f"{m // 12}" if m % 12 == 0 else f"{m / 12:.1f}".rstrip("0").rstrip(".")
        return f"{f(lo)}–{f(hi)} سنوات" if lo >= 12 else f"{lo} شهراً–{f(hi)} سنوات"

    def below_age(self, months):
        """المهارة لفئة عمرية أقل من عمر الطفل: يجب تقييمها للتحقق من اكتمال الأساس النمائي."""
        return months is not None and self.age_max_months is not None and self.age_max_months <= months

    class Meta:
        verbose_name = "مهارة"
        verbose_name_plural = "المهارات"
        ordering = ["domain__order", "order", "id"]

    def __str__(self):
        return self.name


class Assessment(models.Model):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="assessments")
    date = models.DateField("تاريخ التقييم", default=date.today)
    assessor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    notes = models.TextField("ملاحظات", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class AssessmentItem(models.Model):
    STATUSES = [("known", "يعرف"), ("unknown", "لا يعرف"), ("na", "لم يتم التقييم")]
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="items")
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE)
    status = models.CharField(max_length=10, choices=STATUSES, default="na")

    class Meta:
        unique_together = [("assessment", "skill")]


class IEP(models.Model):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="ieps")
    start_date = models.DateField("تاريخ البداية", default=date.today)
    end_date = models.DateField("تاريخ النهاية", null=True, blank=True, help_text="اتركه فارغاً للخطة المفتوحة (العيادات والجلسات المنزلية)")
    notes = models.TextField("ملاحظات", blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date"]

    @property
    def mode_label(self):
        return "بتاريخ بداية ونهاية — مناسب للمدارس ومراكز الرعاية النهارية" if self.end_date else "مفتوحة بدون تاريخ نهاية — مناسبة للعيادات والجلسات المنزلية"


class Goal(models.Model):
    STATUSES = [("active", "نشط"), ("mastered", "متقن"), ("paused", "متوقف")]
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="goals")
    iep = models.ForeignKey(IEP, null=True, blank=True, on_delete=models.SET_NULL, related_name="goals")
    skill = models.ForeignKey(Skill, null=True, blank=True, on_delete=models.SET_NULL)
    title = models.CharField("نص الهدف", max_length=500)
    kind = models.CharField("نوع الهدف", max_length=6, choices=GOAL_KINDS, default="dtt")
    discipline = models.CharField("التخصص", max_length=5, choices=DISCIPLINES, default="aba")
    unit = models.CharField("الوحدة", max_length=6, choices=UNITS, blank=True)
    direction = models.CharField("الاتجاه", max_length=4, choices=DIRECTIONS, default="up")
    target_value = models.FloatField("القيمة المستهدفة", null=True, blank=True, help_text="للقياس الرقمي")
    assist_target = models.PositiveSmallIntegerField("المستوى المستهدف", default=5, help_text="لمستوى المساعدة: 5 = مستقل")
    speech_level = models.CharField("مستوى التدريب (التخاطب)", max_length=10, choices=SPEECH_LEVELS, blank=True)
    chaining = models.CharField("طريقة التسلسل", max_length=10, choices=CHAINING, default="total", blank=True)
    mastery_pct = models.PositiveIntegerField("نسبة الإتقان %", default=80)
    mastery_sessions = models.PositiveIntegerField("عدد الجلسات المتتالية", default=3)
    trials_planned = models.PositiveSmallIntegerField("عدد المحاولات في الجلسة", null=True, blank=True, default=10,
                                                      help_text="5 أو 10، أو فارغ = حسب الفرص الطبيعية في الجلسة")
    phase = models.CharField("المرحلة الحالية", max_length=12, choices=PHASES, default="baseline")
    status = models.CharField("الحالة", max_length=10, choices=STATUSES, default="active")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    mastered_at = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["status", "id"]

    def __str__(self):
        return self.title


class Target(models.Model):
    STATUSES = [("active", "قيد التدريب"), ("mastered", "متقن")]
    goal = models.ForeignKey(Goal, on_delete=models.CASCADE, related_name="targets")
    title = models.CharField("الهدف الفرعي/الخطوة", max_length=300)
    order = models.PositiveIntegerField(default=0)
    status = models.CharField("الحالة", max_length=10, choices=STATUSES, default="active")
    mastered_at = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class Session(models.Model):
    LOCATIONS = [("center", "المركز"), ("home", "المنزل"), ("school", "المدرسة"), ("online", "عن بعد")]
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="sessions")
    therapist = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    location = models.CharField(max_length=10, choices=LOCATIONS, default="center")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]


class SessionNote(models.Model):
    """ملاحظة الجلسة: مسودة تُكتب آلياً من بيانات الجلسة، يعدّلها الأخصائي ثم يعتمدها."""
    STATUSES = [("draft", "مسودة"), ("final", "معتمدة")]
    session = models.OneToOneField(Session, on_delete=models.CASCADE, related_name="note_doc")
    text = models.TextField("نص الملاحظة")
    status = models.CharField("الحالة", max_length=10, choices=STATUSES, default="draft")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    finalized_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    finalized_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class TrialRecord(models.Model):
    session = models.ForeignKey(Session, null=True, blank=True, on_delete=models.SET_NULL, related_name="trials")
    goal = models.ForeignKey(Goal, on_delete=models.CASCADE, related_name="trials")
    target = models.ForeignKey(Target, null=True, blank=True, on_delete=models.SET_NULL)
    phase = models.CharField(max_length=12, choices=PHASES)
    correct = models.PositiveIntegerField(default=0)
    incorrect = models.PositiveIntegerField(default=0)
    prompted_correct = models.PositiveIntegerField(default=0)
    prompted_incorrect = models.PositiveIntegerField(default=0)
    sequence = models.CharField(max_length=500, blank=True, help_text="تسلسل المحاولات مثل + - P+ P- أو مستويات المساعدة A5 A3 أو القيم")
    value = models.FloatField("القيمة", null=True, blank=True, help_text="للقياس الرقمي: أفضل قيمة في الجلسة")
    level = models.CharField("مستوى التدريب", max_length=10, choices=SPEECH_LEVELS, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["recorded_at"]

    @property
    def total(self):
        return self.correct + self.incorrect + self.prompted_correct + self.prompted_incorrect

    @property
    def pct(self):
        """نسبة الاستجابة المستقلة الصحيحة. في القياس الرقمي: نسبة الوصول للقيمة المستهدفة (حتى 100%)."""
        if self.value is not None:
            return value_pct(self.value, self.goal.target_value, self.goal.direction)
        return round(self.correct * 100 / self.total, 1) if self.total else 0


def value_pct(value, target, direction):
    """نسبة تحقيق القيمة المستهدفة في القياس الرقمي، من 0 إلى 100."""
    if value is None or not target:
        return 0
    if direction == "down":
        return 100.0 if value <= target else round(max(0.0, target * 100 / value), 1) if value > 0 else 100.0
    return round(min(100.0, max(0.0, value * 100 / target)), 1)


class BehaviorRecord(models.Model):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="behavior_records")
    behavior = models.CharField("السلوك", max_length=200)
    measure = models.CharField("نوع التسجيل", max_length=5, choices=MEASURES)
    phase = models.CharField("المرحلة", max_length=12, choices=BEHAVIOR_PHASES, default="baseline")
    value = models.FloatField("القيمة", default=0, help_text="التكرار: عدد المرات / المدة: دقائق / الكمون: متوسط الثواني / الفواصل والعيّنة: نسبة % / ABC: 1")
    observation_minutes = models.FloatField("زمن الملاحظة (دقيقة)", default=0)
    intervals_total = models.PositiveIntegerField(default=0)
    intervals_yes = models.PositiveIntegerField(default=0)
    antecedent = models.CharField("ما قبل السلوك", max_length=300, blank=True)
    consequence = models.CharField("ما بعد السلوك", max_length=300, blank=True)
    setting = models.CharField("الموقف/المكان", max_length=200, blank=True)
    notes = models.TextField("ملاحظات", blank=True)
    session = models.ForeignKey(Session, null=True, blank=True, on_delete=models.SET_NULL)
    severity = models.PositiveSmallIntegerField("الشدة", null=True, blank=True, help_text="من 1 (خفيفة) إلى 5 (شديدة جداً)")
    injury = models.BooleanField("حدثت إصابة", default=False)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-recorded_at"]


class BehaviorPlan(models.Model):
    STATUSES = [("draft", "مسودة"), ("approved", "معتمدة")]
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="behavior_plans")
    behavior = models.CharField("السلوك المستهدف", max_length=200)
    definition = models.TextField("التعريف الإجرائي", blank=True)
    examples = models.TextField("أمثلة / ليست أمثلة", blank=True)
    measure = models.CharField("طريقة القياس", max_length=5, choices=MEASURES, default="freq")
    intervention_start = models.DateField("تاريخ بدء التدخل", null=True, blank=True)
    baseline_summary = models.TextField("ملخص خط الأساس", blank=True)
    functions = models.CharField("الوظيفة", max_length=50, blank=True, help_text="قائمة مفصولة بفواصل")
    fba_summary = models.TextField("ملخص التقييم الوظيفي", blank=True)
    goal_text = models.TextField("الهدف السلوكي", blank=True)
    goal_value = models.FloatField("القيمة المستهدفة", null=True, blank=True)
    goal_date = models.DateField("بحلول تاريخ", null=True, blank=True)
    antecedent_strategies = models.TextField("الاستراتيجيات الوقائية", blank=True)
    replacement_behavior = models.TextField("السلوك البديل وطريقة تعليمه", blank=True)
    replacement_name = models.CharField("السلوك البديل الذي يُقاس", max_length=200, blank=True,
                                        help_text="اسم قصير مثل «طلب استراحة». سجّل تكراره في تبويب السلوك ليظهر مع السلوك المشكل على الرسم البياني.")
    consequence_strategies = models.TextField("استراتيجيات العواقب", blank=True)
    reinforcers = models.TextField("المعززات وجدول التعزيز", blank=True)
    crisis_plan = models.TextField("خطة الأزمات والسلامة", blank=True)
    team = models.TextField("فريق التنفيذ والمسؤوليات", blank=True)
    review_date = models.DateField("تاريخ المراجعة", null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="draft")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-updated_at"]

    @property
    def function_list(self):
        return [f for f in self.functions.split(",") if f]


class PlanEvent(models.Model):
    """تغيير مرحلة (تعديل التدخل، المحافظة، التعميم...) أو حدث مؤثر (دواء، مرض، إجازة) يظهر على رسم الخطة."""
    KINDS = [("phase", "تغيير مرحلة"), ("event", "حدث مؤثر")]
    plan = models.ForeignKey(BehaviorPlan, on_delete=models.CASCADE, related_name="events")
    date = models.DateField("التاريخ")
    kind = models.CharField("النوع", max_length=10, choices=KINDS, default="phase")
    label = models.CharField("العنوان", max_length=120)
    notes = models.CharField("تفاصيل", max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "pk"]


class FidelityCheck(models.Model):
    """تحقق من تطبيق الخطة: هل طُبّق كل إجراء فيها؟"""
    plan = models.ForeignKey(BehaviorPlan, on_delete=models.CASCADE, related_name="fidelity_checks")
    date = models.DateField("التاريخ", default=timezone.localdate)
    observed = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                 verbose_name="المُطبِّق")
    items = models.JSONField(default=list, help_text="[{label, v: 1 طُبّق / 0 لم يُطبَّق / null لا ينطبق}]")
    pct = models.FloatField(null=True, blank=True)
    notes = models.CharField("ملاحظات", max_length=500, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-pk"]


class FunctionQuestionnaire(models.Model):
    """استبيان وظيفي قصير يملؤه من يعرف الطفل جيداً."""
    plan = models.ForeignKey(BehaviorPlan, on_delete=models.CASCADE, related_name="questionnaires")
    respondent = models.CharField("من أجاب", max_length=120)
    answers = models.JSONField(default=dict)
    scores = models.JSONField(default=dict)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class MonthlyReport(models.Model):
    STATUSES = [("draft", "مسودة"), ("approved", "معتمد")]
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="monthly_reports")
    month = models.DateField("الشهر")
    content = models.TextField("نص التقرير")
    status = models.CharField(max_length=10, choices=STATUSES, default="draft")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("child", "month")]
        ordering = ["-month"]


class ChildNote(models.Model):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="child_notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    text = models.TextField("التوصية / الملاحظة")
    visible_to_parent = models.BooleanField("تظهر لولي الأمر", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class AuditLog(models.Model):
    center = models.ForeignKey(Center, null=True, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=50)
    target = models.CharField(max_length=200, blank=True)
    detail = models.TextField(blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at"]
        verbose_name = "سجل عملية"
        verbose_name_plural = "سجل العمليات"


class IOARecord(models.Model):
    """اتفاق المراقبين: مراقب ثانٍ يسجل نفس الجلسة، وتُحسب نسبة الاتفاق."""
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="ioa_records")
    kind = models.CharField("طريقة الحساب", max_length=10, choices=IOA_KINDS, default="trial")
    goal = models.ForeignKey(Goal, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="الهدف")
    behavior = models.CharField("السلوك", max_length=200, blank=True)
    date = models.DateField("التاريخ", default=date.today)
    primary_observer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    secondary_observer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    secondary_name = models.CharField("اسم المراقب الثاني (من خارج النظام)", max_length=150, blank=True)
    primary_data = models.CharField(max_length=1000, blank=True)
    secondary_data = models.CharField(max_length=1000, blank=True)
    primary_value = models.FloatField(null=True, blank=True)
    secondary_value = models.FloatField(null=True, blank=True)
    agreement = models.FloatField("نسبة الاتفاق %", default=0)
    notes = models.TextField("ملاحظات", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    @property
    def subject(self):
        return self.goal.title if self.goal_id and self.goal else self.behavior

    @property
    def secondary_label(self):
        return self.secondary_observer.name if self.secondary_observer_id and self.secondary_observer else self.secondary_name


class ParentInvite(models.Model):
    """دعوة ولي أمر لمتابعة طفل. الرمز يُحفظ مشفّراً (sha256) ويُولّد من جديد مع كل إرسال."""
    RELATIONS = [("father", "الأب"), ("mother", "الأم"), ("guardian", "ولي أمر آخر")]
    STATUSES = [("pending", "بانتظار التفعيل"), ("accepted", "مفعّل"), ("revoked", "ملغاة")]
    VIA = [("whatsapp", "واتساب"), ("email", "البريد"), ("link", "رابط")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="parent_invites")
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="parent_invites")
    name = models.CharField("الاسم", max_length=150)
    phone = models.CharField("الجوال", max_length=20, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    relation = models.CharField("الصفة", max_length=10, choices=RELATIONS, default="guardian")
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending")
    expires_at = models.DateTimeField(null=True, blank=True)
    sent_via = models.CharField(max_length=10, choices=VIA, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]

    @property
    def state(self):
        if self.status != "pending":
            return self.status
        if not self.sent_at:
            return "unsent"
        if self.expires_at and self.expires_at <= timezone.now():
            return "expired"
        return "pending"

    @property
    def state_label(self):
        return {"unsent": "لم تُرسل", "pending": "بانتظار التفعيل", "expired": "انتهت صلاحيتها",
                "accepted": "مفعّل", "revoked": "ملغاة"}[self.state]


class StaffInvite(models.Model):
    """دعوة أخصائي أو مشرف للانضمام لفريق المركز. الرمز يُحفظ مشفّراً ويُولّد من جديد مع كل إرسال."""
    ROLES = [("therapist", "أخصائي"), ("supervisor", "مشرف")]
    STATUSES = [("pending", "بانتظار القبول"), ("accepted", "مقبولة"), ("revoked", "ملغاة")]
    VIA = [("whatsapp", "واتساب"), ("email", "البريد"), ("link", "رابط")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="staff_invites")
    name = models.CharField("الاسم", max_length=150)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    phone = models.CharField("الجوال", max_length=20, blank=True)
    role = models.CharField("الدور", max_length=20, choices=ROLES, default="therapist")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="الفرع")
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending")
    expires_at = models.DateTimeField(null=True, blank=True)
    sent_via = models.CharField(max_length=10, choices=VIA, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # نطاق الأطفال للأخصائي: كل أطفال المركز، أو أطفال محددون يُسند إليهم عند قبول الدعوة
    all_children = models.BooleanField(default=False)
    children = models.ManyToManyField("Child", blank=True, related_name="+")
    approver = models.BooleanField(null=True, blank=True)  # للمشرف: يعتمد أم لا، بقرار مدير المركز

    class Meta:
        ordering = ["-created_at"]

    @property
    def state(self):
        if self.status != "pending":
            return self.status
        if not self.sent_at:
            return "unsent"
        if self.expires_at and self.expires_at <= timezone.now():
            return "expired"
        return "pending"

    @property
    def state_label(self):
        return {"unsent": "لم تُرسل", "pending": "بانتظار القبول", "expired": "انتهت صلاحيتها",
                "accepted": "مقبولة", "revoked": "ملغاة"}[self.state]


class ParentConsent(models.Model):
    """موافقة ولي الأمر على معالجة بيانات طفله، مع نسخة النص الذي وافق عليه."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="consents")
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="consents")
    version = models.CharField(max_length=10)
    text = models.TextField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    accepted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-accepted_at"]


PREF_METHODS = [("paired", "العرض الزوجي"), ("mswo", "العرض المتعدد بدون إرجاع (MSWO)"), ("brief", "MSWO المختصر"),
                ("free", "العمل الحر"), ("single", "العرض المفرد"), ("pr", "تقييم المعزز (نسبة متصاعدة)"),
                ("raisd", "مقابلة ولي الأمر")]
PREF_CATEGORIES = [("", "—"), ("edible", "أطعمة ومشروبات"), ("leisure", "ألعاب وأشياء"), ("activity", "أنشطة وأماكن"), ("mixed", "مختلطة")]


class PreferenceAssessment(models.Model):
    """تقييم التفضيلات بطرق متعددة. العرض الزوجي يستخدم trials، وباقي الطرق تحفظ بياناتها في data."""
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="preference_assessments")
    method = models.CharField("الطريقة", max_length=10, choices=PREF_METHODS, default="paired")
    category = models.CharField("فئة المثيرات", max_length=10, choices=PREF_CATEGORIES, blank=True)
    data = models.JSONField("بيانات الطريقة", default=dict, blank=True)
    date = models.DateField("التاريخ", default=date.today)
    items = models.JSONField("العناصر", default=list, help_text='[{"name": "فقاعات", "img": "data:image/jpeg;base64,..."}]')
    trials = models.JSONField("المحاولات", default=list, help_text="[[رقم العنصر الأيمن, رقم العنصر الأيسر, رقم المختار أو null]]")
    notes = models.TextField("ملاحظات", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class CommBoard(models.Model):
    """لوحة تواصل خاصة بكل طفل (للأطفال غير الناطقين)."""
    child = models.OneToOneField(Child, on_delete=models.CASCADE, related_name="comm_board")
    cols = models.PositiveSmallIntegerField("عدد الأعمدة", default=3)
    updated_at = models.DateTimeField(auto_now=True)


class CommCard(models.Model):
    """بطاقة: صورة + كلمة + صوت مسجّل اختياري. التصنيف يحدد اللون (مفتاح Fitzgerald)."""
    CATEGORIES = [("person", "أشخاص"), ("action", "أفعال"), ("thing", "أشياء"), ("describe", "صفات ومشاعر"),
                  ("social", "كلمات اجتماعية"), ("other", "أخرى")]
    board = models.ForeignKey(CommBoard, on_delete=models.CASCADE, related_name="cards")
    label = models.CharField("الكلمة", max_length=60)
    category = models.CharField("التصنيف", max_length=10, choices=CATEGORIES, default="thing")
    image = models.TextField("الصورة", blank=True, help_text="data URL مصغّرة")
    audio = models.TextField("الصوت المسجّل", blank=True, help_text="data URL")
    order = models.PositiveIntegerField(default=0)
    hidden = models.BooleanField("مخفية", default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]


class CommEvent(models.Model):
    """ضغطة الطفل على بطاقة أثناء الجلسة: مستقلة أو بتلقين."""
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="comm_events")
    session = models.ForeignKey(Session, null=True, blank=True, on_delete=models.SET_NULL, related_name="comm_events")
    card = models.ForeignKey(CommCard, null=True, blank=True, on_delete=models.SET_NULL, related_name="events")
    label = models.CharField(max_length=60)
    independent = models.BooleanField(default=True)
    at = models.DateTimeField(default=timezone.now)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["at"]


YESNO = [("", "غير معروف"), ("yes", "نعم"), ("no", "لا")]


class DevelopmentalHistory(models.Model):
    """السجل النمائي للطفل: الحمل والولادة، المحطات النمائية (بالأشهر)، الصحة، والأسرة."""
    child = models.OneToOneField(Child, on_delete=models.CASCADE, related_name="dev_history")
    # الحمل والولادة
    gestation_weeks = models.PositiveSmallIntegerField("مدة الحمل (أسابيع)", null=True, blank=True)
    birth_type = models.CharField("نوع الولادة", max_length=20, blank=True,
                                  choices=[("", "—"), ("natural", "طبيعية"), ("cesarean", "قيصرية"), ("assisted", "متعسرة/مساعدة")])
    birth_weight_kg = models.DecimalField("وزن الولادة (كغ)", max_digits=3, decimal_places=2, null=True, blank=True)
    nicu = models.CharField("دخول العناية المركزة لحديثي الولادة", max_length=3, choices=YESNO, blank=True)
    pregnancy_notes = models.TextField("مضاعفات الحمل أو الولادة", blank=True)
    # المحطات النمائية: العمر بالأشهر عند ظهورها
    m_sat = models.PositiveSmallIntegerField("جلس دون مساندة (شهر)", null=True, blank=True)
    m_walked = models.PositiveSmallIntegerField("مشى وحده (شهر)", null=True, blank=True)
    m_pointed = models.PositiveSmallIntegerField("أشار ليطلب أو يُري (شهر)", null=True, blank=True)
    m_first_word = models.PositiveSmallIntegerField("أول كلمة ذات معنى (شهر)", null=True, blank=True)
    m_two_words = models.PositiveSmallIntegerField("جملة من كلمتين (شهر)", null=True, blank=True)
    m_toilet = models.PositiveSmallIntegerField("استخدام الحمام نهاراً (شهر)", null=True, blank=True)
    regression = models.CharField("فقد مهارات اكتسبها سابقاً (تراجع)", max_length=3, choices=YESNO, blank=True)
    regression_notes = models.TextField("تفاصيل التراجع (العمر والمهارات)", blank=True)
    first_concern_months = models.PositiveSmallIntegerField("عمر ملاحظة القلق لأول مرة (شهر)", null=True, blank=True)
    first_concern_by = models.CharField("من لاحظ القلق", max_length=100, blank=True)
    # الصحة
    hearing_test = models.CharField("نتيجة فحص السمع", max_length=10, blank=True,
                                    choices=[("", "لم يُجرَ / غير معروف"), ("normal", "طبيعي"), ("concern", "يوجد ضعف/ملاحظة")])
    hearing_test_date = models.DateField("تاريخ فحص السمع", null=True, blank=True)
    vision_test = models.CharField("نتيجة فحص النظر", max_length=10, blank=True,
                                   choices=[("", "لم يُجرَ / غير معروف"), ("normal", "طبيعي"), ("concern", "يوجد ضعف/ملاحظة")])
    vision_test_date = models.DateField("تاريخ فحص النظر", null=True, blank=True)
    seizures = models.CharField("نوبات تشنج", max_length=3, choices=YESNO, blank=True)
    sleep_notes = models.TextField("النوم", blank=True)
    feeding_notes = models.TextField("الأكل والتغذية والجهاز الهضمي", blank=True)
    medical_notes = models.TextField("حالات صحية وأدوية حالية", blank=True)
    # الأسرة واللغة
    home_languages = models.CharField("لغات البيت", max_length=100, blank=True)
    family_history = models.TextField("تاريخ عائلي لاضطرابات نمائية", blank=True)
    notes = models.TextField("ملاحظات أخرى", blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class Diagnosis(models.Model):
    NAMES = [("asd", "اضطراب طيف التوحد"), ("adhd", "اضطراب فرط الحركة وتشتت الانتباه"), ("gdd", "تأخر نمائي شامل"),
             ("id", "إعاقة ذهنية"), ("language", "اضطراب لغة/نطق"), ("down", "متلازمة داون"), ("cp", "شلل دماغي"),
             ("hearing", "ضعف سمع"), ("other", "أخرى")]
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="diagnoses")
    name = models.CharField("التشخيص", max_length=10, choices=NAMES)
    other_name = models.CharField("التشخيص (إن كان «أخرى»)", max_length=150, blank=True)
    date = models.DateField("تاريخ التشخيص", null=True, blank=True)
    level = models.CharField("المستوى/الشدة", max_length=60, blank=True, help_text="مثال: المستوى 2 حسب DSM-5")
    source = models.CharField("المصدر", max_length=10, blank=True, choices=[("", "المركز"), ("family", "الأسرة")])
    diagnosed_by = models.CharField("المشخِّص (التخصص)", max_length=120, blank=True,
                                    help_text="طبيب أطفال نمائي، طبيب نفسي، أخصائي نفسي، طبيب أعصاب…")
    facility = models.CharField("الجهة", max_length=150, blank=True)
    tools = models.CharField("أدوات التشخيص", max_length=150, blank=True, help_text="مثال: ADOS-2، ADI-R، CARS-2، معايير DSM-5")
    notes = models.TextField("ملاحظات", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["date", "id"]

    @property
    def label(self):
        return self.other_name if self.name == "other" and self.other_name else self.get_name_display()


class ServiceRecord(models.Model):
    """الخدمات التأهيلية والتعليمية السابقة والحالية. بدون تاريخ انتهاء = خدمة حالية."""
    TYPES = [("aba", "تحليل السلوك التطبيقي (ABA)"), ("speech", "علاج النطق واللغة"), ("ot", "العلاج الوظيفي"),
             ("pt", "العلاج الطبيعي"), ("early", "تدخل مبكر"), ("special_ed", "تعليم خاص / مركز"), ("inclusion", "دمج في مدرسة عامة"),
             ("school", "مدرسة / روضة"), ("psych", "خدمات نفسية / إرشاد أسري"), ("feeding", "علاج تغذية / أكل"), ("other", "أخرى")]
    SETTINGS = [("center", "مركز"), ("home", "المنزل"), ("school", "مدرسة"), ("hospital", "مستشفى/عيادة"), ("online", "عن بعد")]
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="services")
    kind = models.CharField("نوع الخدمة", max_length=12, choices=TYPES)
    provider = models.CharField("الجهة المقدّمة", max_length=150, blank=True)
    setting = models.CharField("مكان التقديم", max_length=10, choices=SETTINGS, blank=True)
    start_date = models.DateField("تاريخ البدء", null=True, blank=True)
    end_date = models.DateField("تاريخ الانتهاء", null=True, blank=True, help_text="فارغ = الخدمة مستمرة حالياً")
    sessions_per_week = models.PositiveSmallIntegerField("عدد الجلسات أسبوعياً", null=True, blank=True)
    session_minutes = models.PositiveSmallIntegerField("مدة الجلسة (دقيقة)", null=True, blank=True)
    hours_per_week = models.DecimalField("ساعات أسبوعياً", max_digits=4, decimal_places=1, null=True, blank=True,
                                         help_text="تُحسب تلقائياً من عدد الجلسات ومدتها إذا تُركت فارغة")
    end_reason = models.CharField("سبب التوقف", max_length=150, blank=True)
    outcome = models.TextField("النتائج والملاحظات", blank=True)
    source = models.CharField("المصدر", max_length=10, blank=True, choices=[("", "المركز"), ("family", "الأسرة")])
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-start_date", "-id"]

    @property
    def current(self):
        return self.end_date is None or self.end_date >= date.today()

    @property
    def weekly_hours(self):
        """ساعات الخدمة أسبوعياً."""
        if self.hours_per_week is not None:
            return float(self.hours_per_week)
        if self.sessions_per_week and self.session_minutes:
            return round(self.sessions_per_week * self.session_minutes / 60, 1)
        return None


class FamilyGoal(models.Model):
    """هدف تدريب منزلي يسنده الأخصائي للأسرة، وتسجل الأسرة ممارسته من بوابة ولي الأمر."""
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="family_goals")
    goal = models.ForeignKey(Goal, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="مرتبط بهدف في الخطة")
    title = models.CharField("الهدف المنزلي", max_length=300)
    how_to = models.TextField("طريقة التطبيق للأسرة", blank=True)
    target_per_week = models.PositiveIntegerField("مرات الممارسة المطلوبة أسبوعياً", default=5)
    is_active = models.BooleanField("نشط", default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "-created_at"]

    def __str__(self):
        return self.title


class FamilyPractice(models.Model):
    RESULTS = [("ind", "أداها بنفسه"), ("help", "بمساعدة"), ("no", "لم يؤدها")]
    family_goal = models.ForeignKey(FamilyGoal, on_delete=models.CASCADE, related_name="practices")
    date = models.DateField("التاريخ", default=date.today)
    result = models.CharField("النتيجة", max_length=5, choices=RESULTS, default="ind")
    notes = models.CharField("ملاحظة", max_length=500, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class FamilyEngagement(models.Model):
    """تقييم الأخصائي لتفاعل الأسرة بعد كل جلسة."""
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="family_engagement")
    session = models.OneToOneField(Session, null=True, blank=True, on_delete=models.SET_NULL, related_name="family_engagement")
    date = models.DateField("التاريخ", default=date.today)
    attended = models.BooleanField("حضرت الأسرة الجلسة أو جزءاً منها", default=False)
    participation = models.PositiveSmallIntegerField("المشاركة والتفاعل (1-5)", default=3)
    homework = models.PositiveSmallIntegerField("تطبيق الواجبات المنزلية (1-5)", default=3)
    notes = models.CharField("ملاحظة", max_length=500, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class GoalProbe(models.Model):
    """اختبار احتفاظ أو تعميم لهدف متقن: هل ما زال الطفل يؤدي المهارة بعد مدة، أو مع شخص/مكان/أدوات مختلفة؟"""
    KINDS = [("m2w", "احتفاظ بعد أسبوعين"), ("m1m", "احتفاظ بعد شهر"), ("m3m", "احتفاظ بعد 3 أشهر"), ("gen", "تعميم")]
    GEN_DIMS = [("", "—"), ("person", "شخص مختلف"), ("place", "مكان مختلف"), ("materials", "أدوات مختلفة"), ("instruction", "تعليمات مختلفة")]
    goal = models.ForeignKey(Goal, on_delete=models.CASCADE, related_name="probes")
    session = models.ForeignKey(Session, null=True, blank=True, on_delete=models.SET_NULL, related_name="probes",
                                help_text="الجلسة الحية التي سُجّل فيها الاختبار، إن وُجدت")
    kind = models.CharField("نوع الاختبار", max_length=4, choices=KINDS)
    dimension = models.CharField("بُعد التعميم", max_length=12, choices=GEN_DIMS, blank=True)
    date = models.DateField("التاريخ", default=date.today)
    correct = models.PositiveIntegerField("الاستجابات الصحيحة", default=0)
    total = models.PositiveIntegerField("عدد المحاولات", default=0)
    pct = models.FloatField("النسبة %", default=0)
    passed = models.BooleanField("ناجح", default=False)
    notes = models.CharField("ملاحظة", max_length=500, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class CompetencyAssessment(models.Model):
    """تقييم كفاءة أخصائي بالملاحظة المباشرة، يُشعَر به الأخصائي ويؤكد اطلاعه."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="competency_assessments")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="competency_assessments", verbose_name="الأخصائي")
    assessor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", verbose_name="المقيّم")
    date = models.DateField("تاريخ التقييم", default=date.today)
    scores = models.JSONField("الدرجات", default=dict)
    framework = models.JSONField("البنود والدرجات وقت التقييم", default=dict, blank=True)
    pct = models.FloatField("النسبة %", default=0)
    strengths = models.TextField("نقاط القوة", blank=True)
    needs = models.TextField("جوانب التطوير والخطة", blank=True)
    next_date = models.DateField("موعد التقييم القادم", null=True, blank=True)
    acknowledged_at = models.DateTimeField("اطلع عليه الأخصائي", null=True, blank=True)
    staff_comment = models.TextField("تعليق الأخصائي", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    text = models.CharField(max_length=300)
    url = models.CharField(max_length=300, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class CompetencyFramework(models.Model):
    """بنود تقييم الكفاءة ودرجاتها الخاصة بالمركز. بدونها تُستخدم البنود الافتراضية."""
    center = models.OneToOneField(Center, on_delete=models.CASCADE, related_name="competency_framework")
    data = models.JSONField(default=dict)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class ChildTransfer(models.Model):
    """طلب نقل طفل أو مشاركته مع مركز آخر: يطلبه المركز الجديد ويوافق ولي الأمر، أو يبدؤه ولي الأمر برمز المركز ويقبله المركز."""
    STATUSES = [("pending", "بانتظار موافقة ولي الأمر"), ("awaiting", "بانتظار قبول المركز"), ("accepted", "تم"),
                ("declined", "مرفوض"), ("cancelled", "ملغى"), ("locked", "أُغلق بعد محاولات خاطئة")]
    MODES = [("transfer", "نقل"), ("share", "مشاركة")]
    mode = models.CharField(max_length=10, choices=MODES, default="transfer")
    by_parent = models.BooleanField(default=False)
    from_child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="transfers_out")
    from_center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="transfers_out")
    to_center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="transfers_in")
    new_child = models.ForeignKey(Child, null=True, blank=True, on_delete=models.SET_NULL, related_name="transfers_in")
    phone = models.CharField("جوال ولي الأمر", max_length=20)
    email = models.EmailField(blank=True)
    sections = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending")
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def state(self):
        if self.status == "pending" and self.expires_at and self.expires_at <= timezone.now():
            return "expired"
        return self.status

    @property
    def state_label(self):
        return dict(self.STATUSES + [("expired", "انتهت صلاحية الرابط")])[self.state]


class ChildShare(models.Model):
    """مركز شريك يعمل على نفس ملف الطفل بموافقة ولي الأمر. يوقفها ولي الأمر أو المركز الشريك."""
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="shares")
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="shared_children")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class InitialReport(models.Model):
    """التقرير الأولي: مسودة تُولَّد من بيانات الطفل (الخدمات والتقييم والسلوك والتفضيلات)، يعدّلها الأخصائي ويعتمدها المشرف.
    data: لقطة من البيانات وقت التوليد حتى لا يتغير التقرير المعتمد مع تغير البيانات لاحقاً."""
    STATUSES = [("draft", "مسودة"), ("approved", "معتمد")]
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="initial_reports")
    title = models.CharField("عنوان التقرير", max_length=150, default="التقرير الأولي")
    sections = models.JSONField(default=dict, blank=True)
    data = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="draft")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class FamilyIntake(models.Model):
    """استمارة الأسرة: تعبئها الأسرة من بوابتها، ويراجعها المركز قبل أن يدخل شيء في ملف الطفل."""
    STATUSES = [("draft", "ناقصة"), ("submitted", "بانتظار المراجعة"), ("reviewed", "روجعت")]
    child = models.OneToOneField(Child, on_delete=models.CASCADE, related_name="intake")
    data = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="draft")
    filled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class SurveyResponse(models.Model):
    """استبيان تقييم البرنامج: يظهر مرة واحدة لكل مستخدم بعد أسبوع من الاستخدام، ويمكن تأجيله أو إغلاقه نهائياً."""
    STATUSES = [("snoozed", "مؤجل"), ("dismissed", "رفض"), ("submitted", "أُرسل")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="survey", verbose_name="المستخدم")
    center = models.ForeignKey(Center, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="المركز")
    role = models.CharField("الدور", max_length=20, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=STATUSES, default="snoozed")
    snooze_until = models.DateTimeField("مؤجل حتى", null=True, blank=True)
    snoozes = models.PositiveSmallIntegerField("مرات التأجيل", default=0)
    answers = models.JSONField("الإجابات", default=dict, blank=True)
    nps = models.PositiveSmallIntegerField("التوصية (0–10)", null=True, blank=True)
    created_at = models.DateTimeField("أول ظهور", auto_now_add=True)
    submitted_at = models.DateTimeField("تاريخ الإرسال", null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at", "-id"]
        verbose_name = "تقييم البرنامج"
        verbose_name_plural = "تقييمات البرنامج"

    def __str__(self):
        return f"{self.user} — {self.get_status_display()}"


class Service(models.Model):
    """خدمة يقدمها المركز (تحليل السلوك، النطق، العلاج الوظيفي…) بمدتها وأخصائييها."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="services")
    name = models.CharField("اسم الخدمة", max_length=100)
    color = models.CharField("اللون", max_length=7, default="#1f7a6d")
    minutes = models.PositiveSmallIntegerField("المدة الافتراضية (دقيقة)", default=60)
    buffer_before = models.PositiveSmallIntegerField("وقت فاصل قبل الجلسة (دقيقة)", default=0,
                                                     help_text="تجهيز الغرفة والأدوات. يُحجز للأخصائي ولا يُحجز فيه غيره.")
    buffer_after = models.PositiveSmallIntegerField("وقت فاصل بعد الجلسة (دقيقة)", default=0,
                                                    help_text="كتابة الملاحظات أو التسليم للأسرة.")
    providers = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="services",
                                       verbose_name="الأخصائيون المعيّنون")
    price = models.DecimalField("سعر الجلسة", max_digits=8, decimal_places=2, null=True, blank=True,
                                help_text="اختياري: لتقدير الإيرادات في لوحة الإشغال. يظهر لمن له صلاحية لوحة المركز فقط.")
    is_active = models.BooleanField("مفعّلة", default=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "خدمة"
        verbose_name_plural = "الخدمات"

    def __str__(self):
        return self.name


class SessionPackage(models.Model):
    """باقة جلسات للطفل (12 أو 24 جلسة). رصيدها = الحجم − المحتسب − المجدول."""
    SIZES = [(12, "12 جلسة"), (24, "24 جلسة")]
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="packages")
    size = models.PositiveSmallIntegerField("عدد جلسات الباقة", default=12)
    service = models.ForeignKey(Service, null=True, blank=True, on_delete=models.SET_NULL, related_name="packages",
                                verbose_name="الخدمة")
    start_date = models.DateField("تاريخ البداية", default=date.today)
    expires_on = models.DateField("تنتهي صلاحيتها في", null=True, blank=True)
    therapist = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+", verbose_name="الأخصائي")
    minutes = models.PositiveSmallIntegerField("مدة الجلسة (دقيقة)", default=60)
    is_active = models.BooleanField("نشطة", default=True)
    note = models.CharField("ملاحظة", max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "-start_date", "-id"]
        verbose_name = "باقة جلسات"
        verbose_name_plural = "باقات الجلسات"

    def __str__(self):
        return f"{self.child} — {self.size} جلسة" + (f" ({self.service})" if self.service_id else "")


class Appointment(models.Model):
    """موعد جلسة مقرر وحالة حضوره. يُحسب من الباقة إذا حضر، أو غاب وقرار الاحتساب «تُحسب»."""
    STATUSES = [("scheduled", "مقرر"), ("attended", "حضر"), ("absent", "لم يحضر")]
    REASONS = [("family", "تعذّر الأسرة"), ("therapist", "تعذّر الأخصائي"), ("center", "تعذّر المركز")]
    TERMS = [("ok", "متوافق مع شروط وأحكام الخدمة"), ("breach", "غير متوافق مع شروط وأحكام الخدمة")]
    package = models.ForeignKey(SessionPackage, null=True, blank=True, on_delete=models.CASCADE, related_name="appointments")
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="appointments")
    service = models.ForeignKey(Service, null=True, blank=True, on_delete=models.SET_NULL, related_name="appointments",
                                verbose_name="الخدمة")
    therapist = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="appointments", verbose_name="الأخصائي")
    date = models.DateField("التاريخ")
    time = models.TimeField("الوقت", null=True, blank=True)
    original_date = models.DateField("التاريخ الأصلي", null=True, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=STATUSES, default="scheduled")
    reason = models.CharField("سبب الغياب", max_length=10, choices=REASONS, blank=True)
    terms = models.CharField("حسب شروط الخدمة", max_length=6, choices=TERMS, blank=True)
    counts = models.BooleanField("تُحسب من الباقة", default=False)
    by_parent = models.BooleanField("اعتذار من الأسرة عبر البوابة", default=False)
    note = models.CharField("ملاحظة", max_length=300, blank=True)
    session = models.ForeignKey("Session", null=True, blank=True, on_delete=models.SET_NULL, related_name="appointments")
    minutes = models.PositiveSmallIntegerField("المدة (دقيقة)", null=True, blank=True,
                                               help_text="فارغ = مدة جلسة الباقة، أو 60 دقيقة")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    recorded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "time", "id"]
        verbose_name = "موعد جلسة"
        verbose_name_plural = "مواعيد الجلسات"

    def __str__(self):
        return f"{self.child} — {self.date}"


class WorkHours(models.Model):
    """ساعات العمل الأسبوعية. user فارغ = ساعات المركز. أكثر من فترة في اليوم = فترات مع استراحة بينها."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="work_hours")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                             related_name="work_hours", verbose_name="الموظف")
    weekday = models.PositiveSmallIntegerField("اليوم")  # 0 = الاثنين … 6 = الأحد (مثل Python)
    start = models.TimeField("من")
    end = models.TimeField("إلى")

    class Meta:
        ordering = ["weekday", "start"]
        verbose_name = "ساعات عمل"
        verbose_name_plural = "ساعات العمل"


class TimeOff(models.Model):
    """إجازة موظف، أو إجازة للمركز كله (user فارغ). بدون وقت = اليوم كاملاً."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="time_off")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                             related_name="time_off", verbose_name="الموظف")
    start_date = models.DateField("من تاريخ")
    end_date = models.DateField("إلى تاريخ")
    start_time = models.TimeField("من الساعة", null=True, blank=True)
    end_time = models.TimeField("إلى الساعة", null=True, blank=True)
    reason = models.CharField("السبب", max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_date"]
        verbose_name = "إجازة"
        verbose_name_plural = "الإجازات"
class ProProfile(models.Model):
    """الملف المهني للأخصائي في الشبكة المهنية. ملك الأخصائي، ولا يحوي أي بيانات أطفال."""
    VISIBILITY = [("public", "عام: يظهر لأي زائر"), ("members", "للأعضاء المسجلين في أبعاد فقط"), ("hidden", "مخفي: لا يظهر لأحد")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pro")
    slug = models.SlugField("رابط الملف", max_length=40, unique=True)
    headline = models.CharField("المسمى المهني", max_length=150, blank=True,
                                help_text="مثل: أخصائي تحليل سلوك تطبيقي · مشرف سريري")
    discipline = models.CharField("التخصص", max_length=5, choices=DISCIPLINES, default="aba")
    bio = models.TextField("نبذة", max_length=1500, blank=True)
    country = models.CharField("الدولة", max_length=2, default="SA")
    city = models.CharField("المدينة", max_length=100, blank=True)
    years = models.PositiveSmallIntegerField("سنوات الخبرة", null=True, blank=True)
    degrees = models.JSONField("المؤهل العلمي", default=list, blank=True)
    major = models.CharField("التخصص الأكاديمي", max_length=12, blank=True)
    scopes = models.JSONField("مجال العمل", default=list, blank=True)
    interests = models.JSONField("الاهتمامات المهنية", default=list, blank=True)
    populations = models.JSONField("الفئات التي أعمل معها", default=list, blank=True)
    employers = models.CharField("جهات العمل", max_length=300, blank=True, help_text="إن كنت تعمل في أكثر من جهة افصل بينها بفاصلة.")
    links = models.CharField("روابط مهنية", max_length=500, blank=True, help_text="لينكد إن أو موقعك، رابط في كل سطر.")
    premium_until = models.DateField("المميز حتى", null=True, blank=True, help_text="فارغ مع «ملف مميز» = بلا نهاية (مثل الأعضاء المؤسسين).")
    premium_requested_at = models.DateTimeField(null=True, blank=True)
    languages = models.CharField("اللغات", max_length=100, blank=True, default="العربية")
    visibility = models.CharField("من يرى ملفي", max_length=8, choices=VISIBILITY, default="members")
    show_stats = models.BooleanField("إظهار سجل الإنجاز للأعضاء", default=True,
                                     help_text="أرقام مجمّعة من عملك في أبعاد (جلسات، ساعات، أهداف متقنة) دون أي بيانات أطفال.")
    show_contact = models.BooleanField("السماح للمراكز بمعرفة وسيلة التواصل", default=True)
    open_to_work = models.BooleanField("متاح لفرص عمل", default=False)
    offers_supervision = models.BooleanField("أقدّم إشرافاً مهنياً", default=False)
    founder_no = models.PositiveIntegerField("رقم العضو المؤسس", null=True, blank=True, unique=True)
    is_featured = models.BooleanField("ملف مميز", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ملف مهني"
        verbose_name_plural = "الملفات المهنية"

    def __str__(self):
        return self.user.name

    @property
    def verified(self):
        return self.credentials.filter(status="verified", kind__in=("cert", "license", "degree")).exists()

    @property
    def is_premium(self):
        from django.utils import timezone
        return self.is_featured and (self.premium_until is None or self.premium_until >= timezone.localdate())

    def term_labels(self, kind):
        from .network_terms import labels
        return labels(kind, getattr(self, kind) if kind != "majors" else [self.major])

    @property
    def link_list(self):
        return [u.strip() for u in (self.links or "").splitlines() if u.strip().startswith(("http://", "https://"))][:5]

    @property
    def employer_list(self):
        return [e.strip() for e in (self.employers or "").replace("،", ",").split(",") if e.strip()][:6]

    @property
    def aba_creds(self):
        """اعتمادات تحليل السلوك الموثّقة (لعرضها كشارات)."""
        return [c for c in self.credentials.all() if c.aba_code and c.status == "verified"]


ABA_CREDENTIALS = [
    ("BCBA-D", "BCBA-D · محلل سلوك معتمد بدرجة الدكتوراه (BACB)"),
    ("BCBA", "BCBA · محلل سلوك معتمد (BACB)"),
    ("BCaBA", "BCaBA · مساعد محلل سلوك معتمد (BACB)"),
    ("RBT", "RBT · فني سلوك مسجّل (BACB)"),
    ("QBA", "QBA · محلل سلوك مؤهل (QABA)"),
    ("QASP-S", "QASP-S · ممارس مؤهل لخدمات التوحد - مشرف (QABA)"),
    ("ABAT", "ABAT · فني تحليل سلوك تطبيقي (QABA)"),
    ("IBA", "IBA · محلل سلوك دولي (IBAO)"),
    ("IBT", "IBT · فني سلوك دولي (IBAO)"),
    ("LOCAL", "تصنيف أو ترخيص محلي في تحليل السلوك"),
]
ABA_BOARDS = {"BACB": ("BCBA-D", "BCBA", "BCaBA", "RBT"), "QABA": ("QBA", "QASP-S", "ABAT"), "IBAO": ("IBA", "IBT")}
# الاعتمادات التي تؤهل صاحبها للإشراف على غيره
ABA_SUPERVISORY = ("BCBA-D", "BCBA", "QBA", "QASP-S", "IBA")


class ProfileView(models.Model):
    """زيارة ملف مهني من حساب مركز (تظهر لصاحب الملف المميز)."""
    profile = models.ForeignKey(ProProfile, on_delete=models.CASCADE, related_name="views")
    center = models.ForeignKey(Center, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    day = models.DateField()

    class Meta:
        unique_together = [("profile", "center", "day")]


class Credential(models.Model):
    KINDS = [("cert", "شهادة مهنية"), ("license", "ترخيص مزاولة"), ("degree", "مؤهل علمي"), ("course", "دورة تدريبية")]
    STATUSES = [("pending", "قيد المراجعة"), ("verified", "موثّقة"), ("rejected", "لم تُوثَّق")]
    profile = models.ForeignKey(ProProfile, on_delete=models.CASCADE, related_name="credentials")
    kind = models.CharField("النوع", max_length=8, choices=KINDS, default="cert")
    title = models.CharField("اسم الشهادة", max_length=200, help_text="مثل: BCBA، RBT، بكالوريوس تربية خاصة")
    issuer = models.CharField("الجهة المانحة", max_length=200, blank=True)
    year = models.PositiveSmallIntegerField("سنة الحصول", null=True, blank=True)
    aba_code = models.CharField("اعتماد في تحليل السلوك التطبيقي", max_length=8, choices=ABA_CREDENTIALS, blank=True,
                                help_text="اختره إن كانت الشهادة اعتماداً في تحليل السلوك، لتظهر في البحث المفلتر بالاعتمادات.")
    expires_on = models.DateField("تاريخ انتهاء الاعتماد", null=True, blank=True)
    number = models.CharField("رقم الشهادة", max_length=100, blank=True)
    verify_url = models.URLField("رابط التحقق", blank=True, help_text="رابط سجل الجهة المانحة أو صفحة الشهادة، يسرّع التوثيق.")
    status = models.CharField("الحالة", max_length=9, choices=STATUSES, default="pending")
    review_note = models.CharField("ملاحظة المراجعة", max_length=300, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "-id"]
        verbose_name = "شهادة مهنية"
        verbose_name_plural = "الشهادات المهنية"

    def __str__(self):
        return self.title


# =================================================================== إدارة السلوك التنظيمي (OBM)
class OBMSettings(models.Model):
    """إعدادات إدارة الأداء في المركز: مؤشرات بطاقة الأداء وأوزانها، ومعايير الجودة والإشراف."""
    center = models.OneToOneField(Center, on_delete=models.CASCADE, related_name="obm_settings")
    metrics = models.JSONField("مؤشرات بطاقة الأداء", default=dict, blank=True,
                               help_text='{"notes_timely": {"on": true, "w": 2, "min": 60, "goal": 95}}')
    integrity_goal = models.PositiveSmallIntegerField("معيار سلامة التطبيق %", default=90)
    ioa_goal = models.PositiveSmallIntegerField("معيار اتفاق الملاحظين %", default=80)
    supervision_pct = models.FloatField("نسبة الإشراف المطلوبة من ساعات الخدمة %", default=5)
    note_hours = models.PositiveSmallIntegerField("مهلة إنهاء ملاحظة الجلسة (ساعة)", default=24)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class IntegrityProcedure(models.Model):
    """إجراء تُلاحَظ سلامة تطبيقه (DTT، NET، التلقين…) ببنود قائمة الملاحظة الخاصة بالمركز."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="integrity_procedures")
    title = models.CharField("اسم الإجراء", max_length=150)
    description = models.CharField("وصف مختصر", max_length=300, blank=True)
    items = models.JSONField("بنود الملاحظة", default=list)
    discipline = models.CharField("التخصص", max_length=5, choices=DISCIPLINES, default="aba")
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField("مفعّل", default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class IntegrityCheck(models.Model):
    """ملاحظة مباشرة لتطبيق أخصائي لإجراء: نسبة البنود المطبقة بشكل صحيح + تغذية راجعة فورية."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="integrity_checks")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="integrity_checks", verbose_name="الأخصائي")
    observer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", verbose_name="الملاحِظ")
    child = models.ForeignKey(Child, null=True, blank=True, on_delete=models.SET_NULL, related_name="integrity_checks", verbose_name="الطفل")
    procedure = models.ForeignKey(IntegrityProcedure, null=True, blank=True, on_delete=models.SET_NULL, related_name="checks")
    procedure_title = models.CharField("الإجراء", max_length=150)
    date = models.DateField("التاريخ", default=date.today)
    items = models.JSONField(default=list, help_text="[{t, v: 1 صحيح / 0 خطأ / null لا ينطبق}]")
    pct = models.FloatField("النسبة %", default=0)
    praise = models.TextField("ما أُحسن تطبيقه", blank=True)
    corrective = models.TextField("ما يحتاج تعديلاً", blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class SupervisionLog(models.Model):
    """جلسة إشراف لموظف: مدتها ونوعها، ويوقّع عليها الموظف المشرَف عليه."""
    MODES = [("individual", "فردي"), ("group", "جماعي")]
    KINDS = [("direct", "مباشر (بحضور الطفل)"), ("indirect", "غير مباشر (مراجعة بيانات/خطط)")]
    DELIVERY = [("in_person", "حضوري"), ("remote", "عن بُعد")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="supervision_logs")
    supervisee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="supervision_received", verbose_name="الموظف")
    supervisor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="supervision_given", verbose_name="المشرف")
    date = models.DateField("التاريخ", default=date.today)
    minutes = models.PositiveSmallIntegerField("المدة (دقيقة)", default=60)
    mode = models.CharField("النوع", max_length=10, choices=MODES, default="individual")
    kind = models.CharField("طبيعة الإشراف", max_length=10, choices=KINDS, default="direct")
    delivery = models.CharField("طريقة التقديم", max_length=10, choices=DELIVERY, default="in_person")
    child = models.ForeignKey(Child, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="الطفل")
    topics = models.TextField("ما نوقش", blank=True)
    actions = models.TextField("المطلوب حتى الإشراف القادم", blank=True)
    signed_at = models.DateTimeField("وقّع الموظف", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class TrainingModule(models.Model):
    """وحدة تدريب بأسلوب BST: تعليمات ← نمذجة ← تمرين ← تغذية راجعة، حتى معيار الإتقان."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="training_modules")
    title = models.CharField("عنوان الوحدة", max_length=200)
    instructions = models.TextField("التعليمات المكتوبة", blank=True)
    resource_url = models.URLField("رابط مادة التدريب أو فيديو النمذجة", blank=True)
    procedure = models.ForeignKey(IntegrityProcedure, null=True, blank=True, on_delete=models.SET_NULL, related_name="modules",
                                  verbose_name="قائمة التقييم (من إجراءات سلامة التطبيق)")
    items = models.JSONField("بنود التقييم الخاصة", default=list, blank=True, help_text="تُستخدم إن لم تُختر قائمة إجراء")
    mastery_pct = models.PositiveSmallIntegerField("معيار الإتقان %", default=90)
    mastery_runs = models.PositiveSmallIntegerField("عدد المحاولات المتتالية", default=2)
    required = models.BooleanField("إلزامية لكل الأخصائيين الجدد", default=False)
    is_active = models.BooleanField("مفعّلة", default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def checklist(self):
        if self.procedure_id and self.procedure and self.procedure.items:
            return list(self.procedure.items)
        return list(self.items or [])


class TrainingAssignment(models.Model):
    STATUSES = [("assigned", "لم يبدأ"), ("in_progress", "قيد التدريب"), ("passed", "أتقن")]
    module = models.ForeignKey(TrainingModule, on_delete=models.CASCADE, related_name="assignments")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="training_assignments")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    due_date = models.DateField("موعد الإتمام", null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUSES, default="assigned")
    instructions_read_at = models.DateTimeField("قرأ التعليمات", null=True, blank=True)
    modeled_at = models.DateTimeField("شاهد النمذجة", null=True, blank=True)
    passed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "due_date", "-id"]
        unique_together = [("module", "staff")]


class TrainingAttempt(models.Model):
    KINDS = [("rehearsal", "تمرين (لعب أدوار)"), ("in_situ", "تطبيق مع طفل")]
    assignment = models.ForeignKey(TrainingAssignment, on_delete=models.CASCADE, related_name="attempts")
    kind = models.CharField("نوع المحاولة", max_length=10, choices=KINDS, default="rehearsal")
    date = models.DateField("التاريخ", default=date.today)
    items = models.JSONField(default=list)
    pct = models.FloatField(default=0)
    feedback = models.TextField("التغذية الراجعة", blank=True)
    assessor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "id"]


class PerformanceDiagnosis(models.Model):
    """تشخيص سبب مشكلة أداء محددة قبل اختيار التدخل (مستوحى من PDC-HS)."""
    STATUSES = [("open", "قيد المتابعة"), ("resolved", "تحسّن الأداء"), ("closed", "أُغلق")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="performance_diagnoses")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="performance_diagnoses", verbose_name="الموظف")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    date = models.DateField("التاريخ", default=date.today)
    pinpoint = models.CharField("الأداء المستهدف (سلوك قابل للملاحظة)", max_length=300)
    metric = models.CharField("المؤشر المرتبط", max_length=30, blank=True)
    current_level = models.CharField("المستوى الحالي", max_length=100, blank=True)
    desired_level = models.CharField("المستوى المطلوب", max_length=100, blank=True)
    answers = models.JSONField(default=dict)
    scores = models.JSONField(default=dict)
    interventions = models.JSONField("التدخلات المختارة", default=list, blank=True)
    plan = models.TextField("خطة التدخل", blank=True)
    follow_up = models.DateField("موعد المتابعة", null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="open")
    outcome = models.TextField("النتيجة", blank=True)
    resolved_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "-date", "-id"]


class PerformanceGoal(models.Model):
    """هدف أداء متفق عليه بين المشرف والموظف، يُقاس تلقائياً من مؤشر في بطاقة الأداء أو يدوياً."""
    STATUSES = [("active", "جارٍ"), ("met", "تحقق"), ("not_met", "لم يتحقق"), ("cancelled", "أُلغي")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="performance_goals")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="performance_goals", verbose_name="الموظف")
    set_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    metric = models.CharField("المؤشر", max_length=30, blank=True, help_text="فارغ = هدف يُتابَع يدوياً")
    title = models.CharField("الهدف", max_length=300)
    baseline = models.FloatField("خط الأساس", null=True, blank=True)
    target = models.FloatField("القيمة المستهدفة")
    current = models.FloatField("القيمة الحالية (للهدف اليدوي)", null=True, blank=True)
    start_date = models.DateField("من", default=date.today)
    end_date = models.DateField("إلى")
    status = models.CharField(max_length=10, choices=STATUSES, default="active")
    agreed_at = models.DateTimeField("وافق الموظف", null=True, blank=True)
    diagnosis = models.ForeignKey(PerformanceDiagnosis, null=True, blank=True, on_delete=models.SET_NULL, related_name="goals")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "end_date", "-id"]


class PerformanceFeedback(models.Model):
    """سجل التغذية الراجعة لكل موظف: يدوية، أو آلية من ملاحظة سلامة التطبيق والتدريب."""
    KINDS = [("praise", "إشادة"), ("corrective", "تصحيحية"), ("both", "إشادة وتصحيح")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="performance_feedback")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="feedback_received")
    given_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    date = models.DateField("التاريخ", default=date.today)
    kind = models.CharField("النوع", max_length=12, choices=KINDS, default="praise")
    metric = models.CharField("المؤشر", max_length=30, blank=True)
    text = models.TextField("التغذية الراجعة")
    source = models.CharField(max_length=20, blank=True)  # manual / integrity / training
    url = models.CharField(max_length=200, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


class Recognition(models.Model):
    """شكر وتقدير بين أعضاء الفريق. يُعرض في لوحة الفريق بلا ترتيب ولا مقارنة."""
    VALUES = [("quality", "جودة التطبيق"), ("teamwork", "روح الفريق"), ("families", "التواصل مع الأسر"),
              ("commitment", "الالتزام والدقة"), ("initiative", "المبادرة"), ("growth", "التطور المهني")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="recognitions")
    from_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    to_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recognitions_received")
    value = models.CharField("القيمة", max_length=12, choices=VALUES, default="quality")
    message = models.CharField("الرسالة", max_length=500)
    public = models.BooleanField("يظهر للفريق", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class NotifyTemplate(models.Model):
    """تخصيص المركز لنص إشعار أو رسالة بريد. غياب الصف = النص الافتراضي من core/notify.py."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="notify_templates")
    key = models.CharField(max_length=40)
    subject = models.CharField("العنوان", max_length=200, blank=True)
    body = models.TextField("النص", blank=True)
    enabled = models.BooleanField("مفعّل", default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("center", "key")]
        verbose_name = "قالب إشعار"
        verbose_name_plural = "قوالب الإشعارات"


class NotifyLog(models.Model):
    """سجل ما أُرسل مرة واحدة (تذكير موعد، ملخص يومي، تنبيه باقة) حتى لا يتكرر."""
    kind = models.CharField(max_length=30)
    ref = models.CharField(max_length=80)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("kind", "ref")]


class WaitlistEntry(models.Model):
    """طفل (مسجّل أو جديد) ينتظر وقتاً مناسباً، بالخدمة والأيام والأوقات المفضلة."""
    STATUSES = [("waiting", "ينتظر"), ("booked", "حُجز له"), ("removed", "أُزيل")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="waitlist")
    child = models.ForeignKey(Child, null=True, blank=True, on_delete=models.CASCADE, related_name="waitlist", verbose_name="الطفل")
    name = models.CharField("اسم الطفل (إن لم يكن مسجلاً)", max_length=150, blank=True)
    contact = models.CharField("رقم التواصل", max_length=40, blank=True)
    service = models.ForeignKey("Service", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="الخدمة")
    therapist = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                  verbose_name="الأخصائي المفضل")
    days = models.JSONField("الأيام المناسبة", default=list, blank=True)  # [6, 0, 1] ؛ فارغة = أي يوم
    time_from = models.TimeField("من الساعة", null=True, blank=True)
    time_to = models.TimeField("إلى الساعة", null=True, blank=True)
    note = models.CharField("ملاحظة", max_length=300, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=STATUSES, default="waiting")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "قائمة الانتظار"
        verbose_name_plural = "قائمة الانتظار"

    @property
    def label(self):
        return self.child.name if self.child_id else (self.name or "—")


class HomeChallenge(models.Model):
    """تحدي البيت الأسبوعي: مهارة واحدة تنقلها الأسرة من المركز إلى البيت خلال أسبوع (من الأحد إلى السبت)."""
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="challenges")
    goal = models.ForeignKey("Goal", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="الهدف المرتبط")
    title = models.CharField("التحدي", max_length=200)
    how_to = models.TextField("كيف تطبقونه في البيت", blank=True)
    week_start = models.DateField("بداية الأسبوع (الأحد)")
    target_days = models.PositiveSmallIntegerField("عدد الأيام المطلوبة", default=5)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-week_start"]
        unique_together = [("child", "week_start")]
        verbose_name = "تحدي البيت الأسبوعي"
        verbose_name_plural = "تحديات البيت الأسبوعية"

    def __str__(self):
        return self.title


class ChallengeDay(models.Model):
    RESULTS = [("ind", "بنفسه"), ("help", "بمساعدة")]
    challenge = models.ForeignKey(HomeChallenge, on_delete=models.CASCADE, related_name="days")
    date = models.DateField()
    result = models.CharField(max_length=5, choices=RESULTS, default="ind")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date"]
        unique_together = [("challenge", "date")]


class Organization(models.Model):
    """صفحة جهة في الشبكة المهنية: يُنشئها أي عضو، وتظهر للعموم بعد موافقة فريق أبعاد."""
    KINDS = [("center", "مركز تأهيل"), ("school", "مدرسة"), ("charity", "جمعية خيرية"), ("science", "جمعية علمية"),
             ("training", "مركز تدريب مهني"), ("hospital", "مستشفى أو عيادة"), ("platform", "منصة"), ("other", "أخرى")]
    SECTORS = [("private", "خاص"), ("government", "حكومي"), ("nonprofit", "غير ربحي")]
    SIZES = [("1-10", "1–10"), ("11-50", "11–50"), ("51-200", "51–200"), ("200+", "أكثر من 200")]
    STATUSES = [("pending", "قيد المراجعة"), ("approved", "معتمدة"), ("rejected", "مرفوضة")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="owned_orgs")
    name = models.CharField("اسم الجهة", max_length=200)
    slug = models.SlugField(max_length=40, unique=True)
    kind = models.CharField("نوع الجهة", max_length=10, choices=KINDS, default="center")
    sector = models.CharField("القطاع", max_length=10, choices=SECTORS, default="private")
    populations = models.JSONField("الفئات المستهدفة", default=list, blank=True)
    country = models.CharField("الدولة", max_length=2, default="SA")
    city = models.CharField("المدينة", max_length=100, blank=True)
    address = models.CharField("العنوان", max_length=300, blank=True)
    phone = models.CharField("رقم التواصل", max_length=40, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    website = models.URLField("الموقع الإلكتروني", blank=True)
    founded = models.PositiveSmallIntegerField("سنة التأسيس", null=True, blank=True)
    size = models.CharField("حجم الجهة (عدد الموظفين)", max_length=8, choices=SIZES, blank=True)
    about = models.TextField("نبذة عن الجهة", max_length=2000, blank=True)
    status = models.CharField("الحالة", max_length=9, choices=STATUSES, default="pending")
    review_note = models.CharField("ملاحظة المراجعة", max_length=300, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    is_featured = models.BooleanField("صفحة مميزة", default=False)
    premium_until = models.DateField("المميزة حتى", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_featured", "name"]
        verbose_name = "جهة"
        verbose_name_plural = "الجهات"

    def __str__(self):
        return self.name

    @property
    def is_premium(self):
        from django.utils import timezone
        return self.is_featured and (self.premium_until is None or self.premium_until >= timezone.localdate())


class OrgDocument(models.Model):
    """وثيقة تثبت رسمية الجهة (سجل تجاري، ترخيص…). تُحفظ في قاعدة البيانات ولا يراها إلا مالك الصفحة وفريق أبعاد."""
    org = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField("اسم الوثيقة", max_length=150)
    filename = models.CharField(max_length=200)
    mime = models.CharField(max_length=60)
    size = models.PositiveIntegerField(default=0)
    data = models.BinaryField()
    uploaded_at = models.DateTimeField(auto_now_add=True)


class OrgMember(models.Model):
    STATUSES = [("requested", "طلب انضمام"), ("approved", "عضو في الفريق")]
    org = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="org_memberships")
    title = models.CharField("المسمى في الجهة", max_length=120, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default="requested")
    is_admin = models.BooleanField("يدير الصفحة", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("org", "user")]


class Job(models.Model):
    TYPES = [("full", "دوام كامل"), ("part", "دوام جزئي"), ("contract", "عقد مؤقت"), ("remote", "عن بُعد"), ("training", "تدريب ميداني")]
    org = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="jobs")
    title = models.CharField("المسمى الوظيفي", max_length=150)
    discipline = models.CharField("التخصص", max_length=5, choices=DISCIPLINES, default="aba")
    employment = models.CharField("نوع الوظيفة", max_length=10, choices=TYPES, default="full")
    country = models.CharField("الدولة", max_length=2, default="SA")
    city = models.CharField("المدينة", max_length=100, blank=True)
    aba_required = models.CharField("اعتماد تحليل السلوك المطلوب", max_length=8, choices=ABA_CREDENTIALS, blank=True)
    description = models.TextField("الوصف والمهام", max_length=4000)
    requirements = models.TextField("المتطلبات", max_length=3000, blank=True)
    is_open = models.BooleanField("مفتوحة للتقديم", default=True)
    expires_on = models.DateField("آخر موعد للتقديم", null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "وظيفة"
        verbose_name_plural = "الوظائف"

    def __str__(self):
        return self.title

    @property
    def accepting(self):
        from django.utils import timezone
        return self.is_open and (self.expires_on is None or self.expires_on >= timezone.localdate())


class JobApplication(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="applications")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="job_applications")
    note = models.TextField("رسالة للجهة", max_length=1500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("job", "user")]
        ordering = ["-created_at"]


class Event(models.Model):
    KINDS = [("lecture", "محاضرة"), ("workshop", "ورشة عمل"), ("webinar", "لقاء عن بُعد"), ("course", "دورة"),
             ("conference", "مؤتمر أو ملتقى"), ("activity", "فعالية مجتمعية")]
    org = models.ForeignKey(Organization, null=True, blank=True, on_delete=models.CASCADE, related_name="events")
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="organized_events")
    title = models.CharField("عنوان الفعالية", max_length=200)
    kind = models.CharField("النوع", max_length=10, choices=KINDS, default="lecture")
    starts_at = models.DateTimeField("الموعد")
    online = models.BooleanField("عن بُعد", default=False)
    country = models.CharField("الدولة", max_length=2, default="SA")
    city = models.CharField("المدينة", max_length=100, blank=True)
    location = models.CharField("المكان", max_length=300, blank=True)
    link = models.URLField("رابط التسجيل أو البث", blank=True)
    description = models.TextField("التفاصيل", max_length=3000, blank=True)
    is_free = models.BooleanField("مجانية", default=True)
    cancelled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]
        verbose_name = "فعالية"
        verbose_name_plural = "الفعاليات"

    def __str__(self):
        return self.title


# ----------------------------------------------------------------- الشبكة المهنية: التفاعل
class ProGroup(models.Model):
    """مجموعة مهنية حسب التخصص أو المدينة؛ المفتوحة يراها الجميع، والخاصة لأعضائها."""
    PRIVACY = [("open", "مفتوحة: يراها الجميع ويُنضم إليها مباشرة"), ("closed", "خاصة: الانضمام بموافقة، والمنشورات للأعضاء")]
    owner = models.ForeignKey("User", on_delete=models.CASCADE, related_name="owned_groups")
    name = models.CharField("اسم المجموعة", max_length=120)
    slug = models.SlugField(unique=True)
    about = models.TextField("وصف المجموعة", blank=True, max_length=1500)
    discipline = models.CharField("التخصص", max_length=20, choices=DISCIPLINES, blank=True)
    country = models.CharField("الدولة", max_length=2, blank=True)
    city = models.CharField("المدينة", max_length=100, blank=True)
    privacy = models.CharField("الخصوصية", max_length=10, choices=PRIVACY, default="open")
    hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class GroupMember(models.Model):
    STATUS = [("requested", "طلب انضمام"), ("approved", "عضو")]
    group = models.ForeignKey(ProGroup, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="group_memberships")
    status = models.CharField(max_length=10, choices=STATUS, default="approved")
    is_admin = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("group", "user")]


class Post(models.Model):
    KINDS = [("article", "مقالة"), ("case", "حالة تعليمية"), ("question", "سؤال"), ("resource", "مصدر أو أداة"), ("news", "خبر")]
    VIS = [("public", "الجميع"), ("members", "أعضاء أبعاد فقط")]
    author = models.ForeignKey("User", on_delete=models.CASCADE, related_name="posts")
    org = models.ForeignKey("Organization", on_delete=models.CASCADE, null=True, blank=True, related_name="posts")
    group = models.ForeignKey(ProGroup, on_delete=models.CASCADE, null=True, blank=True, related_name="posts")
    kind = models.CharField("النوع", max_length=10, choices=KINDS, default="article")
    title = models.CharField("العنوان", max_length=160, blank=True)
    body = models.TextField("النص", max_length=6000)
    link = models.URLField("رابط (اختياري)", blank=True)
    visibility = models.CharField("من يرى المنشور", max_length=10, choices=VIS, default="public")
    hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class PostLike(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="post_likes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("post", "user")]


class PostComment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="post_comments")
    body = models.TextField(max_length=1500)
    hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class ContentReport(models.Model):
    """بلاغ عن منشور أو تعليق يراجعه فريق أبعاد."""
    reporter = models.ForeignKey("User", on_delete=models.CASCADE, related_name="content_reports")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, null=True, blank=True, related_name="reports")
    comment = models.ForeignKey(PostComment, on_delete=models.CASCADE, null=True, blank=True, related_name="reports")
    reason = models.CharField(max_length=300, blank=True)
    resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Follow(models.Model):
    follower = models.ForeignKey("User", on_delete=models.CASCADE, related_name="following")
    profile = models.ForeignKey("ProProfile", on_delete=models.CASCADE, null=True, blank=True, related_name="followers")
    org = models.ForeignKey("Organization", on_delete=models.CASCADE, null=True, blank=True, related_name="followers")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["follower", "profile"], name="uniq_follow_profile"),
            models.UniqueConstraint(fields=["follower", "org"], name="uniq_follow_org"),
        ]


class Endorsement(models.Model):
    """تزكية مهارة في ملف مهني من عضو آخر."""
    profile = models.ForeignKey("ProProfile", on_delete=models.CASCADE, related_name="endorsements")
    by = models.ForeignKey("User", on_delete=models.CASCADE, related_name="endorsements_given")
    skill = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("profile", "by", "skill")]


# ================================================================== تقييم الأسر للأخصائيين
class RatingSettings(models.Model):
    """إعدادات تقييم الأسر للأخصائيين في المركز. غياب الصف = القيم الافتراضية."""
    SCOPES = [("staff", "الأخصائيون فقط"), ("teams", "الأخصائيون والفرق")]
    TEAM_BY = [("custom", "فرق يحددها المركز"), ("discipline", "حسب التخصص"), ("branch", "حسب الفرع")]
    center = models.OneToOneField(Center, on_delete=models.CASCADE, related_name="rating_settings")
    enabled = models.BooleanField("تفعيل تقييم الأسر", default=True)
    scope = models.CharField("نطاق التقييم", max_length=6, choices=SCOPES, default="staff",
                             help_text="«الأخصائيون والفرق» يضيف متوسط كل فريق وعدد تقييماته إلى جانب متوسط كل أخصائي.")
    team_by = models.CharField("تكوين الفرق", max_length=10, choices=TEAM_BY, default="custom")
    TRIGGERS = [("both", "عند نهاية كل باقة، وبعد عدد من الجلسات"), ("package", "عند نهاية كل باقة فقط"),
                ("sessions", "بعد عدد من الجلسات فقط")]
    trigger = models.CharField("متى نطلب التقييم؟", max_length=8, choices=TRIGGERS, default="both",
                               help_text="عند نهاية الباقة يصل الأسرة إيميل فيه نجوم للتقييم بضغطة، وتذكير واحد بعد 3 أيام. "
                                         "الباقات تعمل مع سجل الحضور؛ بدونه يُطلب التقييم بعد عدد الجلسات.")
    every_sessions = models.PositiveSmallIntegerField("طلب التقييم بعد كل (جلسة)", default=4,
                                                      help_text="عدد الجلسات مع الأخصائي قبل أن يُتاح للأسرة تقييمه (أو تقييمه من جديد).")
    min_count = models.PositiveSmallIntegerField("أقل عدد تقييمات لإظهار المتوسط", default=5,
                                                 help_text="قبل هذا العدد يظهر عدد التقييمات فقط، حتى لا يُحكم على الأخصائي من تقييم أو اثنين.")
    alert_at = models.PositiveSmallIntegerField("تنبيه المشرفين عند تقييم", default=2,
                                                choices=[(0, "بلا تنبيه"), (1, "نجمة واحدة"), (2, "نجمتين أو أقل"), (3, "3 نجوم أو أقل")])
    staff_sees = models.BooleanField("يرى الأخصائي تقييماته", default=True,
                                     help_text="يرى متوسطه والتعليقات دون اسم الأسرة أو الطفل.")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def for_center(cls, center):
        return cls.objects.filter(center=center).first() or cls(center=center)


class StaffTeam(models.Model):
    """فريق يحدده المركز (مثل فريق التدخل المبكر أو فريق الفترة المسائية) لعرض متوسط تقييمات الأسر لكل فريق."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="staff_teams")
    name = models.CharField("اسم الفريق", max_length=100)
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="staff_teams", verbose_name="الأعضاء")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class FamilyRating(models.Model):
    """تقييم ولي الأمر لأخصائي عمل مع طفله: نجوم وتعليق. يُعدَّل خلال 7 أيام ثم يُقفل، ولا يحذفه الأخصائي."""
    ASPECTS = [("communication", "التواصل مع الأسرة"), ("punctuality", "الالتزام بالمواعيد"), ("clarity", "وضوح التقدّم والتوصيات")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="family_ratings")
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="family_ratings")
    parent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_given")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="family_ratings")
    stars = models.PositiveSmallIntegerField("التقييم العام")
    communication = models.PositiveSmallIntegerField("التواصل مع الأسرة", null=True, blank=True)
    punctuality = models.PositiveSmallIntegerField("الالتزام بالمواعيد", null=True, blank=True)
    clarity = models.PositiveSmallIntegerField("وضوح التقدّم والتوصيات", null=True, blank=True)
    comment = models.TextField("التعليق", blank=True)
    package = models.ForeignKey(SessionPackage, null=True, blank=True, on_delete=models.SET_NULL, related_name="family_ratings",
                                verbose_name="الباقة (تقييم نهاية الباقة)")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["center", "staff", "created_at"])]

    @property
    def editable_until(self):
        return self.created_at + timezone.timedelta(days=7)


class RatingRequest(models.Model):
    """طلب تقييم يُرسل لولي الأمر عند نهاية الباقة: إيميل بنجوم قابلة للضغط، وتذكير واحد بعد 3 أيام، وصلاحية 30 يوماً."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="rating_requests")
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="rating_requests")
    parent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rating_requests")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rating_requests_about")
    package = models.ForeignKey(SessionPackage, null=True, blank=True, on_delete=models.CASCADE, related_name="rating_requests")
    created_at = models.DateTimeField(default=timezone.now)
    reminded_at = models.DateTimeField(null=True, blank=True)
    rating = models.OneToOneField(FamilyRating, null=True, blank=True, on_delete=models.SET_NULL, related_name="request")

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("package", "parent")]

    @property
    def expires_at(self):
        return self.created_at + timezone.timedelta(days=30)

    @property
    def is_open(self):
        return self.rating_id is None and timezone.now() < self.expires_at


# ================================================================== سجل الخبرة الميدانية (QBA / QASP-S)
class FieldworkTrack(models.Model):
    """مسار شهادة بمعاييره (ساعات، نسب، مدة الفترة…). يبدأ بمعايير QABA ويعدّله المركز إن تغيّرت المعايير."""
    BASES = [("independent", "من الساعات المستقلة (كما في نموذج QBA الشهري)"), ("total", "من كل ساعات الخبرة في الفترة")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="fieldwork_tracks")
    key = models.CharField(max_length=20, blank=True)
    name = models.CharField("اسم المسار", max_length=100)
    total_hours = models.PositiveIntegerField("إجمالي ساعات الخبرة المطلوبة", default=2000)
    min_indirect_pct = models.PositiveSmallIntegerField("أقل نسبة للساعات غير المباشرة (إشراف وإشراف على البرامج) %", default=60)
    max_direct_pct = models.PositiveSmallIntegerField("أعلى نسبة للساعات المباشرة %", default=40)
    supervision_pct = models.DecimalField("نسبة الإشراف المطلوبة في كل فترة %", max_digits=4, decimal_places=1, default=5)
    pct_base = models.CharField("تُحسب نسبة الإشراف", max_length=12, choices=BASES, default="independent")
    period_days = models.PositiveSmallIntegerField("أقصى مدة لفترة الإشراف (يوم)", default=30)
    month_min = models.PositiveSmallIntegerField("أقل ساعات في الفترة لتُحتسب", default=20)
    month_max = models.PositiveSmallIntegerField("أعلى ساعات تُحتسب في الفترة", default=140)
    max_group_pct = models.PositiveSmallIntegerField("أعلى نسبة للإشراف الجماعي من ساعات الإشراف %", default=50)
    live_contact_minutes = models.PositiveSmallIntegerField("لقاء حضوري أو مباشر بالفيديو لا يقل عن (دقيقة) في كل فترة", default=60,
                                                            help_text="0 = بلا هذا الشرط")
    window_years = models.PositiveSmallIntegerField("تُجمع الساعات خلال (سنة)", default=7)
    count_supervision = models.BooleanField("تُحسب ساعات الإشراف ضمن إجمالي الخبرة", default=False)
    require_observation = models.BooleanField("ملاحظة المرشح أثناء العمل مطلوبة في كل فترة", default=False)
    notes = models.TextField("ملاحظات المسار", blank=True)
    is_active = models.BooleanField("مفعّل", default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class FieldworkContract(models.Model):
    """عقد إشراف بين المرشح ومشرفه. الساعات خارج مدة العقد لا تُحتسب."""
    STATUSES = [("active", "سارٍ"), ("ended", "منتهٍ")]
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name="fieldwork_contracts")
    supervisee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="fieldwork_contracts",
                                   verbose_name="المرشح")
    track = models.ForeignKey(FieldworkTrack, on_delete=models.PROTECT, related_name="contracts", verbose_name="المسار")
    supervisor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="fieldwork_supervised", verbose_name="المشرف من فريق المركز")
    ext_name = models.CharField("اسم المشرف (من خارج المركز)", max_length=150, blank=True)
    ext_email = models.EmailField("بريد المشرف", blank=True, help_text="تصله روابط التوقيع على الفترات")
    ext_phone = models.CharField("جوال المشرف", max_length=30, blank=True)
    sup_credential = models.CharField("اعتماد المشرف", max_length=60, blank=True, help_text="مثل QBA أو BCBA")
    sup_board = models.CharField("الجهة المانحة", max_length=100, blank=True)
    sup_number = models.CharField("رقم الاعتماد أو الترخيص", max_length=60, blank=True)
    sup_expires = models.DateField("تاريخ انتهاء اعتماد المشرف", null=True, blank=True)
    start_date = models.DateField("تاريخ بداية العقد", default=date.today)
    end_date = models.DateField("تاريخ نهاية العقد", null=True, blank=True)
    coursework_start = models.DateField("تاريخ بدء أول مقرر في المسار", null=True, blank=True,
                                        help_text="الساعات قبل هذا التاريخ لا تُحتسب")
    status = models.CharField(max_length=8, choices=STATUSES, default="active")
    final_signed_at = models.DateTimeField(null=True, blank=True)
    final_signed_name = models.CharField(max_length=150, blank=True)
    final_summary = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date", "-id"]

    @property
    def supervisor_name(self):
        return self.supervisor.name if self.supervisor_id else self.ext_name

    @property
    def supervisor_email(self):
        return self.supervisor.email if self.supervisor_id else self.ext_email


class FieldworkEntry(models.Model):
    """ساعات يوم: عمل مباشر أو غير مباشر (بلا حضور المشرف)، أو إشراف فردي أو جماعي."""
    KINDS = [("direct", "أ. عمل مباشر مع العميل (بلا حضور المشرف)"), ("indirect", "ب. عمل غير مباشر: تقييم، خطط، بيانات، تدريب (بلا حضور المشرف)"),
             ("sup_ind", "ج. إشراف فردي"), ("sup_group", "د. إشراف جماعي")]
    contract = models.ForeignKey(FieldworkContract, on_delete=models.CASCADE, related_name="entries")
    date = models.DateField("التاريخ", default=date.today)
    start_time = models.TimeField("من", null=True, blank=True)
    minutes = models.PositiveSmallIntegerField("المدة (دقيقة)")
    kind = models.CharField("النوع", max_length=10, choices=KINDS)
    live = models.BooleanField("حضوري أو مباشر بالفيديو", default=True)
    observation = models.BooleanField("تضمّن ملاحظة المرشح أثناء العمل", default=False)
    activity = models.CharField("النشاط", max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "start_time", "id"]

    SHORT = {"direct": "أ. مباشر", "indirect": "ب. غير مباشر", "sup_ind": "ج. إشراف فردي", "sup_group": "د. إشراف جماعي"}

    @property
    def is_supervision(self):
        return self.kind in ("sup_ind", "sup_group")

    @property
    def kind_short(self):
        return self.SHORT.get(self.kind, self.kind)


class FieldworkPeriod(models.Model):
    """فترة إشراف (حتى 30 يوماً): يرفعها المرشح، ويراجعها المشرف ويقيّمها ويوقّعها فتُقفل."""
    STATUSES = [("draft", "قيد التسجيل"), ("submitted", "بانتظار توقيع المشرف"), ("returned", "أُعيدت للتصحيح"), ("signed", "موقّعة")]
    RATINGS = [("satisfactory", "مُرضٍ"), ("needs_improvement", "يحتاج تحسيناً"), ("unsatisfactory", "غير مُرضٍ")]
    contract = models.ForeignKey(FieldworkContract, on_delete=models.CASCADE, related_name="periods")
    start = models.DateField("من")
    end = models.DateField("إلى")
    status = models.CharField(max_length=10, choices=STATUSES, default="draft")
    rating = models.CharField("تقييم الأداء", max_length=20, choices=RATINGS, blank=True)
    rating_notes = models.TextField("ملاحظات المشرف", blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    signed_name = models.CharField(max_length=150, blank=True)
    signed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    signed_ip = models.GenericIPAddressField(null=True, blank=True)
    summary = models.JSONField(default=dict, blank=True, help_text="لقطة الأرقام وقت التوقيع")

    class Meta:
        ordering = ["start"]

    @property
    def locked(self):
        return self.status in ("submitted", "signed")


class FieldworkFile(models.Model):
    """مرفق: عقد الإشراف الموقّع، أو النموذج الرسمي الموقّع لفترة، أو أي مستند داعم. يُحفظ في قاعدة البيانات."""
    KINDS = [("contract", "عقد الإشراف الموقّع"), ("log", "نموذج الفترة الرسمي الموقّع"), ("final", "نموذج التحقق النهائي"),
             ("coursework", "شهادة المقررات"), ("other", "مستند آخر")]
    contract = models.ForeignKey(FieldworkContract, on_delete=models.CASCADE, related_name="files")
    period = models.ForeignKey(FieldworkPeriod, null=True, blank=True, on_delete=models.CASCADE, related_name="files")
    kind = models.CharField("نوع المرفق", max_length=12, choices=KINDS, default="other")
    title = models.CharField("العنوان", max_length=150)
    mime = models.CharField(max_length=60)
    size = models.PositiveIntegerField(default=0)
    data = models.BinaryField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
