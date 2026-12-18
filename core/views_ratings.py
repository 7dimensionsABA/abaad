"""تقييم الأسر للأخصائيين: نموذج الأسرة، ولوحة الإدارة والمشرفين، وصفحة الأخصائي، والإعدادات والفرق."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from . import permissions as P
from . import ratings as R
from .access import audit, requires
from .models import AuditLog, FamilyRating, RatingSettings, StaffTeam, User
from .services import notify

PERIODS = [(30, "آخر 30 يوماً"), (90, "آخر 3 أشهر"), (365, "آخر سنة"), (0, "كل الفترات")]


def _days(request, default=90):
    try:
        d = int(request.GET.get("days", default))
    except (TypeError, ValueError):
        d = default
    return d if d in dict(PERIODS) else default


# ------------------------------------------------------------------ الإدارة والمشرفون
@requires("ratings_view", feature="family_ratings")
def ratings_overview(request):
    c = request.center
    rs = R.settings_for(c)
    days = _days(request)
    rows = R.staff_stats(c, days)
    qs = R.ratings_qs(c, days).select_related("staff", "child", "parent")
    staff_id = request.GET.get("staff")
    if staff_id and staff_id.isdigit():
        qs = qs.filter(staff_id=int(staff_id))
    return render(request, "core/ratings.html", {
        "rs": rs, "rows": rows, "teams": R.team_stats(c, days, rows) if rs.scope == "teams" else None,
        "items": qs[:200], "periods": PERIODS, "days": days, "staff_id": staff_id or "",
        "aspects": FamilyRating.ASPECTS, "nav": "ratings", "can_settings": P.can(request, "settings_manage")})


# ------------------------------------------------------------------ الأخصائي
@requires(feature="family_ratings")
def ratings_mine(request):
    rs = R.settings_for(request.center)
    days = _days(request, 0)
    return render(request, "core/ratings_mine.html", {"rs": rs, "m": R.my_stats(request.user, days) if rs.staff_sees else None,
                                                      "periods": PERIODS, "days": days, "nav": "ratings_mine"})


# ------------------------------------------------------------------ الإعدادات والفرق
class RatingSettingsForm(forms.ModelForm):
    class Meta:
        model = RatingSettings
        fields = ["enabled", "scope", "team_by", "every_sessions", "min_count", "alert_at", "staff_sees"]
        widgets = {"scope": forms.RadioSelect, "team_by": forms.RadioSelect}

    def clean_every_sessions(self):
        return min(max(self.cleaned_data.get("every_sessions") or 1, 1), 50)

    def clean_min_count(self):
        return min(max(self.cleaned_data.get("min_count") or 1, 1), 50)


@requires("settings_manage", feature="family_ratings")
def ratings_settings(request):
    c = request.center
    rs = R.settings_for(c)
    staff = User.objects.filter(center=c, is_active=True, role__in=R.STAFF_ROLES).order_by("display_name", "username")
    act = request.POST.get("action") if request.method == "POST" else None
    if act == "team_add":
        name = (request.POST.get("name") or "").strip()[:100]
        if name:
            t = StaffTeam.objects.create(center=c, name=name)
            t.members.set(staff.filter(pk__in=request.POST.getlist("members")))
            audit(request, "team_add", t.name)
            messages.success(request, f"✓ أُضيف فريق «{t.name}»")
        return redirect("ratings_settings")
    if act in ("team_save", "team_delete"):
        t = get_object_or_404(StaffTeam, pk=request.POST.get("team"), center=c)
        if act == "team_delete":
            audit(request, "team_delete", t.name)
            t.delete()
            messages.success(request, "حُذف الفريق. أعضاؤه وتقييماتهم لم تُحذف.")
        else:
            t.name = (request.POST.get("name") or t.name).strip()[:100] or t.name
            t.save()
            t.members.set(staff.filter(pk__in=request.POST.getlist("members")))
            audit(request, "team_save", t.name)
            messages.success(request, f"✓ حُفظ فريق «{t.name}»")
        return redirect("ratings_settings")
    form = RatingSettingsForm(request.POST or None, instance=rs)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.center, obj.updated_by = c, request.user
        obj.save()
        audit(request, "ratings_settings", detail=f"{obj.get_scope_display()} · {obj.get_team_by_display()}")
        messages.success(request, "تم حفظ إعدادات تقييم الأسر")
        return redirect("ratings_settings")
    teams = StaffTeam.objects.filter(center=c).prefetch_related("members")
    return render(request, "core/ratings_settings.html", {
        "form": form, "rs": rs, "teams": [{"t": t, "ids": {m.pk for m in t.members.all()}} for t in teams],
        "staff": staff, "branches_on": P.has_feature(c, "multi_branch"), "nav": "ratings"})


# ------------------------------------------------------------------ الأسرة
def _star(v):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return None
    return v if 1 <= v <= 5 else None


@login_required
def parent_rate(request, pk, uid):
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not P.has_feature(child.center, "parent_portal") or not R.is_on(child.center):
        raise PermissionDenied
    opt = R.option_for(child, request.user, uid)
    if not opt:
        messages.info(request, "التقييم غير متاح الآن لهذا الأخصائي.")
        return redirect(f"/parent/child/{child.pk}/#rate")
    staff, rating = opt["staff"], (opt["last"] if opt["state"] == "edit" else None)
    error = None
    if request.method == "POST":
        stars = _star(request.POST.get("stars"))
        if not stars:
            error = "اختاروا عدد النجوم للتقييم العام"
        else:
            vals = {k: _star(request.POST.get(k)) for k in R.ASPECT_KEYS}
            comment = (request.POST.get("comment") or "").strip()[:1000]
            new = rating is None
            if new:
                rating = FamilyRating(center=child.center, child=child, parent=request.user, staff=staff)
            rating.stars, rating.comment = stars, comment
            for k, v in vals.items():
                setattr(rating, k, v)
            rating.save()
            AuditLog.objects.create(center=child.center, user=request.user, action="family_rating" if new else "family_rating_edit",
                                    target=staff.name[:200], detail=f"{stars}/5 · {child.name}")
            alert = R.settings_for(child.center).alert_at
            if new and alert and stars <= alert:
                for m in R.managers(child.center):
                    notify(m, f"⚠️ تقييم منخفض ({stars}/5) من أسرة {child.name} لـ{staff.name}. تواصلوا مع الأسرة.",
                           f"/ratings/?staff={staff.pk}")
            messages.success(request, "✓ شكراً لكم، وصل تقييمكم للمركز" if new else "✓ عُدّل تقييمكم")
            return redirect(f"/parent/child/{child.pk}/#rate")
    keys = ["stars", *R.ASPECT_KEYS, "comment"]
    if error:
        cur = {k: request.POST.get(k) or "" for k in keys}
    else:
        cur = {k: (getattr(rating, k) if rating else None) or "" for k in keys}
    return render(request, "core/parent_rate.html", {"child": child, "staff": staff, "rating": rating, "error": error, "cur": cur})
