from django import forms
from django.db.models import Q
from django.contrib.auth.password_validation import validate_password

from . import permissions as P
from .models import (BehaviorPlan, Branch, Center, Child, DevelopmentalHistory, Diagnosis, IEP, ServiceRecord, Skill, SkillDomain,
                     User)

DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class PhoneInput(forms.TextInput):
    """حقل جوال يظهر قبله مفتاح دولة المركز (+966) ويُكتب فيه الرقم المحلي فقط."""
    template_name = "core/widgets/phone.html"
    input_type = "tel"

    def __init__(self, attrs=None, country=None, multi=False):
        base = {"inputmode": "tel", "autocomplete": "tel", "placeholder": "5XXXXXXXX", "dir": "ltr"}
        super().__init__({**base, **(attrs or {})})
        self.country, self.multi = country, multi

    def format_value(self, value):
        from . import geo
        if not value:
            return None
        if self.multi:
            return " · ".join(geo.local_part(p, self.country) for p in str(value).split(" · "))
        return geo.local_part(str(value), self.country)

    def get_context(self, name, value, attrs):
        from . import geo
        ctx = super().get_context(name, value, attrs)
        ctx["widget"]["dial"] = geo.dial(self.country)
        return ctx


def set_country(form, code):
    """يضبط مفتاح الدولة لكل حقول الجوال في النموذج، وقائمة المدن إن وُجدت."""
    from . import geo
    form.country = code if code in geo.COUNTRIES else geo.DEFAULT
    for name in getattr(form, "phone_fields", ()):
        if name in form.fields:
            w = form.fields[name].widget
            if not isinstance(w, PhoneInput):
                w = form.fields[name].widget = PhoneInput(country=form.country, multi=name == "phones")
            w.country = form.country
    if "city" in form.fields:
        cur = form.data.get(form.add_prefix("city")) if form.is_bound else (form.initial.get("city") or getattr(getattr(form, "instance", None), "city", ""))
        form.fields["city"].widget = forms.Select(choices=geo.city_choices(form.country, cur if cur != geo.OTHER else ""),
                                                  attrs={"data-city": "1"})
        form.fields.setdefault("city_other", forms.CharField(label="اسم المدينة", required=False, max_length=100,
                                                             widget=forms.TextInput(attrs={"data-city-other": "1", "placeholder": "اكتب اسم المدينة"})))
        # المدينة الأخرى تظهر بعد حقل المدينة مباشرة
        keys = list(form.fields)
        keys.remove("city_other")
        keys.insert(keys.index("city") + 1, "city_other")
        form.fields = {k: form.fields[k] for k in keys}


def clean_geo(form, cleaned):
    from . import geo
    if "country" in form.fields:
        if cleaned.get("country") not in geo.COUNTRIES:
            cleaned["country"] = getattr(getattr(form, "instance", None), "country", None) or geo.DEFAULT
    code = cleaned.get("country") or getattr(form, "country", None)
    if "city" in form.fields:
        c = (cleaned.get("city") or "").strip()
        if c == geo.OTHER:
            c = (cleaned.get("city_other") or "").strip()
            if not c:
                form.add_error("city_other", "اكتب اسم المدينة.")
        cleaned["city"] = c[:100]
    for name in getattr(form, "phone_fields", ()):
        if name in cleaned and cleaned.get(name):
            try:
                cleaned[name] = geo.normalize(cleaned[name], code, multi=name == "phones")
            except ValueError:
                form.add_error(name, f"رقم غير صحيح. اكتبه بدون مفتاح الدولة، مثل 5XXXXXXXX (المفتاح +{geo.dial(code)}).")
    return cleaned


