"""نقل الأطفال بين المراكز أو مشاركتهم: طلب المركز وموافقة ولي الأمر، أو طلب ولي الأمر برمز المركز وقبول المركز."""
import logging
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import mailer
from . import invites as I
from . import permissions as P
from . import transfer as T
from .access import active_children_count, audit, get_child, requires
from .models import AuditLog, ChildShare, ChildTransfer, User


def _client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR")) or None


@requires("children_manage")
def transfer_list(request):
    found = None
    if request.method == "POST":
        lim = P.limit_children(request.center)
        if lim is not None and active_children_count(request.center) >= lim:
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
        mode = "share" if request.POST.get("mode") == "share" else "transfer"
        tr = ChildTransfer.objects.filter(from_child=child, to_center=request.center, status="pending", mode=mode).first()
        if not tr:
            tr = ChildTransfer.objects.create(from_child=child, from_center=child.center, to_center=request.center, mode=mode,
                                              phone=phone, email=T.parent_email(child), requested_by=request.user)
            audit(request, f"child_{mode}_request", child.name.split()[0])
        messages.success(request, "وُجد ملف مطابق. أرسل رابط الموافقة لولي الأمر.")
        return redirect("transfer_send", tid=tr.pk)
    transfers = ChildTransfer.objects.filter(to_center=request.center).select_related("from_child", "new_child", "requested_by")[:100]
    return render(request, "core/transfers.html", {
        "transfers": transfers, "awaiting": [t for t in transfers if t.status == "awaiting"], "nav": "children",
        "found": found, "hours": T.TRANSFER_HOURS, "labels": dict(T.SECTIONS),
        "code": T.center_code(request.center) if P.can(request, "children_manage") else ""})


@require_POST
@requires("children_manage")
def transfer_decide(request, tid):
    """المركز يقبل أو يرفض طلباً أرسله ولي الأمر برمز المركز."""
    tr = get_object_or_404(ChildTransfer, pk=tid, to_center=request.center, status="awaiting")
    from .services import notify
    if request.POST.get("decision") != "accept":
        tr.status, tr.decided_at = "declined", timezone.now()
        tr.save(update_fields=["status", "decided_at"])
        audit(request, "child_transfer_center_declined", tr.from_child.name.split()[0])
        notify(tr.requested_by, f"اعتذر {request.center.name} عن استقبال طلب {tr.get_mode_display()} ملف {tr.from_child.name.split()[0]}.", "")
        messages.success(request, "رُفض الطلب وأُبلغ ولي الأمر")
        return redirect("transfers")
    lim = P.limit_children(request.center)
    if lim is not None and active_children_count(request.center) >= lim:
        messages.error(request, f"وصلت لحد باقتك ({lim} طفل نشط). رقِّ الباقة أو عطّل ملف طفل غير نشط أولاً.")
        return redirect("transfers")
    try:
        child = T.perform(tr, tr.sections)
    except ValueError:
        messages.error(request, "لم يعد الطلب صالحاً (ربما نُقل الملف أو أُلغي).")
        return redirect("transfers")
    audit(request, f"child_{tr.mode}_accept", child.name.split()[0])
    notify(tr.requested_by, f"قبل {request.center.name} طلب {tr.get_mode_display()} ملف {child.name.split()[0]}.", "")
    messages.success(request, "تم استقبال الطفل" if tr.mode == "transfer" else "أصبح الملف مشتركاً مع مركزكم")
    return redirect("child", pk=child.pk)


@require_POST
@requires("children_manage")
def share_end(request, pk):
    """المركز الشريك ينسحب من ملف طفل مشترك معه."""
    child = get_child(request, pk)
    sh = get_object_or_404(ChildShare, child=child, center=request.center, is_active=True)
    T.end_share(sh, request.user)
    messages.success(request, "انتهت مشاركة الملف مع مركزكم")
    return redirect("children")


