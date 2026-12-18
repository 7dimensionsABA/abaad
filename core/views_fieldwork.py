"""سجل الخبرة الميدانية: المرشح يسجّل ساعاته ويرفع كل فترة، والمشرف يراجع ويقيّم ويوقّع (داخل أبعاد أو برابط بالبريد)."""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import fieldwork as F
from . import permissions as P
from .access import audit, requires
from .models import (AuditLog, FieldworkContract, FieldworkEntry, FieldworkFile, FieldworkPeriod, FieldworkTrack, User)
from .views_orgs import _doc_response, _read_doc

STAFF_ROLES = ("therapist", "supervisor", "center_admin")
ATTEST = "أشهد بأن الساعات والأنشطة المسجّلة في هذه الفترة صحيحة، وأنها نُفّذت تحت إشرافي وفق متطلبات البورد."


def _manager(request):
    return P.can(request, "supervision_log")


def _visible(request):
    u = request.user
    qs = FieldworkContract.objects.filter(center=request.center)
    if not _manager(request):
        qs = qs.filter(Q(supervisee=u) | Q(supervisor=u))
    return qs.select_related("track", "supervisee", "supervisor")


def _contract(request, pk):
    return get_object_or_404(_visible(request), pk=pk)


def _ip(request):
    return (request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("REMOTE_ADDR") or "").split(",")[0].strip() or None


# ------------------------------------------------------------------ النماذج
class ContractForm(forms.ModelForm):
    supervisee = forms.ModelChoiceField(queryset=User.objects.none(), label="المرشح", required=False)

    class Meta:
        model = FieldworkContract
        fields = ["supervisee", "track", "supervisor", "ext_name", "ext_email", "ext_phone", "sup_credential", "sup_board", "sup_number",
                  "sup_expires", "start_date", "end_date", "coursework_start"]
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}), "end_date": forms.DateInput(attrs={"type": "date"}),
                   "coursework_start": forms.DateInput(attrs={"type": "date"}), "sup_expires": forms.DateInput(attrs={"type": "date"}),
                   "ext_email": forms.EmailInput(attrs={"dir": "ltr"})}

    def __init__(self, *a, center=None, user=None, manager=False, **kw):
        super().__init__(*a, **kw)
        staff = User.objects.filter(center=center, is_active=True, role__in=STAFF_ROLES).order_by("display_name", "username")
        self.fields["track"].queryset = FieldworkTrack.objects.filter(center=center, is_active=True)
        self.fields["supervisor"].queryset = staff
        self.fields["supervisor"].help_text = "اختره إن كان المشرف من فريق المركز، أو اتركه فارغاً واكتب بيانات المشرف من خارج المركز."
        if manager:
            self.fields["supervisee"].queryset = staff
            self.fields["supervisee"].initial = user
            self.fields["supervisee"].required = True
        else:
            self.fields.pop("supervisee")
        self._user = user

    def clean(self):
        d = super().clean()
        sup, who = d.get("supervisor"), d.get("supervisee") or self._user
        if not sup and not (d.get("ext_name") and d.get("ext_email")):
            raise forms.ValidationError("اختر المشرف من فريق المركز، أو اكتب اسم المشرف من خارج المركز وبريده لتصله روابط التوقيع.")
        if sup and who and sup.pk == who.pk:
            raise forms.ValidationError("لا يمكن أن يشرف المرشح على نفسه.")
        if d.get("end_date") and d.get("start_date") and d["end_date"] < d["start_date"]:
            raise forms.ValidationError("تاريخ نهاية العقد قبل بدايته.")
        return d


class EntryForm(forms.ModelForm):
    class Meta:
        model = FieldworkEntry
        fields = ["date", "start_time", "minutes", "kind", "live", "observation", "activity"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}), "start_time": forms.TimeInput(attrs={"type": "time"}),
                   "minutes": forms.NumberInput(attrs={"min": 5, "max": 720, "step": 5}),
                   "kind": forms.RadioSelect}

    def __init__(self, *a, period=None, **kw):
        super().__init__(*a, **kw)
        self.period = period
        self.fields["live"].help_text = "للإشراف: هل كان حضورياً أو مباشراً بالفيديو"
        if period:
            self.fields["date"].widget.attrs.update({"min": period.start.isoformat(), "max": period.end.isoformat()})

    def clean_minutes(self):
        m = self.cleaned_data["minutes"]
        if not 1 <= m <= 720:
            raise forms.ValidationError("المدة بين دقيقة و12 ساعة.")
        return m

    def clean_date(self):
        d = self.cleaned_data["date"]
        if self.period and not (self.period.start <= d <= self.period.end):
            raise forms.ValidationError(f"التاريخ خارج الفترة المفتوحة ({self.period.start:%Y-%m-%d} إلى {self.period.end:%Y-%m-%d}).")
        return d