class ChildForm(forms.ModelForm):
    class Meta:
        model = Child
        fields = ["name", "code", "birth_date", "gender", "diagnosis", "school", "guardian_name", "guardian_phone", "branch", "therapists", "parents", "notes", "is_active"]
        widgets = {"birth_date": DATE, "therapists": forms.CheckboxSelectMultiple, "parents": forms.CheckboxSelectMultiple, "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *a, center=None, **kw):
        super().__init__(*a, **kw)
        self.fields["therapists"].queryset = User.objects.filter(center=center, role__in=["therapist", "supervisor", "center_admin"])
        self.fields["parents"].queryset = User.objects.filter(center=center, role="parent")
        self.fields["therapists"].label = "الأخصائيون المسؤولون"
        self.fields["therapists"].help_text = ("المسؤول عن الطفل: يتابع حالته ويُعدّ تقييمه وتقاريره وتصله تنبيهاته. "
                                               "الاطلاع على الملف يحدده «يرى كل أطفال المركز» في حساب الموظف.")
        self.fields["parents"].help_text = "حسابات أولياء الأمور التي تطّلع على تقدم الطفل"
        if center is not None and P.has_feature(center, "multi_branch"):
            self.fields["branch"].queryset = Branch.objects.filter(center=center)
        else:
            self.fields.pop("branch")


class IEPForm(forms.ModelForm):
    MODES = [("dated", "بتاريخ بداية ونهاية — مناسب للمدارس ومراكز الرعاية النهارية"),
             ("open", "بدون تاريخ نهاية — مناسب للعيادات والجلسات المنزلية")]
    mode = forms.ChoiceField(label="نوع الخطة", choices=MODES, widget=forms.RadioSelect, initial="open")

    class Meta:
        model = IEP
        fields = ["mode", "start_date", "end_date", "notes"]
        widgets = {"start_date": DATE, "end_date": DATE, "notes": forms.Textarea(attrs={"rows": 2})}

    def clean(self):
        c = super().clean()
        if c.get("mode") == "open":
            c["end_date"] = None
        elif not c.get("end_date"):
            self.add_error("end_date", "حدد تاريخ النهاية أو اختر الخطة المفتوحة")
        elif c.get("start_date") and c["end_date"] < c["start_date"]:
            self.add_error("end_date", "تاريخ النهاية قبل البداية")
        return c


class BehaviorPlanForm(forms.ModelForm):
    fn = forms.MultipleChoiceField(label="الوظيفة", required=False, widget=forms.CheckboxSelectMultiple,
                                   choices=[("att", "الانتباه"), ("esc", "الهروب/التجنب"), ("tan", "الحصول على شيء ملموس"), ("sen", "حسي/آلي")])

    class Meta:
        model = BehaviorPlan
        exclude = ["child", "status", "approved_by", "approved_at", "updated_by", "functions"]
        widgets = {
            "intervention_start": DATE, "goal_date": DATE, "review_date": DATE,
            **{f: forms.Textarea(attrs={"rows": 3}) for f in ["definition", "examples", "baseline_summary", "fba_summary", "goal_text", "antecedent_strategies", "replacement_behavior", "consequence_strategies", "reinforcers", "crisis_plan", "team"]},
        }

    def __init__(self, *a, child=None, **kw):
        self.child = child
        super().__init__(*a, **kw)
        if self.instance and self.instance.pk:
            self.fields["fn"].initial = self.instance.function_list
        self.fields["behavior"].widget.attrs["list"] = "behavior-names"

    def clean_behavior(self):
        b = (self.cleaned_data.get("behavior") or "").strip()
        child = self.child or (self.instance.child if self.instance and self.instance.child_id else None)
        if child and child.behavior_plans.filter(behavior=b).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("لهذا السلوك خطة خاصة به بالفعل. لكل سلوك مستهدف خطة واحدة.")
        return b


LOGO_TYPES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp"}
LOGO_MAX = 400 * 1024


class CenterSettingsForm(forms.ModelForm):
    logo_file = forms.FileField(label="شعار المركز", required=False,
                                help_text="PNG أو JPG أو WebP، بحد أقصى 400 كيلوبايت. يظهر في رأس كل التقارير المطبوعة.",
                                widget=forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}))
    remove_logo = forms.BooleanField(label="إزالة الشعار الحالي", required=False)

    class Meta:
        model = Center
        fields = ["name", "prefix", "country", "city", "phones", "phone2", "website", "rights_text", "terms_url", "notice_hours", "ai_enabled"]
        widgets = {"prefix": forms.TextInput(attrs={"dir": "ltr", "placeholder": "7D", "style": "max-width:140px;text-transform:uppercase"})}

    phone_fields = ("phones", "phone2")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from . import geo
        self.fields["country"].widget = forms.Select(choices=geo.country_choices(), attrs={"data-country": "1"})
        self.fields["country"].required = False
        set_country(self, (self.data.get("country") if self.is_bound else None) or self.instance.country)
        from . import ai
        if not ai.available():
            self.fields.pop("ai_enabled", None)
        self.fields["notice_hours"].required = False
        if self.instance.pk and self.instance.account_type != "center":
            self.fields["name"].label = "اسمك كما يظهر في رأس التقارير"

    def clean(self):
        return clean_geo(self, super().clean())

    def clean_notice_hours(self):
        v = self.cleaned_data.get("notice_hours")
        return 24 if v is None else min(v, 168)

    def clean_prefix(self):
        import re
        p = (self.cleaned_data.get("prefix") or "").strip().upper()
        if not p:
            return None
        if not re.fullmatch(r"[A-Z0-9]{2,6}", p):
            raise forms.ValidationError("الرمز من 2 إلى 6 حروف إنجليزية أو أرقام بدون مسافات أو شرطات، مثل 7D.")
        return p

    def clean_logo_file(self):
        f = self.cleaned_data.get("logo_file")
        if not f:
            return None
        if f.size > LOGO_MAX:
            raise forms.ValidationError("حجم الشعار أكبر من 400 كيلوبايت. صغّر الصورة ثم أعد رفعها.")
        data = f.read()
        mime = next((m for sig, m in LOGO_TYPES.items() if data.startswith(sig)), None)
        if mime == "image/webp" and data[8:12] != b"WEBP":
            mime = None
        if not mime:
            raise forms.ValidationError("الملف ليس صورة PNG أو JPG أو WebP.")
        import base64
        return f"data:{mime};base64," + base64.b64encode(data).decode()

    def save(self, commit=True):
        c = super().save(commit=False)
        if self.cleaned_data.get("logo_file"):
            c.logo = self.cleaned_data["logo_file"]
        elif self.cleaned_data.get("remove_logo"):
            c.logo = ""
        if commit:
            c.save()
        return c


