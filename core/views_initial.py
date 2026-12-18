"""التقرير الأولي: توليد مسودة من بيانات الطفل، تعديلها، اعتمادها، وطباعتها."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import caseteam as CT
from . import initial_report as R
from . import permissions as P
from .access import audit, get_child, requires
from .models import InitialReport


@require_POST
@requires("reports_edit", feature="reports")
def initial_new(request, pk):
    child = get_child(request, pk)
    data = R.build_data(child)
    rep = InitialReport.objects.create(child=child, data=data, sections=R.draft_sections(data), created_by=request.user)
    audit(request, "initial_report_new", child)
    messages.success(request, "تم توليد مسودة التقرير الأولي من بيانات الطفل. راجعها وعدّلها ثم احفظ.")
    return redirect("initial_report", pk=child.pk, rid=rep.pk)


@requires("reports_edit", feature="reports")
def initial_edit(request, pk, rid):
    child = get_child(request, pk)
    rep = get_object_or_404(child.initial_reports, pk=rid)
    approver = CT.can_finalize(request, "initial")
    if request.method == "POST":
        act = request.POST.get("action", "save")
        if rep.status == "approved" and not approver:
            messages.error(request, "التقرير معتمد، لا يعدّله إلا المشرف")
            return redirect("initial_report", pk=child.pk, rid=rep.pk)
        if act == "regenerate":
            rep.data = R.build_data(child)
            rep.sections = R.draft_sections(rep.data)
            messages.success(request, "حُدّثت البيانات وأُعيدت صياغة كل الفقرات")
        elif act == "refresh":
            rep.data = R.build_data(child)
            messages.success(request, "حُدّثت الجداول والخط الزمني من البيانات الحالية، وبقيت فقراتك كما هي")
        else:
            rep.title = (request.POST.get("title") or rep.title)[:150]
            rep.sections = {k: request.POST.get(k, "") for k, _ in R.SECTIONS}
            messages.success(request, "✓ حُفظ التقرير")
        if act == "approve" and approver:
            # بدون اشتراط الاعتماد في إعدادات المركز: يُنشر باسم من أعدّه فقط
            by = request.user if CT.needs_approval(request.center, "initial") else None
            rep.status, rep.approved_by, rep.approved_at = "approved", by, timezone.now()
            messages.success(request, "✓ اعتُمد التقرير، ويظهر الآن لولي الأمر")
        elif act != "approve":
            rep.status, rep.approved_by, rep.approved_at = "draft", None, None
        rep.save()
        audit(request, "initial_report_" + act, child)
        return redirect("initial_report", pk=child.pk, rid=rep.pk)
    return render(request, "core/initial_report.html", {
        "child": child, "rep": rep, "nav": "children", "approver": approver, "d": rep.data,
        "needs_approval": CT.needs_approval(request.center, "initial"),
        "fields": [(k, label, rep.sections.get(k, "")) for k, label in R.SECTIONS]})


@require_POST
@requires("reports_edit", feature="reports")
def initial_delete(request, pk, rid):
    child = get_child(request, pk)
    rep = get_object_or_404(child.initial_reports, pk=rid)
    if rep.status == "approved" and not CT.can_finalize(request, "initial"):
        raise PermissionDenied
    rep.delete()
    audit(request, "initial_report_delete", child)
    messages.success(request, "حُذف التقرير")
    return redirect(f"/children/{child.pk}/?tab=reports")


def _print(request, child, rep):
    return render(request, "core/initial_report_print.html", {
        "child": child, "rep": rep, "d": rep.data, "today": timezone.localdate(),
        "secs": [(label, rep.sections.get(k, "")) for k, label in R.SECTIONS]})


@requires(feature="reports")
def initial_print(request, pk, rid):
    child = get_child(request, pk)
    return _print(request, child, get_object_or_404(child.initial_reports, pk=rid))


def parent_initial(request, pk, rid):
    if not request.user.is_authenticated or not request.user.is_parent:
        raise PermissionDenied
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not P.has_feature(child.center, "parent_portal"):
        raise PermissionDenied
    return _print(request, child, get_object_or_404(child.initial_reports, pk=rid, status="approved"))