class TrackForm(forms.ModelForm):
    class Meta:
        model = FieldworkTrack
        fields = ["name", "total_hours", "min_indirect_pct", "max_direct_pct", "supervision_pct", "pct_base", "period_days", "month_min",
                  "month_max", "max_group_pct", "live_contact_minutes", "window_years", "count_supervision", "require_observation",
                  "notes", "is_active"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}


# ------------------------------------------------------------------ الصفحات
@requires(feature="fieldwork")
def fieldwork_home(request):
    F.ensure_tracks(request.center)
    u = request.user
    qs = _visible(request)
    rows = [{"c": c, "p": F.progress(c), "pending": c.periods.filter(status="submitted").count()} for c in qs]
    return render(request, "core/fieldwork_home.html", {
        "mine": [r for r in rows if r["c"].supervisee_id == u.pk],
        "supervising": [r for r in rows if r["c"].supervisor_id == u.pk],
        "others": [r for r in rows if r["c"].supervisee_id != u.pk and r["c"].supervisor_id != u.pk],
        "manager": _manager(request), "nav": "fieldwork"})


@requires(feature="fieldwork")
def fieldwork_new(request):
    F.ensure_tracks(request.center)
    manager = _manager(request)
    form = ContractForm(request.POST or None, center=request.center, user=request.user, manager=manager)
    if request.method == "POST" and form.is_valid():
        c = form.save(commit=False)
        c.center = request.center
        c.supervisee = form.cleaned_data.get("supervisee") or request.user
        c.save()
        audit(request, "fieldwork_contract", c.supervisee.name, f"{c.track.name} · {c.supervisor_name}")
        F.new_period(c)
        messages.success(request, "✓ أُنشئ عقد الإشراف وفُتحت أول فترة. أرفق العقد الموقّع من «المرفقات».")
        return redirect("fieldwork_contract", pk=c.pk)
    return render(request, "core/form_page.html", {"form": form, "title": "عقد إشراف جديد", "nav": "fieldwork", "back": "fieldwork_home"})


def _contract_ctx(request, c):
    periods = list(c.periods.all().order_by("-start"))
    for p in periods:
        p.s = F.period_summary(p)
        p.entries_list = list(F.period_entries(p))
    op = F.open_period(c)
    return {"c": c, "prog": F.progress(c), "periods": periods, "open": op,
            "entry_form": EntryForm(period=op, initial={"date": min(max(timezone.localdate(), op.start), op.end)} if op else None),
            "files": c.files.select_related("period"), "file_kinds": FieldworkFile.KINDS, "ratings": FieldworkPeriod.RATINGS,
            "is_supervisee": c.supervisee_id == request.user.pk, "is_supervisor": F.can_sign(request.user, c),
            "next_start": F.next_period_start(c), "attest": ATTEST, "nav": "fieldwork"}