class CenterAdminForm(forms.ModelForm):
    class Meta:
        model = Center
        fields = ["account_type", "plan", "name", "country", "city", "phones", "phone2", "website", "rights_text", "max_children", "max_staff", "subscription_ends", "is_active",
                  "referred_by"]
        widgets = {"subscription_ends": DATE}
        help_texts = {"referred_by": "عند أول اشتراك مدفوع (المحترف أو المؤسسات) يحصل المركزان على مكافأة الإحالة تلقائياً."}

    phone_fields = ("phones", "phone2")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from . import geo
        self.fields["country"].widget = forms.Select(choices=geo.country_choices(), attrs={"data-country": "1"})
        self.fields["country"].required = False
        self.fields["account_type"].required = False
        self.fields["account_type"].label = "نوع الحساب"
        self.fields["account_type"].widget.attrs["data-acct"] = "1"
        self.fields["plan"].help_text = "تظهر الباقات المتاحة لنوع الحساب المختار."
        self.fields["name"].required = False
        self.fields["name"].label = "اسم المركز"
        self.fields["name"].help_text = "للأخصائي المستقل لا يُطلب: يُستخدم اسمه."
        set_country(self, (self.data.get("country") if self.is_bound else None) or self.instance.country)
        f = self.fields["referred_by"]
        f.queryset = Center.objects.exclude(pk=self.instance.pk) if self.instance.pk else Center.objects.all()
        f.empty_label = "— لا أحد —"
        if self.instance.pk and self.instance.referral_rewarded_at:
            f.disabled = True
            f.help_text = f"صُرفت مكافأة الإحالة في {self.instance.referral_rewarded_at}."

    def clean_account_type(self):
        return self.cleaned_data.get("account_type") or self.instance.account_type or "center"

    def clean(self):
        from . import permissions as P
        d = clean_geo(self, super().clean())
        kind, plan = d.get("account_type") or "center", d.get("plan")
        if plan and plan not in P.plans_for_type(kind):
            self.add_error("plan", f"باقة «{P.PLANS[plan]['name']}» غير متاحة لنوع الحساب «{dict(P.ACCOUNT_TYPES)[kind]}».")
        if kind != "center":
            # الأخصائي المستقل ومشترك الإشراف بلا اسم مركز: يُستخدم اسم الشخص (يضبطه العرض عند الإنشاء)
            d["name"] = (d.get("name") or "").strip() or self.instance.name or ""
        elif not (d.get("name") or "").strip():
            self.add_error("name", "اكتب اسم المركز.")
        return d


