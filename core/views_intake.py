"""استمارة الأسرة وإضافة الطفل السريعة."""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import intake as IN
from . import invites as I
from . import mailer
from . import permissions as P
from .access import audit, get_child, staff_required
from .models import Diagnosis, FamilyIntake, ServiceRecord


def _form_ctx(child, it, **extra):
    d = it.data or {}
    chosen_dx = {x["name"]: x for x in d.get("diagnoses", [])}
    return dict({"child": child, "it": it, "d": d, "lives": IN.LIVES_WITH, "texts": [(k, l, d.get(k, "")) for k, l in IN.TEXT_FIELDS],
                 "dx": [(k, l, chosen_dx.get(k)) for k, l in Diagnosis.NAMES], "kinds": ServiceRecord.TYPES,
                 "services": d.get("services") or [{}], "max_services": IN.MAX_SERVICES, "progress": IN.progress(d)}, **extra)


@login_required
def parent_intake(request, pk):
    if not request.user.is_parent:
        raise PermissionDenied
    child = get_object_or_404(request.user.parent_children.filter(is_active=True), pk=pk)
    it, _ = FamilyIntake.objects.get_or_create(child=child)
    if request.method == "POST":
        it.data, it.filled_by = IN.clean(request.POST), request.user
        if request.POST.get("action") == "submit":
            first_time = it.status != "submitted"
            it.status, it.submitted_at = "submitted", timezone.now()
            it.save()
            if first_time:
                IN.notify_submitted(it)
            messages.success(request, "شكراً لكم! وصلت الاستمارة للمركز، وسيراجعها الفريق قبل إضافتها لملف طفلكم.")
            return redirect("parent_child", pk=child.pk)
        if it.status == "reviewed":
            it.status = "draft"
        it.save()
        messages.success(request, "حُفظت إجاباتكم. تستطيعون إكمالها لاحقاً من صفحة طفلكم.")
        return redirect("parent_intake", pk=child.pk)
    return render(request, "core/intake_form.html", _form_ctx(child, it, welcome=request.GET.get("welcome")))


@staff_required
def intake_review(request, pk):
    child = get_child(request, pk)
    if not IN.can_review(request, child):
        raise PermissionDenied("مراجعة الاستمارة لمن يعدّل بيانات الأطفال أو للأخصائي المسند للطفل")
    it = getattr(child, "intake", None) if FamilyIntake.objects.filter(child=child).exists() else None
    if request.method == "POST" and it and it.status == "submitted":
        n_dx, n_sv = IN.apply(request, it, request.POST)
        audit(request, "intake_review", child, f"{n_dx} تشخيص، {n_sv} خدمة")
        messages.success(request, f"✓ اعتُمدت الاستمارة في الملف: {n_dx} تشخيص و{n_sv} خدمة")
        return redirect(f"/children/{child.pk}/?tab=history")
    d = it.data if it else {}
    dup_dx, dup_sv = IN.duplicates(child, d)
    dxn, kinds, lives = dict(Diagnosis.NAMES), dict(ServiceRecord.TYPES), dict(IN.LIVES_WITH)
    return render(request, "core/intake_review.html", {
        "child": child, "it": it, "d": d, "nav": "children",
        "dxs": [(i, x, dxn.get(x["name"], ""), dup_dx[i]) for i, x in enumerate(d.get("diagnoses", []))],
        "svs": [(i, x, kinds.get(x["kind"], ""), dup_sv[i]) for i, x in enumerate(d.get("services", []))],
        "lives": d.get("lives_with_other") if d.get("lives_with") == "other" else lives.get(d.get("lives_with"), ""),
        "texts": [(l, d.get(k, "")) for k, l in IN.TEXT_FIELDS if d.get(k)],
        "parents": child.parents.filter(is_active=True), "pending_invites": child.parent_invites.filter(status="pending")})


@require_POST
@staff_required
def intake_remind(request, pk):
    """تذكير الأسرة بتعبئة الاستمارة: رابط صفحة الاستمارة (تدخلها الأسرة بحسابها)."""
    child = get_child(request, pk)
    if not IN.can_review(request, child):
        raise PermissionDenied
    link = request.build_absolute_uri(f"/parent/child/{child.pk}/intake/")
    first = child.name.split()[0]
    text = (f"مرحباً،\nنرجو تعبئة استمارة {first} على منصة أبعاد، فهي تساعد الفريق على فهم احتياجاته قبل بدء البرنامج. "
            f"تستغرق دقائق، ويمكن حفظها وإكمالها لاحقاً:\n{link}")
    via = request.POST.get("via")
    parent = child.parents.filter(is_active=True).first()
    if via == "email" and parent and parent.email and settings.EMAIL_HOST:
        try:
            mailer.send(f"استمارة {first} — {child.center.name}", text, parent.email, button="تعبئة الاستمارة", center=child.center.name)
            messages.success(request, f"أُرسل التذكير إلى {parent.email}")
        except Exception:  # noqa: BLE001
            messages.error(request, "تعذر الإرسال بالبريد. استخدم الواتساب.")
        return redirect("intake_review", pk=child.pk)
    phone = I.normalize_phone(parent.phone if parent else child.guardian_phone)
    if not phone:
        messages.error(request, "لا يوجد رقم جوال لولي الأمر")
        return redirect("intake_review", pk=child.pk)
    audit(request, "intake_remind", child)
    return redirect(I.whatsapp_url(phone, text))
