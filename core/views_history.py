"""السجل النمائي والتشخيصات والخدمات التأهيلية والتعليمية."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import history as H
from .access import audit, get_child, requires
from .forms import DevelopmentalHistoryForm, DiagnosisForm, ServiceRecordForm
from .models import DevelopmentalHistory


def history_ctx(child):
    h = getattr(child, "dev_history", None)
    sv = list(child.services.all())
    return {"hist": h, "milestones": H.milestone_rows(h), "diagnoses": child.diagnoses.all(),
            "services_now": [s for s in sv if s.current], "services_past": [s for s in sv if not s.current],
            "suggestions": H.suggestions(child), "timeline": H.timeline(child)}


def _back(child):
    return redirect(f"/children/{child.pk}/?tab=history")


@requires("children_manage")
def history_edit(request, pk):
    child = get_child(request, pk)
    h = getattr(child, "dev_history", None) or DevelopmentalHistory(child=child)
    form = DevelopmentalHistoryForm(request.POST or None, instance=h)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.child, obj.updated_by = child, request.user
        obj.save()
        audit(request, "history_save", child)
        messages.success(request, "✓ حُفظ السجل النمائي")
        return _back(child)
    return render(request, "core/history_form.html", {"form": form, "child": child, "nav": "children",
                                                      "title": f"السجل النمائي — {child.name}",
                                                      "help": "المحطات النمائية بعمر الطفل بالأشهر عند ظهورها. اترك الحقل فارغاً إن لم يكن معروفاً."})


def _item_edit(request, pk, item_id, related, form_cls, title, action):
    child = get_child(request, pk)
    obj = get_object_or_404(getattr(child, related), pk=item_id) if item_id else None
    form = form_cls(request.POST or None, instance=obj)
    if request.method == "POST":
        if request.POST.get("delete") and obj:
            audit(request, action + "_delete", child, str(obj.pk))
            obj.delete()
            messages.success(request, "حُذف السجل")
            return _back(child)
        if form.is_valid():
            o = form.save(commit=False)
            o.child = child
            if not obj:
                o.created_by = request.user
            o.save()
            audit(request, action + "_save", child, str(o.pk))
            messages.success(request, "✓ حُفظ")
            return _back(child)
    return render(request, "core/history_form.html", {"form": form, "child": child, "nav": "children", "title": title,
                                                      "can_delete": obj is not None})


@requires("children_manage")
def diagnosis_edit(request, pk, did=None):
    return _item_edit(request, pk, did, "diagnoses", DiagnosisForm, "تشخيص", "diagnosis")


@requires("children_manage")
def service_edit(request, pk, sid=None):
    return _item_edit(request, pk, sid, "services", ServiceRecordForm, "خدمة تأهيلية أو تعليمية", "service")