class StaffForm(forms.ModelForm):
    password = forms.CharField(label="كلمة المرور", required=False, widget=forms.PasswordInput, help_text="اتركها فارغة لعدم التغيير. 10 أحرف على الأقل.")

    class Meta:
        model = User
        fields = ["username", "display_name", "email", "phone", "role", "discipline", "branch", "all_children", "approver", "is_active"]

    children = forms.ModelMultipleChoiceField(label="الأطفال المسؤول عنهم", queryset=Child.objects.none(), required=False,
                                              widget=forms.CheckboxSelectMultiple,
                                              help_text="الأخصائي المسؤول عن الطفل يتابع حالته ويُعدّ تقاريره وتصله تنبيهاته. يمكن أيضاً التحديد من ملف كل طفل.")

    phone_fields = ("phone",)

    def __init__(self, *a, allow_platform=False, center=None, country=None, **kw):
        super().__init__(*a, **kw)
        set_country(self, country or getattr(center, "country", None) or getattr(getattr(self.instance, "center", None), "country", None))
        self.fields["approver"] = forms.TypedChoiceField(
            label="صلاحية اعتماد التقارير والخطط", required=False, empty_value=None,
            choices=[("", "حسب الدور (المشرف يعتمد، الأخصائي لا)"), ("1", "يعتمد"), ("0", "لا يعتمد")],
            coerce=lambda v: {"1": True, "0": False}.get(v), help_text="يحددها مدير المركز فقط. مدير المركز يعتمد دائماً.")
        if self.instance.pk and self.instance.approver is not None:
            self.initial["approver"] = "1" if self.instance.approver else "0"
        if center is not None:
            self.fields["children"].queryset = Child.objects.filter(center=center, is_active=True).order_by("name")
            if self.instance.pk:
                self.fields["children"].initial = list(self.instance.assigned_children.filter(center=center).values_list("pk", flat=True))
        else:
            self.fields.pop("children")
        if center is not None and P.has_feature(center, "multi_branch"):
            self.fields["branch"].queryset = Branch.objects.filter(center=center)
            self.fields["branch"].help_text = "المشرف والأخصائي المرتبطان بفرع يريان أطفال فرعهما فقط. فارغ = كل الفروع"
        else:
            self.fields.pop("branch")
        if not allow_platform:
            self.fields["role"].choices = [c for c in User.ROLES if c[0] != "platform"]
        if not self.instance.pk:
            self.fields["password"].required = True
            self.initial.setdefault("all_children", True)  # الافتراضي: يطّلع على كل أطفال المركز

    def clean_password(self):
        p = self.cleaned_data.get("password")
        if p:
            validate_password(p, self.instance)
        return p

    def clean(self):
        return clean_geo(self, super().clean())

    def save(self, commit=True):
        u = super().save(commit=False)
        if self.cleaned_data.get("password"):
            u.set_password(self.cleaned_data["password"])
        if commit:
            u.save()
        return u


class DomainForm(forms.ModelForm):
    skills_text = forms.CharField(label="المهارات (كل مهارة في سطر)", required=False, widget=forms.Textarea(attrs={"rows": 6}))

    class Meta:
        model = SkillDomain
        fields = ["name", "discipline", "order"]


class DevelopmentalHistoryForm(forms.ModelForm):
    class Meta:
        model = DevelopmentalHistory
        exclude = ["child", "updated_by"]
        widgets = {"hearing_test_date": DATE, "vision_test_date": DATE,
                   **{f: forms.Textarea(attrs={"rows": 2}) for f in ["pregnancy_notes", "regression_notes", "sleep_notes",
                                                                    "feeding_notes", "medical_notes", "family_history", "notes"]}}


class DiagnosisForm(forms.ModelForm):
    class Meta:
        model = Diagnosis
        exclude = ["child", "created_by", "source"]
        widgets = {"date": DATE, "notes": forms.Textarea(attrs={"rows": 2})}


