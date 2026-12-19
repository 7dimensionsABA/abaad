"""التحقق الثنائي (TOTP عبر تطبيقات مثل Google Authenticator أو Microsoft Authenticator) ورموز الاستعادة."""
import secrets

import qrcode
import qrcode.image.svg
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST
from django_otp import login as otp_login
from django_otp import match_token, user_has_device
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from . import permissions as P
from .access import audit, requires
from .middleware import two_factor_deferred, two_factor_required
from .models import User


def _next(request, default="/"):
    n = request.POST.get("next") or request.GET.get("next") or default
    return n if url_has_allowed_host_and_scheme(n, allowed_hosts={request.get_host()}, require_https=request.is_secure()) else default


def _qr_svg(url):
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    return mark_safe(img.to_string(encoding="unicode"))


def _new_backup_codes(user):
    dev, _ = StaticDevice.objects.get_or_create(user=user, name="backup")
    dev.token_set.all().delete()
    codes = [f"{secrets.randbelow(10**8):08d}" for _ in range(8)]
    for c in codes:
        StaticToken.objects.create(device=dev, token=c)
    return codes


@login_required
def setup(request):
    u = request.user
    if user_has_device(u, confirmed=True) and not request.GET.get("again"):
        return redirect("security")
    dev = TOTPDevice.objects.filter(user=u, confirmed=False).first() or TOTPDevice.objects.create(user=u, name="تطبيق المصادقة", confirmed=False)
    if request.method == "POST":
        if dev.verify_token((request.POST.get("code") or "").replace(" ", "")):
            dev.confirmed = True
            dev.save()
            TOTPDevice.objects.filter(user=u, confirmed=True).exclude(pk=dev.pk).delete()
            otp_login(request, dev)
            codes = _new_backup_codes(u)
            audit(request, "2fa_enabled", u.username)
            return render(request, "core/backup_codes.html", {"codes": codes, "next": _next(request)})
        messages.error(request, "الرمز غير صحيح. تأكد من وقت الجوال وأدخل الرمز الحالي.")
    import base64
    b32 = base64.b32encode(dev.bin_key).decode().rstrip("=")
    return render(request, "core/two_factor_setup.html", {
        "qr": _qr_svg(dev.config_url), "secret": " ".join(b32[i:i + 4] for i in range(0, len(b32), 4)),
        "required": two_factor_required(u), "deferred": two_factor_deferred(u), "next": _next(request)})


@login_required
def verify(request):
    u = request.user
    if not user_has_device(u, confirmed=True):
        return redirect("two_factor_setup")
    if u.is_verified():
        return redirect(_next(request))
    if request.method == "POST":
        dev = match_token(u, (request.POST.get("code") or "").replace(" ", ""))
        if dev:
            otp_login(request, dev)
            if isinstance(dev, StaticDevice):
                left = dev.token_set.count()
                messages.warning(request, f"استخدمت رمز استعادة. بقي لديك {left}. أنشئ رموزاً جديدة من صفحة «الأمان».")
            return redirect(_next(request))
        messages.error(request, "الرمز غير صحيح.")
    return render(request, "core/two_factor_verify.html", {"next": _next(request)})


@login_required
def security(request):
    u = request.user
    enabled = user_has_device(u, confirmed=True)
    backup = StaticDevice.objects.filter(user=u, name="backup").first()
    return render(request, "core/security.html", {
        "enabled": enabled, "required": two_factor_required(u), "deferred": two_factor_deferred(u), "nav": "security",
        "backup_left": backup.token_set.count() if backup else 0})


@require_POST
@login_required
def regenerate_codes(request):
    if not user_has_device(request.user, confirmed=True):
        return redirect("two_factor_setup")
    codes = _new_backup_codes(request.user)
    audit(request, "2fa_codes_regenerated", request.user.username)
    return render(request, "core/backup_codes.html", {"codes": codes, "next": "/2fa/"})


@require_POST
@login_required
def disable(request):
    u = request.user
    if two_factor_required(u):
        raise PermissionDenied("التحقق الثنائي إلزامي لدورك")
    if not match_token(u, (request.POST.get("code") or "").replace(" ", "")):
        messages.error(request, "أدخل رمزاً صحيحاً لتأكيد الإيقاف.")
        return redirect("security")
    TOTPDevice.objects.filter(user=u).delete()
    StaticDevice.objects.filter(user=u).delete()
    audit(request, "2fa_disabled", u.username)
    messages.success(request, "تم إيقاف التحقق الثنائي")
    return redirect("security")


@require_POST
@requires("staff_manage")
def reset_user(request, uid):
    """لمن فقد جواله: يمسح أجهزته، ويُطلب منه التفعيل من جديد عند الدخول (إن كان دوره يلزمه)."""
    target = get_object_or_404(User, pk=uid, center=request.center)
    if target.role == "center_admin" and not P.can(request, "settings_manage"):
        raise PermissionDenied
    TOTPDevice.objects.filter(user=target).delete()
    StaticDevice.objects.filter(user=target).delete()
    audit(request, "2fa_reset", target.username)
    messages.success(request, f"أُعيد ضبط التحقق الثنائي لـ {target.name}")
    child = (request.POST.get("child") or "")
    if target.role == "parent" and child.isdigit():
        return redirect(f"/children/{int(child)}/?tab=info#parents")
    return redirect("staff")