@require_POST
@requires("children_manage")
def share_therapists(request, pk):
    """المركز الشريك يسند أخصائييه للطفل المشترك دون المساس بأخصائيي المركز الأصلي."""
    child = get_child(request, pk)
    get_object_or_404(ChildShare, child=child, center=request.center, is_active=True)
    mine = User.objects.filter(center=request.center, role__in=["therapist", "supervisor", "center_admin"])
    chosen = mine.filter(pk__in=request.POST.getlist("therapists"))
    child.therapists.remove(*child.therapists.filter(center=request.center))
    child.therapists.add(*chosen)
    audit(request, "child_share_therapists", child.name.split()[0], ", ".join(u.name for u in chosen))
    messages.success(request, "تم حفظ أخصائيي مركزكم للطفل")
    return redirect("child", pk=child.pk)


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
                mailer.send(f"طلب {tr.get_mode_display()} ملف طفلك على منصة أبعاد", text, tr.email, button="مراجعة الطلب", center=tr.to_center.name)
                ctx["sent_now"] = True
            except Exception:  # noqa: BLE001
                logging.getLogger("core").exception("email send failed")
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
    ctx = {"tr": tr, "sections": T.SECTIONS, "consent": T.SHARE_CONSENT_TEXT if tr.mode == "share" else T.CONSENT_TEXT,
           "chosen": T.SECTION_KEYS}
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


# ---------------------------------------------------------------- ولي الأمر من حسابه
def _parent_child(request, pk):
    if not request.user.is_parent:
        raise PermissionDenied
    return get_object_or_404(request.user.parent_children.filter(is_active=True, transferred_at__isnull=True), pk=pk)


@login_required
def parent_move(request, pk):
    """ولي الأمر يرسل طلب نقل أو مشاركة لمركز آخر برمزه، والمركز يقبله."""
    child = _parent_child(request, pk)
    ctx = {"child": child, "sections": T.SECTIONS, "chosen": T.SECTION_KEYS, "consent": T.CONSENT_TEXT,
           "share_consent": T.SHARE_CONSENT_TEXT, "mode": request.POST.get("mode", "share"),
           "shares": child.shares.filter(is_active=True).select_related("center"),
           "pending": ChildTransfer.objects.filter(from_child=child, by_parent=True, status="awaiting").select_related("to_center")}
    if request.method == "POST":
        errors = []
        center = T.find_center(request.POST.get("code"))
        mode = "share" if request.POST.get("mode") == "share" else "transfer"
        sections = [k for k in T.SECTION_KEYS if k in request.POST.getlist("sections")]
        if not center or center.pk == child.center_id:
            errors.append("رمز المركز غير صحيح. اطلبه من المركز الذي تريد النقل أو المشاركة معه.")
        elif T.active_share(child, center):
            errors.append("الملف مشترك مع هذا المركز بالفعل.")
        if not request.POST.get("consent"):
            errors.append("الموافقة مطلوبة لإرسال الطلب")
        if errors:
            ctx.update(errors=errors, mode=mode, chosen=sections)
            return render(request, "core/parent_move.html", ctx, status=400)
        ChildTransfer.objects.filter(from_child=child, to_center=center, by_parent=True, status="awaiting").update(status="cancelled")
        tr = ChildTransfer.objects.create(from_child=child, from_center=child.center, to_center=center, mode=mode, by_parent=True,
                                          status="awaiting", sections=sections if mode == "transfer" else [],
                                          phone=I.normalize_phone(request.user.phone) or "-", requested_by=request.user,
                                          decided_at=timezone.now(), decided_ip=_client_ip(request))
        AuditLog.objects.create(center=center, user=request.user, action=f"child_{mode}_parent_request", target=child.name[:200])
        from .services import notify
        for u in User.objects.filter(center=center, role="center_admin", is_active=True):
            notify(u, f"طلب ولي أمر {tr.get_mode_display()} ملف {child.name.split()[0]} مع مركزكم.", "/children/transfers/")
        messages.success(request, f"أُرسل الطلب إلى {center.name}. سيظهر الطفل عندهم بعد قبولهم الطلب.")
        return redirect("parent_move", pk=child.pk)
    return render(request, "core/parent_move.html", ctx)


@require_POST
@login_required
def parent_share_end(request, pk, sid):
    child = _parent_child(request, pk)
    sh = get_object_or_404(ChildShare, pk=sid, child=child, is_active=True)
    T.end_share(sh, request.user)
    messages.success(request, f"أُوقفت مشاركة الملف مع {sh.center.name}")
    return redirect("parent_move", pk=child.pk)


@require_POST
@login_required
def parent_request_cancel(request, pk, tid):
    child = _parent_child(request, pk)
    ChildTransfer.objects.filter(pk=tid, from_child=child, by_parent=True, status="awaiting").update(status="cancelled")
    messages.success(request, "أُلغي الطلب")
    return redirect("parent_move", pk=child.pk)