class ServiceRecordForm(forms.ModelForm):
    class Meta:
        model = ServiceRecord
        exclude = ["child", "created_by", "source"]
        widgets = {"start_date": DATE, "end_date": DATE, "outcome": forms.Textarea(attrs={"rows": 2})}

    def clean(self):
        c = super().clean()
        if c.get("start_date") and c.get("end_date") and c["end_date"] < c["start_date"]:
            self.add_error("end_date", "تاريخ الانتهاء قبل تاريخ البدء")
        return c


class SignupForm(forms.Form):
    account_type = forms.ChoiceField(label="أنت تسجّل بصفتك", widget=forms.RadioSelect,
                                     error_messages={"required": "اختر: مركز أو أخصائي مستقل."})
    plan = forms.ChoiceField(label="الباقة", widget=forms.RadioSelect, error_messages={"required": "اختر الباقة التي تبدأ بها."})
    center_name = forms.CharField(label="اسم المركز", max_length=200, required=False)
    name = forms.CharField(label="اسمك", max_length=150)
    country = forms.ChoiceField(label="الدولة", required=False)
    city = forms.CharField(label="المدينة", max_length=100, required=False)
    email = forms.EmailField(label="البريد الإلكتروني", widget=forms.EmailInput(attrs={"dir": "ltr", "autocomplete": "email"}))
    phone = forms.CharField(label="رقم الجوال", max_length=30)
    password = forms.CharField(label="كلمة المرور", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                               help_text="10 أحرف على الأقل.")
    agree = forms.BooleanField(label="أوافق على شروط الاستخدام وسياسة الخصوصية", error_messages={"required": "يلزم الموافقة على شروط الاستخدام وسياسة الخصوصية."})
    company = forms.CharField(required=False, widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}))  # فخ للبرامج الآلية

    def clean_email(self):
        e = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(Q(email__iexact=e) | Q(username__iexact=e)).exists():
            raise forms.ValidationError("هذا البريد مسجّل مسبقاً. سجّل الدخول، أو استخدم «نسيت كلمة المرور».")
        return e

    phone_fields = ("phone",)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from . import geo
        from . import permissions as P
        self.fields["account_type"].choices = P.SIGNUP_ACCOUNT_TYPES
        self.fields["plan"].choices = [(k, v["name"]) for k, v in P.PLANS.items() if v.get("for")]
        kind = (self.data.get("account_type") if self.is_bound else self.initial.get("account_type")) or ""
        self.fields["country"].choices = geo.country_choices()
        self.fields["country"].widget = forms.Select(choices=geo.country_choices(), attrs={"data-country": "1"})
        set_country(self, self.data.get("country") if self.is_bound else geo.DEFAULT)
        self.fields["city"].required = True
        self.fields["city"].error_messages["required"] = "اختر المدينة."

    def clean(self):
        from django.contrib.auth.password_validation import validate_password
        from . import geo
        from . import permissions as P
        d = super().clean()
        kind, plan = d.get("account_type"), d.get("plan")
        if kind and plan and kind not in P.PLANS[plan].get("for", ()):
            self.add_error("plan", f"باقة «{P.PLANS[plan]['name']}» متاحة للمراكز فقط. اختر «المحترف» أو «انطلاقة».")
        if kind == "solo":  # الأخصائي المستقل بلا اسم مركز: يُستخدم اسمه
            d["center_name"] = (d.get("name") or "").strip()
        elif kind and not (d.get("center_name") or "").strip():
            self.add_error("center_name", "اكتب اسم المركز.")
        if d.get("country") not in geo.COUNTRIES:
            d["country"] = geo.DEFAULT
        raw = d.get("phone")
        d = clean_geo(self, d)
        ph = d.get("phone")
        if raw and ph and "phone" not in self.errors:
            tail = ph[-9:]
            if User.objects.filter(phone__endswith=tail).exists():
                self.add_error("phone", "رقم الجوال مسجّل مسبقاً بحساب آخر.")
        pw = d.get("password")
        if pw:
            try:
                validate_password(pw, User(username=d.get("email") or "", email=d.get("email") or "", display_name=d.get("name") or ""))
            except forms.ValidationError as e:
                self.add_error("password", e)
        return d