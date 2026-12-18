"""يحدد المركز الحالي لكل طلب حتى تبقى بيانات كل مركز معزولة."""
from urllib.parse import quote

from django.conf import settings
from django.shortcuts import redirect, render
from django_otp import user_has_device

from .models import Center

OPEN_PATHS = ("/login", "/logout", "/static/", "/admin/", "/platform", "/no-center", "/signup", "/r/", "/p/", "/pro/")


class CenterMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.center = None
        u = getattr(request, "user", None)
        if u and u.is_authenticated:
            if u.is_platform:
                cid = request.session.get("center_id")
                if cid:
                    request.center = Center.objects.filter(pk=cid).first()
            else:
                request.center = u.center
                if request.center and request.center.expire_trial_if_due():
                    from django.contrib import messages
                    messages.info(request, "انتهت التجربة المجانية وعاد حسابكم إلى باقة «انطلاقة». بياناتكم محفوظة، واشتركوا لاستعادة كل المزايا.")
                if request.center and not request.center.subscription_ok and not request.path.startswith(OPEN_PATHS):
                    return render(request, "core/suspended.html", {"center": request.center}, status=403)
            # معاينة باقة أقل (لمدير المركز ومدير المنصة): العرض فقط، دون تغيير الباقة الفعلية
            pv = request.session.get("preview_plan")
            if pv and request.center and (u.is_platform or u.role == "center_admin"):
                request.center.preview_plan = pv
        return self.get_response(request)


TWO_FACTOR_EXEMPT = ("/login", "/logout", "/2fa/", "/static/", "/favicon", "/invite/", "/transfer/")


def two_factor_role(user):
    """هل دور المستخدم من الأدوار التي يُلزمها المركز المشترك بالتحقق الثنائي؟"""
    roles = getattr(settings, "REQUIRE_2FA_ROLES", [])
    return user.role in roles or (user.is_platform and "platform" in roles)


def in_running_trial(user):
    """حساب في تجربة مجانية جارية (بدأت بالتسجيل الذاتي ولها تاريخ انتهاء)."""
    from .permissions import TRIAL_PLANS
    c = getattr(user, "center", None)
    return (not user.is_platform and c is not None and c.plan in TRIAL_PLANS and c.subscription_ends is not None)


def two_factor_deferred(user):
    """التحقق الثنائي اختياري خلال التجربة المجانية، ويصبح إلزامياً عند الاشتراك الفعلي."""
    return two_factor_role(user) and in_running_trial(user)


def two_factor_required(user):
    return two_factor_role(user) and not in_running_trial(user)


class TwoFactorMiddleware:
    """من فعّل التحقق الثنائي يُطلب منه الرمز بعد الدخول، ومن دوره يُلزمه به يُحوَّل لتفعيله أولاً."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = getattr(request, "user", None)
        if u and u.is_authenticated and not request.path.startswith(TWO_FACTOR_EXEMPT):
            nxt = quote(request.get_full_path())
            if user_has_device(u, confirmed=True):
                if not u.is_verified():
                    return redirect(f"/2fa/verify/?next={nxt}")
            elif two_factor_required(u):
                return redirect(f"/2fa/setup/?next={nxt}")
        return self.get_response(request)
