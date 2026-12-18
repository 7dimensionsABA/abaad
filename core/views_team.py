"""دعوة الأخصائيين والمشرفين للانضمام لفريق المركز: المركز يدعو، والأخصائي ينشئ حسابه بنفسه."""
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import mailer
from . import invites as I
from . import permissions as P
from .access import audit, requires
from .models import AuditLog, Branch, Child, StaffInvite, User
from .services import notify

USERNAME_RE = re.compile(r"^[\w.@+-]{3,150}$")


def staff_count(center):
    return User.objects.filter(center=center, is_active=True, is_demo=False).exclude(role="parent").count()


def open_invites(center):
    """الدعوات التي ما زالت صالحة وتحجز مقعداً."""
    return [i for i in center.staff_invites.filter(status="pending") if i.state in ("pending", "unsent")]


def seats_left(center):
    lim = P.limit_staff(center)
    return None if lim is None else lim - staff_count(center) - len(open_invites(center))


def message(inv, link):
    return (f"مرحباً {inv.name}،\n"
            f"يدعوك {inv.center.name} للانضمام لفريقه على منصة أبعاد بصفة {inv.get_role_display()}.\n"
            f"أنشئ حسابك واختر كلمة مرورك من هذا الرابط (صالح {I.INVITE_HOURS} ساعة ولمرة واحدة):\n{link}")


def issue(request, inv, via):
    """يولّد رابطاً جديداً (ويبطل السابق)، ويرسله بالبريد إن أمكن. يعيد الرابط وروابط الإرسال."""
    raw, h = I.new_token()
    inv.token_hash, inv.attempts = h, 0
    inv.expires_at = timezone.now() + timedelta(hours=I.INVITE_HOURS)
    inv.sent_via, inv.sent_at = via, timezone.now()
    inv.save(update_fields=["token_hash", "attempts", "expires_at", "sent_via", "sent_at"])
    link = request.build_absolute_uri(f"/invite/staff/{raw}/")
    text = message(inv, link)
    subject = f"دعوة للانضمام لفريق {inv.center.name} على أبعاد"
    sent_now, failed = False, False
    if via == "email" and inv.email and settings.EMAIL_HOST:
        try:
            mailer.send(subject, text, inv.email, button="إنشاء حسابي", center=inv.center.name)
            sent_now = True
        except Exception:  # noqa: BLE001 — نعرض الرابط بدل الفشل
            logging.getLogger("core").exception("email send failed")
            failed = True
    audit(request, "staff_invite_send", inv.name, via)
    return {"inv": inv, "via": via, "link": link, "sent_now": sent_now, "failed": failed,
            "wa": I.whatsapp_url(inv.phone, text) if inv.phone else "",
            "mail": I.mailto_url(inv.email, subject, text) if inv.email else ""}


def _send(request, inv, via):
    r = issue(request, inv, via)
    if r["failed"]:
        messages.error(request, "تعذر الإرسال من بريد المنصة. استخدم «فتح البريد» أو انسخ الرابط.")
    return render(request, "core/staff_invite_send.html", dict(r, nav="staff"))


@require_POST
@requires("staff_manage", feature="team")
def staff_invite_create(request):
    c = request.center
    name = request.POST.get("name", "").strip()[:150]
    email = request.POST.get("email", "").strip().lower()[:254]
    raw_phone = request.POST.get("phone", "").strip()
    phone = I.normalize_phone(raw_phone)
    role = request.POST.get("role") if request.POST.get("role") in dict(StaffInvite.ROLES) else "therapist"
    branch = None
    if P.has_feature(c, "multi_branch") and request.POST.get("branch"):
        branch = Branch.objects.filter(center=c, pk=request.POST.get("branch")).first()
    if raw_phone and not phone:
        messages.error(request, "رقم الجوال غير صحيح. اكتبه مثل 05XXXXXXXX")
        return redirect("staff")
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        messages.error(request, "البريد الإلكتروني غير صحيح")
        return redirect("staff")
    if not name or not (email or phone):
        messages.error(request, "اكتب الاسم والبريد الإلكتروني أو رقم الجوال")
        return redirect("staff")
    if email and User.objects.filter(center=c, is_active=True, email__iexact=email).exclude(role="parent").exists():
        messages.error(request, "يوجد في فريقك حساب بنفس البريد الإلكتروني")
        return redirect("staff")
    # دعوة سابقة معلّقة لنفس الشخص تُلغى وتُستبدل
    for old in c.staff_invites.filter(status="pending"):
        if (email and old.email.lower() == email) or (phone and old.phone == phone):
            old.status = "revoked"
            old.save(update_fields=["status"])
    left = seats_left(c)
    if left is not None and left <= 0:
        messages.error(request, f"وصلت لحد الحسابات في باقتك ({P.limit_staff(c)})، والدعوات المعلّقة تُحسب ضمنه. "
                                "ألغِ دعوة أو أوقف حساباً، أو رقِّ الباقة.")
        return redirect("staff")
    inv = StaffInvite.objects.create(center=c, name=name, email=email, phone=phone, role=role, branch=branch, created_by=request.user,
                                     all_children=request.POST.get("scope") == "all")
    if role == "supervisor" and P.can(request, "settings_manage"):
        inv.approver = None if request.POST.get("approver") else False
        inv.save(update_fields=["approver"])
    if role == "therapist" and not inv.all_children:
        inv.children.set(Child.objects.filter(center=c, is_active=True, pk__in=request.POST.getlist("children")))
    audit(request, "staff_invite_create", name, inv.get_role_display())
    via = "email" if email else "whatsapp"
    if request.POST.get("via") in ("email", "whatsapp", "link"):
        via = request.POST["via"]
    return _send(request, inv, via)


