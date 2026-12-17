"""الشبكة المهنية لأخصائيي التأهيل."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import geo
from . import network as N
from . import permissions as P
from .access import audit, platform_required
from . import network_terms as T
from .models import ABA_BOARDS, ABA_CREDENTIALS, ABA_SUPERVISORY, DISCIPLINES, Credential, ProProfile


def _multi(label, choices, help_text=""):
    return forms.MultipleChoiceField(label=label, choices=choices, required=False, help_text=help_text,
                                     widget=forms.CheckboxSelectMultiple(attrs={"class": "chkgrid"}))


class ProfileForm(forms.ModelForm):
    degrees = _multi("المؤهل العلمي", T.DEGREES)
    major = forms.ChoiceField(label="التخصص الأكاديمي", choices=[("", "—")] + T.MAJORS, required=False)
    scopes = _multi("مجال العمل", T.SCOPES)
    interests = _multi("الاهتمامات المهنية", T.INTERESTS)
    populations = _multi("الفئات التي أعمل معها", T.POPULATIONS)

    class Meta:
        model = ProProfile
        fields = ["headline", "discipline", "employers", "bio", "country", "city", "years", "degrees", "major", "scopes",
                  "interests", "populations", "languages", "links", "open_to_work", "offers_supervision", "visibility",
                  "show_stats", "show_contact"]
        labels = {"headline": "المسمى الوظيفي"}
        widgets = {"bio": forms.Textarea(attrs={"rows": 5, "maxlength": 1500,
                                                "placeholder": "خبرتك، والفئات التي تعمل معها، وأساليبك، وما يميزك."}),
                   "visibility": forms.RadioSelect,
                   "links": forms.Textarea(attrs={"rows": 2, "dir": "ltr", "placeholder": "https://www.linkedin.com/in/…"})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from .forms import set_country
        self.fields["country"].widget = forms.Select(choices=geo.country_choices(), attrs={"data-country": "1"})
        set_country(self, (self.data.get("country") if self.is_bound else None) or self.instance.country)
        self.fields["city"].required = False

    def clean(self):
        from .forms import clean_geo
        d = super().clean()
        if d.get("country") not in geo.COUNTRIES:
            d["country"] = geo.DEFAULT
        return clean_geo(self, d)


class CredentialForm(forms.ModelForm):
    class Meta:
        model = Credential
        fields = ["kind", "aba_code", "title", "issuer", "year", "expires_on", "number", "verify_url"]
        widgets = {"verify_url": forms.URLInput(attrs={"dir": "ltr", "placeholder": "https://"}),
                   "number": forms.TextInput(attrs={"dir": "ltr"}),
                   "expires_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["title"].required = False
        self.fields["aba_code"].choices = [("", "— ليست اعتماداً في تحليل السلوك —")] + list(ABA_CREDENTIALS)

    def clean(self):
        d = super().clean()
        code = d.get("aba_code")
        if code:
            board = next((b for b, codes in ABA_BOARDS.items() if code in codes), "")
            d["title"] = d.get("title") or code if code != "LOCAL" else d.get("title")
            d["issuer"] = d.get("issuer") or board
            if d.get("kind") == "course":
                d["kind"] = "cert"
        if not d.get("title"):
            self.add_error("title", "اكتب اسم الشهادة.")
        return d


ABA_GROUPS = [("any", "أي اعتماد في تحليل السلوك"), ("supervisor", "مؤهَّل للإشراف (BCBA، QBA، IBA…)"),
              ("BACB", "أي اعتماد من BACB"), ("QABA", "أي اعتماد من QABA"), ("IBAO", "أي اعتماد من IBAO")]


def aba_filter(qs, f):
    """بحث مفلتر باعتمادات تحليل السلوك: الاعتماد نفسه، وتوثيقه، وصلاحيته، في شرط واحد على الشهادة نفسها."""
    from django.utils import timezone
    want = f.get("aba") or ""
    if not want:
        return qs
    if want == "any":
        cond = Q(credentials__aba_code__gt="")
    elif want == "supervisor":
        cond = Q(credentials__aba_code__in=ABA_SUPERVISORY)
    elif want in ABA_BOARDS:
        cond = Q(credentials__aba_code__in=ABA_BOARDS[want])
    elif want in dict(ABA_CREDENTIALS):
        cond = Q(credentials__aba_code=want)
    else:
        return qs
    if f.get("aba_verified"):
        cond &= Q(credentials__status="verified")
    else:
        cond &= ~Q(credentials__status="rejected")
    if f.get("aba_valid"):
        cond &= Q(credentials__expires_on__isnull=True) | Q(credentials__expires_on__gte=timezone.localdate())
    return qs.filter(cond)


def _aba_ctx():
    return {"aba_groups": ABA_GROUPS, "aba_codes": ABA_CREDENTIALS, "t_degrees": T.DEGREES, "t_majors": T.MAJORS,
            "t_scopes": T.SCOPES, "t_interests": T.INTERESTS, "t_populations": T.POPULATIONS,
            "countries": geo.country_choices()}


ADV_KEYS = ("country", "degree", "major", "scope", "interest", "population", "aba", "aba_verified", "aba_valid")
FILTER_KEYS = ("q", "discipline", "city", "verified", "supervision", "work") + ADV_KEYS


def filter_profiles(qs, f):
    """البحث المتقدم المشروط: كل شرط يُضاف فقط إن اختير (و)."""
    q = (f.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(user__display_name__icontains=q) | Q(headline__icontains=q) | Q(bio__icontains=q)
                       | Q(city__icontains=q) | Q(employers__icontains=q))
    if f.get("discipline") in dict(DISCIPLINES):
        qs = qs.filter(discipline=f["discipline"])
    if f.get("country") in geo.COUNTRIES:
        qs = qs.filter(country=f["country"])
    if f.get("city"):
        qs = qs.filter(city=f["city"].strip()[:100])
    if f.get("degree") in T.LABELS["degrees"]:
        qs = qs.filter(degrees__contains=[f["degree"]])
    if f.get("major") in T.LABELS["majors"]:
        qs = qs.filter(major=f["major"])
    for key, field, kind in (("scope", "scopes", "scopes"), ("interest", "interests", "interests"),
                             ("population", "populations", "populations")):
        if f.get(key) in T.LABELS[kind]:
            qs = qs.filter(**{f"{field}__contains": [f[key]]})
    if f.get("verified"):
        qs = qs.filter(credentials__status="verified", credentials__kind__in=("cert", "license", "degree"))
    if f.get("work"):
        qs = qs.filter(open_to_work=True)
    if f.get("supervision"):
        qs = qs.filter(offers_supervision=True)
    return aba_filter(qs, f).distinct()


def order_people(qs):
    """المميز أولاً (ما دام ساري المفعول)، ثم المؤسسون، ثم الأحدث تحديثاً."""
    from django.db.models import Case, IntegerField, When
    from django.utils import timezone
    today = timezone.localdate()
    return qs.annotate(prem=Case(When(Q(is_featured=True) & (Q(premium_until__isnull=True) | Q(premium_until__gte=today)), then=1),
                                 default=0, output_field=IntegerField())).order_by("-prem", "founder_no", "-updated_at")


def _recent_views(p):
    """للملف المميز: المراكز التي زارت الملف آخر 30 يوماً."""
    if not p.is_premium:
        return None
    from datetime import timedelta
    from django.utils import timezone
    rows = (p.views.filter(day__gte=timezone.localdate() - timedelta(days=30)).exclude(center=None)
            .select_related("center").order_by("-day"))
    seen, out = set(), []
    for r in rows:
        if r.center_id not in seen:
            seen.add(r.center_id)
            out.append(r)
    return out[:20]


def _staff(request):
    if not N.eligible(request.user):
        raise PermissionDenied("الشبكة المهنية للأخصائيين والمشرفين ومديري المراكز.")


def _can_contact(request):
    return request.user.is_authenticated and (request.user.is_platform or P.has_feature(request.center, "network_hire"))


@login_required
def home(request):
    _staff(request)
    me = N.profile_for(request.user)
    qs = (ProProfile.objects.filter(user__is_active=True).exclude(visibility="hidden").exclude(pk=me.pk)
          .select_related("user", "user__center").prefetch_related("credentials"))
    f = request.GET
    people = list(order_people(filter_profiles(qs, f))[:60])
    cities = sorted(set(ProProfile.objects.exclude(visibility="hidden").exclude(city="").values_list("city", flat=True)))
    return render(request, "core/network_home.html", {
        "me": me, "done": N.completion(me), "my_stats": N.stats(request.user), "people": people, "f": f,
        "disciplines": DISCIPLINES, "cities": cities, "founders_left": N.founders_left(), "nav": "network",
        "founders_limit": N.FOUNDERS_LIMIT, "can_contact": _can_contact(request), **_aba_ctx(),
        "views": _recent_views(me), "adv_open": any(f.get(k) for k in ADV_KEYS)})


@login_required
def edit(request):
    _staff(request)
    me = N.profile_for(request.user)
    form = ProfileForm(request.POST or None, instance=me)
    cform = CredentialForm(request.POST or None if request.POST.get("action") == "cred" else None, prefix="c")
    if request.method == "POST":
        act = request.POST.get("action")
        if act == "profile" and form.is_valid():
            form.save()
            messages.success(request, "حُفظ ملفك المهني.")
            return redirect("network_edit")
        if act == "cred" and cform.is_valid():
            c = cform.save(commit=False)
            c.profile = me
            c.save()
            audit(request, "credential_add", me.user, c.title)
            messages.success(request, "أُضيفت الشهادة، وستظهر شارة «موثّق» بعد مراجعتها.")
            return redirect("/network/me/#creds")
        if act == "premium_request" and not me.is_premium:
            from django.utils import timezone
            from .models import User
            me.premium_requested_at = timezone.now()
            me.save(update_fields=["premium_requested_at"])
            try:
                from .services import notify
                for u in User.objects.filter(role="platform", is_active=True):
                    notify(u, f"طلب ترقية إلى الملف المميز: {me.user.name}", "/platform/network/verify/#premium")
            except Exception:
                pass
            messages.success(request, "وصل طلب الترقية لفريق أبعاد، وسنتواصل معك.")
            return redirect("/network/me/#tiers")
        if act == "cred_delete":
            me.credentials.filter(pk=request.POST.get("cid")).delete()
            messages.success(request, "حُذفت الشهادة.")
            return redirect("/network/me/#creds")
    from .geo import js_data
    return render(request, "core/network_edit.html", {"form": form, "cform": cform, "me": me, "done": N.completion(me),
                                                      "views": _recent_views(me),
                                                      "creds": me.credentials.all(), "geo_json": js_data(), "nav": "network"})


def profile(request, slug):
    p = get_object_or_404(ProProfile.objects.select_related("user", "user__center"), slug=slug)
    if not N.can_view(p, request.user):
        if not request.user.is_authenticated and p.visibility == "members":
            return redirect(f"/login/?next=/p/{slug}/")
        raise Http404
    member = request.user.is_authenticated and (request.user.is_platform or N.eligible(request.user))
    own = request.user.is_authenticated and request.user.pk == p.user_id
    if member and not own and request.center and request.center != getattr(p.user, "center", None):
        from django.utils import timezone
        from .models import ProfileView
        ProfileView.objects.get_or_create(profile=p, center=request.center, day=timezone.localdate())
    st = N.stats(p.user) if (p.show_stats and member) or own else None
    contact = own or (p.show_contact and _can_contact(request))
    return render(request, "core/network_profile.html", {
        "p": p, "creds": p.credentials.exclude(status="rejected"), "st": st, "member": member, "own": own,
        "contact": contact, "nav": "network", "public_view": not request.user.is_authenticated,
        "deg_labels": T.labels("degrees", p.degrees), "major_labels": T.labels("majors", [p.major]),
        "scope_labels": T.labels("scopes", p.scopes), "pop_labels": T.labels("populations", p.populations),
        "int_labels": T.labels("interests", p.interests),
        "abs_url": request.build_absolute_uri(f"/p/{p.slug}/"),
        **_social(p, request.user)})


def _social(p, user):
    from .views_social import profile_ctx
    return profile_ctx(p, user)


@platform_required
def verify_queue(request):
    if request.method == "POST" and request.POST.get("action") in ("premium_grant", "premium_revoke"):
        from datetime import timedelta
        from django.utils import timezone
        p = get_object_or_404(ProProfile, slug=(request.POST.get("slug") or "").strip().rstrip("/").split("/")[-1])
        if request.POST["action"] == "premium_grant":
            months = int(request.POST.get("months") or 0)
            p.is_featured = True
            p.premium_until = None if months == 0 else timezone.localdate() + timedelta(days=30 * months)
            p.premium_requested_at = None
            msg = f"مُنح {p.user.name} الملف المميز" + ("" if months == 0 else f" لمدة {months} شهراً") + "."
            try:
                from .services import notify
                notify(p.user, "🎉 فُعّل لك الملف المميز في الشبكة المهنية.", "/network/me/#tiers")
            except Exception:
                pass
        else:
            p.is_featured, p.premium_until = False, None
            msg = f"أُلغي الملف المميز لـ {p.user.name}."
        p.save()
        messages.success(request, msg)
        return redirect("/platform/network/verify/#premium")
    if request.method == "POST":
        c = get_object_or_404(Credential, pk=request.POST.get("cid"))
        ok = request.POST.get("action") == "verify"
        founder = N.verify(c, request.user, ok, request.POST.get("note", ""))
        messages.success(request, ("وُثّقت الشهادة" if ok else "رُفض التوثيق") + (" · أصبح عضواً مؤسساً" if founder else "") + ".")
        try:
            from .services import notify
            notify(c.profile.user, (f"وُثّقت شهادتك «{c.title}» وظهرت شارة «موثّق» في ملفك المهني."
                                    + (f" 🎉 أنت العضو المؤسس رقم {c.profile.founder_no}." if founder else "")) if ok else
                   f"لم نتمكن من توثيق «{c.title}»." + (f" {c.review_note}" if c.review_note else ""), "/network/me/#creds")
        except Exception:
            pass
        return redirect("platform_network_verify")
    pending = Credential.objects.filter(status="pending").select_related("profile__user", "profile__user__center")
    recent = Credential.objects.exclude(status="pending").select_related("profile__user", "reviewed_by").order_by("-reviewed_at")[:30]
    requests_ = ProProfile.objects.exclude(premium_requested_at=None).select_related("user").order_by("-premium_requested_at")
    premiums = order_people(ProProfile.objects.filter(is_featured=True).select_related("user"))[:100]
    return render(request, "core/network_verify.html", {"pending": pending, "recent": recent, "nav": "platform",
                                                        "requests": requests_, "premiums": premiums,
                                                        "founders_left": N.founders_left()})


def public_home(request):
    """صفحة الشبكة العامة: يتصفحها الزائر دون تسجيل، وتظهر فيها الملفات العامة فقط."""
    member = request.user.is_authenticated and (request.user.is_platform or N.eligible(request.user))
    base = ProProfile.objects.filter(user__is_active=True)
    visible = base.filter(visibility__in=("public", "members") if member else ("public",))
    qs = visible.select_related("user").prefetch_related("credentials")
    f = request.GET
    q = (f.get("q") or "").strip()[:80]
    disc = f.get("discipline") if f.get("discipline") in dict(DISCIPLINES) else ""
    city = (f.get("city") or "").strip()[:100]
    people = list(order_people(filter_profiles(qs, f))[:48])
    shown = base.exclude(visibility="hidden")
    stats = {"members": shown.count(),
             "verified": shown.filter(credentials__status="verified", credentials__kind__in=("cert", "license", "degree")).distinct().count(),
             "founders_left": N.founders_left(), "supervisors": shown.filter(offers_supervision=True).count(),
             "aba": shown.filter(credentials__status="verified", credentials__aba_code__gt="").distinct().count()}
    cities = sorted(set(visible.exclude(city="").values_list("city", flat=True)))
    title = "الشبكة المهنية لأخصائيي التأهيل"
    if disc or city:
        title = " ".join(x for x in [("أخصائيو " + dict(DISCIPLINES)[disc]) if disc else "أخصائيو التأهيل", ("في " + city) if city else ""] if x)
    aba = f.get("aba") or ""
    if aba in dict(ABA_CREDENTIALS) and aba != "LOCAL":
        title = f"حاملو اعتماد {aba} في تحليل السلوك" + (f" في {city}" if city else "")
    elif aba == "supervisor":
        title = "محللو سلوك مؤهَّلون للإشراف" + (f" في {city}" if city else "")
    me = N.profile_for(request.user, create=False) if member and not request.user.is_platform else None
    return render(request, "core/network_public.html", {
        "people": people, "stats": stats, "f": f, "q": q, "disc": disc, "city": city, "cities": cities,
        "disciplines": DISCIPLINES, "member": member, "me": me, "page_title": title,
        "founders_limit": N.FOUNDERS_LIMIT, **_aba_ctx(), "adv_open": any(f.get(k) for k in ADV_KEYS),
        "filtered": any(f.get(k) for k in FILTER_KEYS)})