@requires(feature="fieldwork")
def fieldwork_contract(request, pk):
    c = _contract(request, pk)
    me = request.user
    if request.method == "POST":
        act = request.POST.get("action")
        mine, sup = c.supervisee_id == me.pk, F.can_sign(me, c)
        p = None
        if request.POST.get("period"):
            p = get_object_or_404(FieldworkPeriod, pk=request.POST["period"], contract=c)
        if act == "entry_add" and mine:
            op = F.open_period(c)
            form = EntryForm(request.POST, period=op)
            if op and form.is_valid():
                e = form.save(commit=False)
                e.contract = c
                e.save()
                messages.success(request, "✓ سُجّلت الساعات")
                return redirect(f"/fieldwork/{c.pk}/#p{op.pk}")
            ctx = _contract_ctx(request, c)
            ctx["entry_form"] = form
            messages.error(request, "راجع بيانات التسجيل" if op else "افتح فترة أولاً")
            return render(request, "core/fieldwork_contract.html", ctx)
        if act == "entry_delete" and mine:
            e = get_object_or_404(FieldworkEntry, pk=request.POST.get("entry"), contract=c)
            ep = F.period_for_date(c, e.date)
            if ep and ep.locked:
                raise PermissionDenied("الفترة مرفوعة أو موقّعة")
            e.delete()
        elif act == "period_new" and mine:
            from datetime import date as _d
            start = None
            if request.POST.get("start") and not c.periods.exists():
                try:
                    start = _d.fromisoformat(request.POST["start"])
                except ValueError:
                    start = None
            if F.open_period(c):
                messages.error(request, "ارفع الفترة المفتوحة أولاً.")
            elif not F.new_period(c, start):
                messages.error(request, "لا يمكن فتح فترة بعد نهاية العقد.")
        elif act == "period_submit" and mine and p and p.status in ("draft", "returned"):
            if not F.period_entries(p).exists():
                messages.error(request, "لا توجد ساعات في هذه الفترة.")
            else:
                p.status, p.submitted_at = "submitted", timezone.now()
                p.save()
                sent = F.notify_submitted(p)
                audit(request, "fieldwork_submit", c.supervisee.name, f"{p.start} → {p.end}")
                messages.success(request, "✓ رُفعت الفترة للمشرف" + ("" if sent else ". لم يصل المشرف إشعار: أضف بريده في العقد."))
        elif act == "sign" and sup and p and p.status == "submitted":
            name = (request.POST.get("name") or "").strip()
            rating = request.POST.get("rating")
            if not name or rating not in dict(FieldworkPeriod.RATINGS) or not request.POST.get("attest"):
                messages.error(request, "اكتب اسمك الكامل، واختر تقييم الأداء، وأكّد الإقرار.")
            else:
                F.sign_period(p, name, rating, request.POST.get("notes") or "", me, _ip(request))
                audit(request, "fieldwork_sign", c.supervisee.name, f"{p.start} → {p.end} · {rating}")
                messages.success(request, "✓ وُقّعت الفترة")
        elif act == "return" and sup and p and p.status == "submitted":
            F.return_period(p, request.POST.get("notes") or "راجع الساعات")
            audit(request, "fieldwork_return", c.supervisee.name, f"{p.start} → {p.end}")
        elif act == "file_upload" and (mine or sup):
            res, err = _read_doc(request.FILES.get("file"))
            if err:
                messages.error(request, err)
            elif c.files.count() >= 60:
                messages.error(request, "الحد الأقصى 60 مرفقاً للعقد.")
            else:
                data, (mime, _ext) = res
                kind = request.POST.get("kind") if request.POST.get("kind") in dict(FieldworkFile.KINDS) else "other"
                FieldworkFile.objects.create(contract=c, period=p, kind=kind, mime=mime, size=len(data), data=data, uploaded_by=me,
                                             title=(request.POST.get("title") or dict(FieldworkFile.KINDS)[kind]).strip()[:150])
                audit(request, "fieldwork_file", c.supervisee.name, kind)
                messages.success(request, "✓ رُفع المرفق")
        elif act == "file_delete" and (mine or sup):
            f = get_object_or_404(FieldworkFile, pk=request.POST.get("file"), contract=c)
            if f.uploaded_by_id != me.pk:
                raise PermissionDenied
            f.delete()
        elif act == "final_request" and mine and not c.final_signed_at:
            if any(F.period_entries(x).exists() for x in c.periods.exclude(status="signed")):
                messages.error(request, "كل الفترات التي فيها ساعات يجب أن تكون موقّعة قبل التحقق النهائي.")
            else:
                c.end_date = c.end_date or timezone.localdate()
                c.save(update_fields=["end_date"])
                c.periods.filter(status__in=("draft", "returned")).delete()  # فترات فارغة
                _notify_final(c)
                messages.success(request, "✓ طُلب التحقق النهائي من المشرف")
        elif act == "final_sign" and sup and not c.final_signed_at:
            name = (request.POST.get("name") or "").strip()
            if not name or not request.POST.get("attest"):
                messages.error(request, "اكتب اسمك الكامل وأكّد الإقرار.")
            else:
                F.sign_final(c, name)
                audit(request, "fieldwork_final", c.supervisee.name)
                messages.success(request, "✓ وُقّع التحقق النهائي")
        else:
            raise PermissionDenied
        return redirect(f"/fieldwork/{c.pk}/")
    return render(request, "core/fieldwork_contract.html", _contract_ctx(request, c))


def _notify_final(c):
    from . import mailer
    from .services import notify
    if c.supervisor_id:
        notify(c.supervisor, f"🎓 {c.supervisee.name} طلب التحقق النهائي لساعات {c.track.name}", f"/fieldwork/{c.pk}/#final")
    elif c.ext_email:
        try:
            mailer.send(f"التحقق النهائي من ساعات {c.supervisee.name}",
                        f"مرحباً {c.ext_name}،\n\nطلب {c.supervisee.name} التحقق النهائي من ساعات الخبرة الميدانية ({c.track.name}). "
                        f"راجعوا الملخص ووقّعوا من الرابط:\n\n{F.sign_link('f', c)}", c.ext_email, button="مراجعة الملخص وتوقيعه",
                        center=c.center.name)
        except Exception:
            F.log.exception("final email failed")


@requires(feature="fieldwork")
def fieldwork_file(request, fid):
    f = get_object_or_404(FieldworkFile, pk=fid, contract__in=_visible(request))
    return _doc_response(f)


@requires(feature="fieldwork")
def fieldwork_print(request, pid):
    p = get_object_or_404(FieldworkPeriod, pk=pid, contract__in=_visible(request))
    return render(request, "core/fieldwork_print.html", _print_ctx(p))


