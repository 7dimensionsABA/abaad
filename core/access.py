"""الوصول: عزل المراكز، والتحقق من صلاحية الدور وميزة الباقة لكل عملية."""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from . import permissions as P
from .models import AuditLog, Child


def staff_required(view):
    @wraps(view)
    def wrap(request, *a, **kw):
        u = request.user
        if not u.is_authenticated:
            return redirect("login")
        if u.is_parent:
            return redirect("parent_home")
        if not request.center:
            return redirect("platform_home" if u.is_platform else "login")
        return view(request, *a, **kw)
    return wrap


def upgrade_page(request, feature):
    return render(request, "core/upgrade.html", {
        "feature": P.FEATURES.get(feature, feature), "plan_needed": P.required_plan_for(feature)}, status=402)


def requires(perm=None, feature=None):
    """@requires("approve", feature="approvals"): الميزة في الباقة + الصلاحية في الدور."""
    def deco(view):
        @wraps(view)
        @staff_required
        def wrap(request, *a, **kw):
            if feature and not P.has_feature(request.center, feature):
                return upgrade_page(request, feature)
            if perm and not P.can(request, perm):
                raise PermissionDenied("لا تملك صلاحية هذه العملية. تواصل مع مدير المركز.")
            return view(request, *a, **kw)
        return wrap
    return deco


def require_perm(request, perm):
    if not P.can(request, perm):
        raise PermissionDenied("لا تملك صلاحية هذه العملية. تواصل مع مدير المركز.")


def platform_required(view):
    @wraps(view)
    def wrap(request, *a, **kw):
        if not request.user.is_authenticated:
            return redirect("login")
        if not request.user.is_platform:
            raise PermissionDenied
        return view(request, *a, **kw)
    return wrap


def visible_children(request):
    # أطفال المركز + الأطفال المشتركون معه بموافقة ولي الأمر (ملف واحد يعمل عليه المركزان)
    shared = Q(shares__center=request.center, shares__is_active=True)
    qs = Child.objects.filter(Q(center=request.center) | shared)
    if request.method == "POST":  # ملف نُقل لمركز آخر: أرشيف للقراءة فقط
        qs = qs.filter(transferred_at__isnull=True)
    if not P.can(request, "children_view_all"):
        # فريق الطفل، أو البديل المؤقت يوم موعده معه فقط، أو من يغطّي الحالة في فترة التغطية (فريق الحالة: core/caseteam.py)
        from django.utils import timezone
        today = timezone.localdate()
        qs = qs.filter(Q(therapists=request.user) |
                       Q(appointments__therapist=request.user, appointments__date=today, appointments__status__in=["scheduled", "attended"]) |
                       Q(handovers__to_user=request.user, handovers__kind="cover", handovers__status="approved",
                         handovers__start__lte=today, handovers__end__gte=today))
    # الفروع: من ارتبط حسابه بفرع يرى أطفال فرعه فقط (مدير المركز يرى الكل)
    u = request.user
    if getattr(u, "branch_id", None) and u.role != "center_admin" and not u.is_platform and P.has_feature(request.center, "multi_branch"):
        qs = qs.filter(Q(branch_id=u.branch_id) | shared)
    return qs.distinct()


def active_children_count(center):
    """للحد في الباقة: أطفال المركز النشطون + المشتركون معه."""
    return Child.objects.filter(Q(center=center, is_active=True) | Q(shares__center=center, shares__is_active=True, is_active=True)).distinct().count()


def get_child(request, pk):
    return get_object_or_404(visible_children(request), pk=pk)


def audit(request, action, target="", detail=""):
    AuditLog.objects.create(center=request.center, user=request.user if request.user.is_authenticated else None,
                            action=action, target=str(target)[:200], detail=detail[:2000])