def _invite(request, iid):
    return get_object_or_404(StaffInvite, pk=iid, center=request.center)


@require_POST
@requires("staff_manage", feature="team")
def staff_invite_resend(request, iid):
    inv = _invite(request, iid)
    if inv.status != "pending":
        messages.error(request, "لا يمكن إرسال هذه الدعوة")
        return redirect("staff")
    via = request.POST.get("via") if request.POST.get("via") in ("email", "whatsapp", "link") else ("email" if inv.email else "whatsapp")
    if inv.state == "expired":
        left = seats_left(request.center)
        if left is not None and left <= 0:
            messages.error(request, "لا توجد مقاعد متاحة في باقتك لإعادة تفعيل هذه الدعوة")
            return redirect("staff")
    return _send(request, inv, via)


@require_POST
@requires("staff_manage", feature="team")
def staff_invite_revoke(request, iid):
    inv = _invite(request, iid)
    if inv.status == "pending":
        inv.status = "revoked"
        inv.save(update_fields=["status"])
        audit(request, "staff_invite_revoke", inv.name)
        messages.success(request, "أُلغيت الدعوة")
    return redirect("staff")


# ---------------------------------------------------------------- صفحة القبول (بدون دخول)
def _suggest_username(inv):
    base = re.sub(r"[^\w.@+-]", "", inv.email.split("@")[0] if inv.email else (inv.phone or "")) or "user"
    name, n = base[:140], 1
    while User.objects.filter(username__iexact=name).exists():
        n += 1
        name = f"{base[:140]}{n}"
    return name


def staff_invite_accept(request, token):
    inv = StaffInvite.objects.select_related("center", "created_by").filter(token_hash=I.hash_token(token)).first()
    ok = inv and inv.state == "pending" and inv.center.is_active and inv.center.subscription_ok
    if not ok:
        return render(request, "core/staff_invite_accept.html", {"invalid": True}, status=410 if inv else 404)
    ctx = {"inv": inv, "ask_digits": bool(inv.phone), "username": _suggest_username(inv)}
    if request.user.is_authenticated:
        ctx["logged_in"] = True
        return render(request, "core/staff_invite_accept.html", ctx)
    if request.method == "POST":
        errors = []
        if inv.phone and request.POST.get("digits", "").strip()[-4:] != inv.phone[-4:]:
            inv.attempts += 1
            if inv.attempts >= I.MAX_ATTEMPTS:
                inv.status = "revoked"
                AuditLog.objects.create(center=inv.center, action="staff_invite_locked", target=inv.name[:200])
            inv.save(update_fields=["attempts", "status"])
            if inv.status == "revoked":
                return render(request, "core/staff_invite_accept.html", {"invalid": True, "locked": True}, status=410)
            errors.append(f"آخر 4 أرقام من الجوال غير صحيحة (بقي {I.MAX_ATTEMPTS - inv.attempts} محاولات)")
        username = request.POST.get("username", "").strip()
        ctx["username"] = username
        if not USERNAME_RE.match(username):
            errors.append("اسم المستخدم من 3 أحرف على الأقل: حروف إنجليزية أو أرقام أو . _ - @ بدون مسافات")
        elif User.objects.filter(username__iexact=username).exists():
            errors.append("اسم المستخدم مستخدم من قبل، اختر غيره")
        p1, p2 = request.POST.get("password1", ""), request.POST.get("password2", "")
        if p1 != p2:
            errors.append("كلمتا المرور غير متطابقتين")
        elif p1:
            try:
                validate_password(p1, User(username=username, email=inv.email, display_name=inv.name))
            except ValidationError as e:
                errors += e.messages
        lim = P.limit_staff(inv.center)
        if lim is not None and staff_count(inv.center) >= lim:
            errors.append("اكتمل عدد الحسابات المتاح في باقة المركز. تواصل مع مدير المركز.")
        if errors:
            ctx["errors"] = errors
            return render(request, "core/staff_invite_accept.html", ctx, status=400)
        with transaction.atomic():
            u = User(username=username, role=inv.role, center=inv.center, branch=inv.branch, email=inv.email,
                     phone=inv.phone, display_name=inv.name)
            u.set_password(p1)
            u.all_children = inv.all_children and inv.role == "therapist"
            u.approver = inv.approver
            u.save()
            for ch in inv.children.filter(is_active=True, center=inv.center):
                ch.therapists.add(u)
            if P.has_feature(inv.center, "bst"):
                from .obm import assign_required
                assign_required(inv.center, u, inv.created_by)
            inv.status, inv.accepted_at, inv.user, inv.token_hash = "accepted", timezone.now(), u, ""
            inv.save(update_fields=["status", "accepted_at", "user", "token_hash"])
            AuditLog.objects.create(center=inv.center, user=u, action="staff_invite_accept", target=inv.name[:200],
                                    detail=inv.get_role_display())
        notify(inv.created_by, f"انضم {inv.name} لفريق المركز بصفة {inv.get_role_display()}", "/staff/")
        login(request, u, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, f"مرحباً {inv.name}! تم إنشاء حسابك في {inv.center.name}. ادخل لاحقاً باسم المستخدم «{username}».")
        return redirect("/")
    return render(request, "core/staff_invite_accept.html", ctx)
