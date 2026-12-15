"""نقل الأطفال بين المراكز: طلب المركز الجديد، وموافقة ولي الأمر من رابط بلا دخول."""
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import invites as I
from . import permissions as P
from . import transfer as T
from .access import audit, requires
from .models import AuditLog, Child, ChildTransfer


def _client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR")) or None


@requires("children_manage")
def transfer_list(request):
    found = None
    if request.method == "POST":
        lim = P.limit_children(request.center)
        if lim is not None and Child.objects.filter(center=request.center, is_active=True).count() >= lim:
            messages.error(request, f"وصلت لحد باقتك ({lim} طفل نشط). رقِّ الباقة أو عطّل ملف طفل غير نشط قبل استقبال طفل جديد.")
            return redirect("transfers")
        phone = I.normalize_phone(request.POST.get("phone", ""))
        try:
            bd = date.fromisoformat(request.POST.get("birth_date", ""))
        except ValueError:
            bd = None
        if not phone or not bd:
            messages.error(request, "اكتب جوال ولي الأمر (مثل 05XXXXXXXX) وتاريخ ميلاد الطفل.")
            return redirect("transfers")
        child = T.find_child(phone, bd, request.center)
        audit(request, "child_transfer_search", phone[-4:], "found" if child else "none")
        if not child:
            messages.error(request, "لم نجد ملفاً مطابقاً في مركز آخر على أبعاد. تأكد من الجوال المسجل لدى المركز السابق وتاريخ الميلاد، أو أضف الطفل كملف جديد.")
            return redirect("transfers")
        tr = ChildTransfer.objects.filter(from_child=child, to_center=request.center, status="pending").first()
        if not tr:
            tr = ChildTransfer.objects.create(from_child=child, from_center=child.center, to_center=request.center,
                                              phone=phone, email=T.parent_email(child), requested_by=request.user)
            audit(request, "child_transfer_request", child.name.split()[0])
        messages.success(request, "وُجد ملف مطابق. أرسل رابط الموافقة لولي الأمر.")
        return redirect("transfer_send", tid=tr.pk)
    transfers = ChildTransfer.objects.filter(to_center=request.center).select_related("from_child", "new_child")[:100]
    return render(request, "core/transfers.html", {"transfers": transfers, "nav": "children", "found": found,
                                                   "hours": T.TRANSFER_HOURS})


def _mine(request, tid):
    return get_object_or_404(ChildTransfer, pk=tid, to_center=request.center)


@requires("children_manage")
def transfer_send(request, tid):
    tr = _mine(request, tid)
    if tr.state not in ("pending", "expired") or tr.status != "pending":
        messages.error(request, "هذا الطلب لم يعد بانتظار الموافقة.")
        return redirect("transfers")
    ctx = {"tr": tr, "nav": "children", "hours": T.TRANSFER_HOURS, "smtp_on": bool(settings.EMAIL_HOST)}
    if request.method == "POST":
        via = request.POST.get("via")
        raw = T.new_link(tr)
        link = request.build_absolute_uri(f"/transfer/{raw}/")
        text = T.message(tr, link)
        ctx.update(link=link, wa=I.whatsapp_url(tr.phone, text), via=via)
        if via == "email" and tr.email and settings.EMAIL_HOST:
            try:
                send_mail("طلب نقل ملف طفلك على منصة أبعاد", text, settings.DEFAULT_FROM_EMAIL, [tr.email])
                ctx["sent_now"] = True
            except Exception:  # noqa: BLE001
                messages.error(request, "تعذر الإرسال بالبريد. أرسل الرابط عبر واتساب أو انسخه.")
        audit(request, "child_transfer_send", tr.from_child.name.split()[0], via or "")
    return render(request, "core/transfer_send.html", ctx)


@require_POST
@requires("children_manage")
def transfer_cancel(request, tid):
    tr = _mine(request, tid)
    if tr.status == "pending":
        tr.status, tr.token_hash = "cancelled", ""
        tr.save(update_fields=["status", "token_hash"])
        audit(request, "child_transfer_cancel", tr.from_child.name.split()[0])
        messages.success(request, "أُلغي طلب النقل")
    return redirect("transfers")


# ---------------------------------------------------------------- صفحة ولي الأمر (بدون دخول)
def transfer_accept(request, token):
    tr = (ChildTransfer.objects.select_related("from_child", "from_center", "to_center")
          .filter(token_hash=I.hash_token(token)).first() if token else None)
    ok = (tr and tr.state == "pending" and tr.to_center.is_active and tr.to_center.subscription_ok
          and not tr.from_child.transferred_at)
    if not ok:
        return render(request, "core/transfer_accept.html", {"invalid": True}, status=410 if tr else 404)
    ctx = {"tr": tr, "sections": T.SECTIONS, "consent": T.CONSENT_TEXT, "chosen": T.SECTION_KEYS}
    if request.method == "POST":
        digits = request.POST.get("digits", "").strip()[-4:]
        if digits != tr.phone[-4:]:
            tr.attempts += 1
            if tr.attempts >= T.MAX_ATTEMPTS:
                tr.status, tr.token_hash = "locked", ""
                AuditLog.objects.create(center=tr.to_center, action="child_transfer_locked", target=tr.from_child.name[:200])
            tr.save(update_fields=["attempts", "status", "token_hash"])
            if tr.status == "locked":
                return render(request, "core/transfer_accept.html", {"invalid": True, "locked": True}, status=410)
            ctx["errors"] = [f"آخر 4 أرقام من الجوال غير صحيحة (بقي {T.MAX_ATTEMPTS - tr.attempts} محاولات)"]
            ctx["chosen"] = request.POST.getlist("sections")
            return render(request, "core/transfer_accept.html", ctx, status=400)
        if request.POST.get("decision") == "decline":
            tr.status, tr.decided_at, tr.decided_ip, tr.token_hash = "declined", timezone.now(), _client_ip(request), ""
            tr.save(update_fields=["status", "decided_at", "decided_ip", "token_hash"])
            AuditLog.objects.create(center=tr.to_center, action="child_transfer_declined", target=tr.from_child.name[:200])
            from .services import notify
            notify(tr.requested_by, f"رفض ولي الأمر طلب نقل {tr.from_child.name.split()[0]}.", "/children/transfers/")
            return render(request, "core/transfer_accept.html", {"done": "declined", "tr": tr})
        if not request.POST.get("consent"):
            ctx["errors"] = ["الموافقة مطلوبة لإتمام النقل"]
            ctx["chosen"] = request.POST.getlist("sections")
            return render(request, "core/transfer_accept.html", ctx, status=400)
        try:
            T.perform(tr, request.POST.getlist("sections"), ip=_client_ip(request))
        except ValueError:
            return render(request, "core/transfer_accept.html", {"invalid": True}, status=410)
        tr.refresh_from_db()
        return render(request, "core/transfer_accept.html", {"done": "accepted", "tr": tr,
                                                              "moved": [l for k, l in T.SECTIONS if k in tr.sections]})
    return render(request, "core/transfer_accept.html", ctx)
