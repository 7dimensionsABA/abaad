"""فريق الحالة في ملف الطفل: تعيين الأخصائي المسؤول، والتغطية المؤقتة، ونقل المسؤولية، وإضافة المشاركين."""
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from . import caseteam as CT
from .access import audit, get_child, staff_required
from .models import DISCIPLINES, CaseHandover, CaseLead

BACK = "/children/{}/?tab=info#case-team"


def _child(request, pk):
    child = get_child(request, pk)
    if not CT.enabled(request.center) or child.center_id != request.center.id:
        raise PermissionDenied("فريق الحالة يديره مركز الطفل الأصلي.")
    return child


def _user(request, uid):
    return get_object_or_404(CT.staff(request.center), pk=uid)


def _day(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


@require_POST
@staff_required
def case_assign(request, pk):
    child = _child(request, pk)
    if not CT.can_assign(request):
        raise PermissionDenied("تعيين الأخصائي المسؤول يحدده المركز من الإعدادات.")
    disc = request.POST.get("discipline")
    if disc not in dict(DISCIPLINES):
        messages.error(request, "اختر التخصص")
        return redirect(BACK.format(child.pk))
    if request.POST.get("action") == "remove":
        lead = get_object_or_404(CaseLead, child=child, discipline=disc)
        CT.unassign(request, lead)
        messages.success(request, "أُزيل الأخصائي المسؤول عن هذا التخصص")
        return redirect(BACK.format(child.pk))
    u = _user(request, request.POST.get("user"))
    CT.assign(request, child, disc, u)
    messages.success(request, f"✓ {u.name} الأخصائي المسؤول ({dict(DISCIPLINES)[disc]})")
    return redirect(BACK.format(child.pk))


@require_POST
@staff_required
def case_handover(request, pk):
    child = _child(request, pk)
    kind, disc = request.POST.get("kind"), request.POST.get("discipline")
    lead = get_object_or_404(CaseLead, child=child, discipline=disc)
    if kind not in dict(CaseHandover.KINDS):
        raise PermissionDenied
    is_lead = lead.user_id == request.user.pk
    if not (is_lead or CT.can_assign(request) or CT.can_decide(request)):
        raise PermissionDenied("يطلب التمرير الأخصائي المسؤول أو المشرف.")
    to = _user(request, request.POST.get("to_user"))
    if to.pk == lead.user_id:
        messages.error(request, "اختر زميلاً غير الأخصائي المسؤول")
        return redirect(BACK.format(child.pk))
    start = end = None
    if kind == "cover":
        start, end = _day(request.POST.get("start")), _day(request.POST.get("end"))
        if not start or not end or end < start:
            messages.error(request, "حدّد فترة التغطية: من وإلى")
            return redirect(BACK.format(child.pk))
    h = CT.request_handover(request, child, disc, kind, to, start, end, request.POST.get("note", ""))
    if h.status == "approved":
        messages.success(request, "✓ " + ("بدأت التغطية المؤقتة، وتعود التنبيهات للمسؤول بعد انتهائها" if kind == "cover"
                                          else f"انتقلت المسؤولية إلى {to.name}، ووصله ملخص الحالة"))
    else:
        messages.success(request, "أُرسل الطلب للمشرف ليعتمده")
    return redirect(BACK.format(child.pk))


@require_POST
@staff_required
def case_decide(request, pk, hid):
    child = _child(request, pk)
    h = get_object_or_404(CaseHandover, pk=hid, child=child, status="pending")
    act = request.POST.get("action")
    if act == "cancel" and h.requested_by_id == request.user.pk:
        CT.cancel(request, h)
        messages.success(request, "أُلغي الطلب")
        return redirect(BACK.format(child.pk))
    if not CT.can_decide(request):
        raise PermissionDenied("يعتمد الطلب المشرف أو مدير المركز.")
    if act == "cancel":
        CT.cancel(request, h)
        messages.success(request, "أُلغي الطلب")
    else:
        CT.decide(request, h, act == "approve")
        messages.success(request, "✓ اعتُمد الطلب" if act == "approve" else "رُفض الطلب")
    return redirect(BACK.format(child.pk))


@require_POST
@staff_required
def case_member(request, pk):
    """إضافة بديل متكرر مشاركاً دائماً في فريق الحالة، أو إزالة مشارك."""
    child = _child(request, pk)
    if not CT.can_assign(request):
        raise PermissionDenied
    u = _user(request, request.POST.get("user"))
    if request.POST.get("action") == "remove":
        if child.leads.filter(user=u).exists():
            messages.error(request, "انقل المسؤولية أولاً قبل إزالة الأخصائي المسؤول من الفريق")
            return redirect(BACK.format(child.pk))
        child.therapists.remove(u)
        audit(request, "case_member_remove", child, u.name)
        messages.success(request, f"أُزيل {u.name} من فريق الحالة")
    else:
        child.therapists.add(u)
        audit(request, "case_member_add", child, u.name)
        messages.success(request, f"✓ أُضيف {u.name} مشاركاً في فريق الحالة")
    return redirect(BACK.format(child.pk))
