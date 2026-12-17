"""الشبكة المهنية: صفحات الجهات (بموافقة ووثائق وفريق)، والوظائف، والفعاليات."""
import secrets
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import geo
from . import network as N
from . import network_terms as T
from . import permissions as P
from .access import audit, platform_required
from .models import ABA_CREDENTIALS, DISCIPLINES, Event, Job, JobApplication, Organization, OrgDocument, OrgMember, User
from .services import notify

DOC_MAX = 3 * 1024 * 1024
DOC_TYPES = {b"%PDF": ("application/pdf", ".pdf"), b"\x89PNG": ("image/png", ".png"), b"\xff\xd8\xff": ("image/jpeg", ".jpg")}


def _multi(label, choices):
    return forms.MultipleChoiceField(label=label, choices=choices, required=False, widget=forms.CheckboxSelectMultiple)


def _geo_form(form, instance_country):
    from .forms import set_country
    form.fields["country"].widget = forms.Select(choices=geo.country_choices(), attrs={"data-country": "1"})
    set_country(form, (form.data.get("country") if form.is_bound else None) or instance_country)


def _clean_geo(form, d):
    from .forms import clean_geo
    if d.get("country") not in geo.COUNTRIES:
        d["country"] = geo.DEFAULT
    return clean_geo(form, d)


class OrgForm(forms.ModelForm):
    populations = _multi("الفئات المستهدفة", T.POPULATIONS)

    class Meta:
        model = Organization
        fields = ["name", "kind", "sector", "populations", "country", "city", "address", "phone", "email", "website",
                  "founded", "size", "about"]
        widgets = {"about": forms.Textarea(attrs={"rows": 5}), "website": forms.URLInput(attrs={"dir": "ltr"}),
                   "email": forms.EmailInput(attrs={"dir": "ltr"})}

    phone_fields = ("phone",)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        _geo_form(self, self.instance.country)

    def clean(self):
        return _clean_geo(self, super().clean())