@requires(feature="fieldwork")
def fieldwork_final_print(request, pk):
    c = _contract(request, pk)
    periods = [(p, p.summary if p.status == "signed" and p.summary else F.period_summary(p)) for p in c.periods.order_by("start")]
    return render(request, "core/fieldwork_final_print.html", {"c": c, "prog": F.progress(c), "periods": periods, "today": timezone.localdate()})


def _print_ctx(p):
    return {"p": p, "c": p.contract, "s": p.summary if p.status == "signed" and p.summary else F.period_summary(p),
            "entries": list(F.period_entries(p)), "today": timezone.localdate(), "letters": F.KIND_LETTER}


def fieldwork_sign(request, tok):
    """توقيع المشرف من خارج المركز برابط البريد، دون حساب في أبعاد."""
    kind, obj = F.from_token(tok)
    if not obj or not P.has_feature((obj.center if kind == "f" else obj.contract.center), "fieldwork"):
        return render(request, "core/fieldwork_sign.html", {"state": "invalid"}, status=404)
    c = obj if kind == "f" else obj.contract
    if c.supervisor_id:  # المشرف من الفريق يوقّع من داخل أبعاد
        return render(request, "core/fieldwork_sign.html", {"state": "invalid"}, status=404)
    ctx = {"c": c, "kind": kind, "attest": ATTEST, "ratings": FieldworkPeriod.RATINGS}
    if kind == "p":
        p = obj
        if p.status != "submitted":
            return render(request, "core/fieldwork_sign.html", {**ctx, "state": "done", "p": p})
        if request.method == "POST":
            name = (request.POST.get("name") or "").strip()
            if request.POST.get("action") == "return":
                F.return_period(p, request.POST.get("notes") or "راجع الساعات")
                AuditLog.objects.create(center=c.center, action="fieldwork_return", target=c.supervisee.name[:200], detail=f"{c.ext_name} (رابط)")
                return render(request, "core/fieldwork_sign.html", {**ctx, "state": "returned", "p": p})
            if name and request.POST.get("rating") in dict(FieldworkPeriod.RATINGS) and request.POST.get("attest"):
                F.sign_period(p, name, request.POST["rating"], request.POST.get("notes") or "", None, _ip(request))
                AuditLog.objects.create(center=c.center, action="fieldwork_sign", target=c.supervisee.name[:200],
                                        detail=f"{p.start} → {p.end} · {name} (رابط)")
                return render(request, "core/fieldwork_sign.html", {**ctx, "state": "signed", "p": p})
            ctx["error"] = "اكتبوا الاسم الكامل، واختاروا تقييم الأداء، وأكّدوا الإقرار."
        return render(request, "core/fieldwork_sign.html", {**ctx, **_print_ctx(p), "state": "form"})
    if c.final_signed_at:
        return render(request, "core/fieldwork_sign.html", {**ctx, "state": "done"})
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        if name and request.POST.get("attest"):
            F.sign_final(c, name)
            AuditLog.objects.create(center=c.center, action="fieldwork_final", target=c.supervisee.name[:200], detail=f"{name} (رابط)")
            return render(request, "core/fieldwork_sign.html", {**ctx, "state": "signed"})
        ctx["error"] = "اكتبوا الاسم الكامل وأكّدوا الإقرار."
    return render(request, "core/fieldwork_sign.html", {**ctx, "prog": F.progress(c), "state": "final"})


@requires("supervision_log", feature="fieldwork")
def fieldwork_tracks(request):
    F.ensure_tracks(request.center)
    tracks = FieldworkTrack.objects.filter(center=request.center)
    edit = None
    if request.GET.get("edit") == "new":
        edit = FieldworkTrack(center=request.center, name="")
    elif request.GET.get("edit"):
        edit = get_object_or_404(tracks, pk=request.GET["edit"])
    if request.method == "POST":
        if request.POST.get("action") == "reset":
            t = get_object_or_404(tracks, pk=request.POST.get("track"))
            F.reset_track(t)
            audit(request, "fieldwork_track_reset", t.name)
            messages.success(request, f"✓ أُعيد «{t.name}» لمعايير QABA الافتراضية")
            return redirect("fieldwork_tracks")
        form = TrackForm(request.POST, instance=edit or FieldworkTrack(center=request.center))
        if form.is_valid():
            t = form.save(commit=False)
            t.center = request.center
            t.save()
            audit(request, "fieldwork_track", t.name)
            messages.success(request, f"✓ حُفظ مسار «{t.name}». التغيير يطبَّق على الفترات غير الموقّعة.")
            return redirect("fieldwork_tracks")
    else:
        form = TrackForm(instance=edit) if edit is not None else None
    return render(request, "core/fieldwork_tracks.html", {"tracks": tracks, "form": form, "edit": edit, "nav": "fieldwork"})