class JobForm(forms.ModelForm):
    class Meta:
        model = Job
        fields = ["title", "discipline", "employment", "country", "city", "aba_required", "description", "requirements", "expires_on"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5}), "requirements": forms.Textarea(attrs={"rows": 3}),
                   "expires_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["aba_required"].choices = [("", "— غير مطلوب —")] + list(ABA_CREDENTIALS)
        _geo_form(self, self.instance.country)

    def clean(self):
        return _clean_geo(self, super().clean())


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ["title", "kind", "starts_at", "online", "country", "city", "location", "link", "is_free", "description"]
        widgets = {"starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
                   "description": forms.Textarea(attrs={"rows": 4}), "link": forms.URLInput(attrs={"dir": "ltr"})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["starts_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        _geo_form(self, self.instance.country)

    def clean_starts_at(self):
        v = self.cleaned_data["starts_at"]
        if v and v < timezone.now() - timedelta(hours=1):
            raise forms.ValidationError("اختر موعداً قادماً.")
        return v

    def clean(self):
        return _clean_geo(self, super().clean())


# ----------------------------------------------------------------- صلاحيات
def _staff(request):
    if not N.eligible(request.user):
        raise PermissionDenied("الشبكة المهنية للأخصائيين والمشرفين ومديري المراكز.")


def is_org_admin(user, org):
    return user.is_authenticated and (org.owner_id == user.pk or org.members.filter(user=user, status="approved", is_admin=True).exists())


def can_post_jobs(org):
    """الوظائف للجهة المعتمدة المميزة، أو لجهة مالكها في مركز مشترك في أبعاد بباقة فيها التوظيف."""
    return org.status == "approved" and (org.is_premium or P.has_feature(getattr(org.owner, "center", None), "network_hire"))


def can_post_events(org):
    return org.status == "approved" and org.is_premium


def _org_for_admin(request, slug):
    org = get_object_or_404(Organization, slug=slug)
    if not (is_org_admin(request.user, org) or request.user.is_platform):
        raise PermissionDenied
    return org


def _slug():
    while True:
        s = "o" + secrets.token_hex(4)
        if not Organization.objects.filter(slug=s).exists():
            return s


# ----------------------------------------------------------------- العامة
def _org_filter(qs, f):
    if f.get("kind") in dict(Organization.KINDS):
        qs = qs.filter(kind=f["kind"])
    if f.get("country") in geo.COUNTRIES:
        qs = qs.filter(country=f["country"])
    if f.get("city"):
        qs = qs.filter(city=f["city"].strip()[:100])
    if f.get("population") in T.LABELS["populations"]:
        qs = qs.filter(populations__contains=[f["population"]])
    q = (f.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(about__icontains=q) | Q(city__icontains=q))
    return qs


def _premium_first(qs):
    from django.db.models import Case, IntegerField, When
    today = timezone.localdate()
    return qs.annotate(prem=Case(When(Q(is_featured=True) & (Q(premium_until__isnull=True) | Q(premium_until__gte=today)), then=1),
                                 default=0, output_field=IntegerField())).order_by("-prem", "name")


def orgs_public(request):
    f = request.GET
    base = Organization.objects.filter(status="approved")
    orgs = list(_premium_first(_org_filter(base, f))[:60])
    return render(request, "core/orgs_public.html", {
        "orgs": orgs, "f": f, "kinds": Organization.KINDS, "t_populations": T.POPULATIONS, "countries": geo.country_choices(),
        "cities": sorted(set(base.exclude(city="").values_list("city", flat=True))), "nav": "network",
        "filtered": any(f.get(k) for k in ("q", "kind", "country", "city", "population"))})


def org_page(request, slug):
    org = get_object_or_404(Organization.objects.select_related("owner"), slug=slug)
    admin = is_org_admin(request.user, org)
    if org.status != "approved" and not (admin or (request.user.is_authenticated and request.user.is_platform)):
        raise Http404
    member = request.user.is_authenticated and (request.user.is_platform or N.eligible(request.user))
    mine = org.members.filter(user=request.user).first() if member else None
    team = (org.members.filter(status="approved").select_related("user", "user__pro")
            .order_by("-is_admin", "user__display_name"))
    jobs = org.jobs.filter(is_open=True).filter(Q(expires_on__isnull=True) | Q(expires_on__gte=timezone.localdate()))
    events = org.events.filter(cancelled=False, starts_at__gte=timezone.now() - timedelta(hours=3))
    return render(request, "core/org_page.html", {
        "org": org, "admin": admin, "member": member, "mine": mine, "team": team, "jobs": jobs, "events": events,
        "pops": T.labels("populations", org.populations), "nav": "network", **_social(org, request.user)})


def _social(org, user):
    from .views_social import org_ctx
    return org_ctx(org, user)


@require_POST
@login_required
def org_join(request, slug):
    _staff(request)
    org = get_object_or_404(Organization, slug=slug, status="approved")
    m, created = OrgMember.objects.get_or_create(org=org, user=request.user,
                                                 defaults={"title": (request.POST.get("title") or "")[:120]})
    if request.POST.get("action") == "leave":
        if m.user_id != org.owner_id:
            m.delete()
        messages.success(request, "غادرت فريق الجهة.")
    elif created:
        for u in {org.owner} | {x.user for x in org.members.filter(is_admin=True, status="approved")}:
            notify(u, f"طلب انضمام لفريق «{org.name}» من {request.user.name}.", f"/network/orgs/{org.slug}/#team")
        messages.success(request, "أُرسل طلب الانضمام، ويظهر اسمك في الفريق بعد موافقة الجهة.")
    return redirect("org_page", slug=org.slug)


def _job_filter(qs, f):
    if f.get("discipline") in dict(DISCIPLINES):
        qs = qs.filter(discipline=f["discipline"])
    if f.get("employment") in dict(Job.TYPES):
        qs = qs.filter(employment=f["employment"])
    if f.get("country") in geo.COUNTRIES:
        qs = qs.filter(country=f["country"])
    if f.get("city"):
        qs = qs.filter(city=f["city"].strip()[:100])
    if f.get("aba") in dict(ABA_CREDENTIALS):
        qs = qs.filter(aba_required=f["aba"])
    q = (f.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q) | Q(org__name__icontains=q))
    return qs


def jobs_public(request):
    f = request.GET
    base = (Job.objects.filter(is_open=True, org__status="approved")
            .filter(Q(expires_on__isnull=True) | Q(expires_on__gte=timezone.localdate())).select_related("org"))
    jobs = list(_job_filter(base, f)[:80])
    return render(request, "core/jobs_public.html", {
        "jobs": jobs, "f": f, "disciplines": DISCIPLINES, "types": Job.TYPES, "aba_codes": ABA_CREDENTIALS,
        "countries": geo.country_choices(), "cities": sorted(set(base.exclude(city="").values_list("city", flat=True))),
        "nav": "network", "filtered": any(f.get(k) for k in ("q", "discipline", "employment", "country", "city", "aba"))})


def job_page(request, pk):
    job = get_object_or_404(Job.objects.select_related("org"), pk=pk)
    admin = is_org_admin(request.user, job.org)
    if job.org.status != "approved" and not admin:
        raise Http404
    member = request.user.is_authenticated and N.eligible(request.user)
    applied = member and job.applications.filter(user=request.user).exists()
    if request.method == "POST":
        if not member:
            raise PermissionDenied
        if not job.accepting:
            messages.error(request, "انتهى التقديم على هذه الوظيفة.")
        elif not applied:
            JobApplication.objects.create(job=job, user=request.user, note=(request.POST.get("note") or "")[:1500])
            N.profile_for(request.user)
            for u in {job.org.owner} | {x.user for x in job.org.members.filter(is_admin=True, status="approved")}:
                notify(u, f"متقدّم جديد على «{job.title}»: {request.user.name}.", f"/network/orgs/{job.org.slug}/#jobs")
            messages.success(request, "وصل طلبك للجهة مع رابط ملفك المهني. أكمل ملفك ليزيد حظك.")
        return redirect("job_page", pk=job.pk)
    return render(request, "core/job_page.html", {"job": job, "member": member, "applied": applied, "admin": admin,
                                                  "nav": "network"})


def events_public(request):
    f = request.GET
    qs = (Event.objects.filter(cancelled=False, starts_at__gte=timezone.now() - timedelta(hours=3))
          .filter(Q(org__isnull=True) | Q(org__status="approved")).select_related("org", "organizer"))
    if f.get("kind") in dict(Event.KINDS):
        qs = qs.filter(kind=f["kind"])
    if f.get("online") == "1":
        qs = qs.filter(online=True)
    if f.get("city"):
        qs = qs.filter(city=f["city"].strip()[:100])
    return render(request, "core/events_public.html", {"events": list(qs[:80]), "f": f, "kinds": Event.KINDS, "nav": "network"})


def event_page(request, pk):
    ev = get_object_or_404(Event.objects.select_related("org", "organizer"), pk=pk)
    if ev.org and ev.org.status != "approved" and not is_org_admin(request.user, ev.org):
        raise Http404
    return render(request, "core/event_page.html", {"ev": ev, "nav": "network",
                                                    "own": request.user.is_authenticated and (request.user.pk == ev.organizer_id
                                                                                              or (ev.org and is_org_admin(request.user, ev.org)))})


# ----------------------------------------------------------------- الإدارة
@login_required
def my_orgs(request):
    _staff(request)
    owned = Organization.objects.filter(Q(owner=request.user) | Q(members__user=request.user, members__is_admin=True,
                                                                  members__status="approved")).distinct()
    joined = OrgMember.objects.filter(user=request.user).select_related("org")
    me = N.profile_for(request.user)
    form = OrgForm(request.POST or None, prefix="o") if request.method == "POST" and request.POST.get("action") == "create" else OrgForm(prefix="o")
    if request.method == "POST" and request.POST.get("action") == "create" and form.is_valid():
        org = form.save(commit=False)
        org.owner, org.slug = request.user, _slug()
        org.save()
        OrgMember.objects.create(org=org, user=request.user, status="approved", is_admin=True, title="مالك الصفحة")
        for u in User.objects.filter(role="platform", is_active=True):
            notify(u, f"جهة جديدة بانتظار الموافقة: {org.name}", "/platform/network/orgs/")
        audit(request, "org_create", org)
        messages.success(request, "أُنشئت صفحة الجهة. ارفع وثائقها الرسمية لتسريع الموافقة.")
        return redirect("org_manage", slug=org.slug)
    my_events = Event.objects.filter(organizer=request.user, org__isnull=True).order_by("-starts_at")[:20]
    eform = EventForm(prefix="e")
    if request.method == "POST" and request.POST.get("action") == "event":
        if not me.is_premium:
            raise PermissionDenied("إنشاء الفعاليات الفردية للملف المميز.")
        eform = EventForm(request.POST, prefix="e")
        if eform.is_valid():
            ev = eform.save(commit=False)
            ev.organizer = request.user
            ev.save()
            messages.success(request, "نُشرت الفعالية في صفحة الفعاليات.")
            return redirect("event_page", pk=ev.pk)
    from .geo import js_data
    return render(request, "core/my_orgs.html", {"owned": owned, "joined": joined, "form": form, "eform": eform, "me": me,
                                                 "my_events": my_events, "geo_json": js_data(), "nav": "network"})


def _read_doc(f):
    if not f:
        return None, "اختر ملفاً."
    if f.size > DOC_MAX:
        return None, "حجم الملف أكبر من 3 ميجابايت."
    data = f.read()
    hit = next((v for sig, v in DOC_TYPES.items() if data.startswith(sig)), None)
    if not hit:
        return None, "الملف يجب أن يكون PDF أو صورة PNG أو JPG."
    return (data, hit), None


@login_required
def org_manage(request, slug):
    _staff(request)
    org = _org_for_admin(request, slug)
    form = OrgForm(prefix="o", instance=org)
    jform = JobForm(prefix="j")
    eform = EventForm(prefix="e")
    if request.method == "POST":
        act = request.POST.get("action")
        if act == "edit":
            form = OrgForm(request.POST, prefix="o", instance=org)
            if form.is_valid():
                form.save()
                messages.success(request, "حُفظت بيانات الجهة.")
                return redirect("org_manage", slug=org.slug)
        elif act == "doc":
            res, err = _read_doc(request.FILES.get("file"))
            if err:
                messages.error(request, err)
            elif org.documents.count() >= 10:
                messages.error(request, "الحد الأقصى 10 وثائق.")
            else:
                data, (mime, ext) = res
                title = (request.POST.get("title") or "وثيقة").strip()[:150]
                OrgDocument.objects.create(org=org, title=title, filename=f"{org.slug}-{title[:40]}{ext}", mime=mime,
                                           size=len(data), data=data)
                if org.status == "rejected":
                    org.status = "pending"
                    org.save(update_fields=["status"])
                messages.success(request, "رُفعت الوثيقة.")
            return redirect("/network/orgs/%s/#docs" % org.slug)
        elif act == "doc_delete":
            org.documents.filter(pk=request.POST.get("did")).delete()
            return redirect("/network/orgs/%s/#docs" % org.slug)
        elif act in ("member_approve", "member_remove", "member_admin", "member_unadmin"):
            m = get_object_or_404(OrgMember, pk=request.POST.get("mid"), org=org)
            if m.user_id == org.owner_id and act in ("member_remove", "member_unadmin"):
                messages.error(request, "لا يمكن إزالة مالك الصفحة.")
            elif act == "member_approve":
                m.status = "approved"
                m.save()
                notify(m.user, f"قبلت «{org.name}» انضمامك لفريقها.", f"/pro/o/{org.slug}/")
            elif act == "member_remove":
                m.delete()
            else:
                m.is_admin = act == "member_admin"
                m.save()
            return redirect("/network/orgs/%s/#team" % org.slug)
        elif act == "member_add":
            slug_or = (request.POST.get("profile") or "").strip().rstrip("/").split("/")[-1]
            from .models import ProProfile
            p = ProProfile.objects.filter(slug=slug_or).select_related("user").first()
            if not p:
                messages.error(request, "لم نجد ملفاً مهنياً بهذا الرابط.")
            else:
                m, _ = OrgMember.objects.get_or_create(org=org, user=p.user)
                m.status, m.title = "approved", (request.POST.get("title") or m.title)[:120]
                m.save()
                notify(p.user, f"أضافتك «{org.name}» إلى فريقها في الشبكة المهنية.", f"/pro/o/{org.slug}/")
                messages.success(request, f"أُضيف {p.user.name} إلى الفريق.")
            return redirect("/network/orgs/%s/#team" % org.slug)
        elif act == "job":
            if not can_post_jobs(org):
                raise PermissionDenied
            jform = JobForm(request.POST, prefix="j")
            if jform.is_valid():
                j = jform.save(commit=False)
                j.org, j.created_by = org, request.user
                j.save()
                messages.success(request, "نُشرت الوظيفة.")
                return redirect("/network/orgs/%s/#jobs" % org.slug)
        elif act in ("job_close", "job_open"):
            org.jobs.filter(pk=request.POST.get("jid")).update(is_open=act == "job_open")
            return redirect("/network/orgs/%s/#jobs" % org.slug)
        elif act == "event":
            if not can_post_events(org):
                raise PermissionDenied
            eform = EventForm(request.POST, prefix="e")
            if eform.is_valid():
                ev = eform.save(commit=False)
                ev.org, ev.organizer = org, request.user
                ev.save()
                messages.success(request, "نُشرت الفعالية.")
                return redirect("/network/orgs/%s/#events" % org.slug)
        elif act == "event_cancel":
            org.events.filter(pk=request.POST.get("eid")).update(cancelled=True)
            return redirect("/network/orgs/%s/#events" % org.slug)
    jobs = org.jobs.prefetch_related("applications__user__pro")
    from .geo import js_data
    return render(request, "core/org_manage.html", {
        "org": org, "form": form, "jform": jform, "eform": eform, "docs": org.documents.defer("data"),
        "requests": org.members.filter(status="requested").select_related("user", "user__pro"),
        "team": org.members.filter(status="approved").select_related("user", "user__pro"),
        "jobs": jobs, "events": org.events.order_by("-starts_at")[:30], "can_jobs": can_post_jobs(org),
        "can_events": can_post_events(org), "geo_json": js_data(), "nav": "network"})


def _doc_response(d):
    resp = HttpResponse(bytes(d.data), content_type=d.mime)
    resp["Content-Disposition"] = f'inline; filename="doc-{d.pk}{".pdf" if d.mime.endswith("pdf") else ".jpg" if "jpeg" in d.mime else ".png"}"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'"
    return resp


@login_required
def org_doc(request, slug, did):
    org = _org_for_admin(request, slug)
    return _doc_response(get_object_or_404(OrgDocument, pk=did, org=org))


@platform_required
def orgs_review(request):
    if request.method == "POST":
        org = get_object_or_404(Organization, pk=request.POST.get("oid"))
        act = request.POST.get("action")
        if act in ("approve", "reject"):
            org.status = "approved" if act == "approve" else "rejected"
            org.review_note = (request.POST.get("note") or "")[:300]
            org.reviewed_by, org.reviewed_at = request.user, timezone.now()
            org.save()
            notify(org.owner, f"اعتُمدت صفحة «{org.name}» وأصبحت ظاهرة في الشبكة المهنية." if act == "approve"
                   else f"لم تُعتمد صفحة «{org.name}». {org.review_note}", f"/network/orgs/{org.slug}/")
        elif act in ("premium_grant", "premium_revoke"):
            months = int(request.POST.get("months") or 0)
            org.is_featured = act == "premium_grant"
            org.premium_until = None if (act != "premium_grant" or months == 0) else timezone.localdate() + timedelta(days=30 * months)
            org.save()
        messages.success(request, "تم.")
        return redirect("platform_orgs_review")
    pending = Organization.objects.filter(status="pending").select_related("owner").prefetch_related("documents")
    others = _premium_first(Organization.objects.exclude(status="pending").select_related("owner"))[:100]
    return render(request, "core/orgs_review.html", {"pending": pending, "others": others, "nav": "platform"})


@platform_required
def platform_org_doc(request, did):
    return _doc_response(get_object_or_404(OrgDocument, pk=did))
