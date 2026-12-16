"""التسجيل الذاتي: تجربة المحترف 14 يوماً ثم «انطلاقة» المجانية، مع تأكيد البريد قبل إنشاء المركز والحساب."""
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from . import mailer
from .forms import SignupForm
from .models import AuditLog, Center, PendingSignup, User

log = logging.getLogger(__name__)
TOKEN_HOURS = 48
RATE_LIMIT, RATE_WINDOW = 5, 60 * 60  # 5 تسجيلات في الساعة لكل عنوان


def _ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR", "")) or "?"


def _over_limit(request):
    key = f"signup:{_ip(request)}"
    n = cache.get(key, 0)
    if n >= RATE_LIMIT:
        return True
    cache.set(key, n + 1, RATE_WINDOW)
    return False


def _referrer(code):
    code = (code or "").strip().upper()
    return Center.objects.filter(referral_code=code, is_active=True).first() if code else None


def signup(request, code=None):
    if request.user.is_authenticated:
        return redirect("home")
    referrer = _referrer(code or request.GET.get("ref") or request.POST.get("ref"))
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if d.get("company"):  # فخ البرامج الآلية
            return render(request, "core/signup_sent.html", {"email": d["email"]})
        if _over_limit(request):
            form.add_error(None, "محاولات كثيرة من هذا الجهاز. حاول بعد ساعة.")
        else:
            PendingSignup.objects.filter(email__iexact=d["email"]).delete()
            p = PendingSignup.objects.create(
                token=secrets.token_urlsafe(32), center_name=d["center_name"].strip(), name=d["name"].strip(),
                email=d["email"], phone=d["phone"], country=d["country"], city=d["city"],
                password_hash=make_password(d["password"]), referrer=referrer)
            link = request.build_absolute_uri(reverse("signup_verify", args=[p.token]))
            try:
                mailer.send("أكّد بريدك لتفعيل حسابك في أبعاد",
                            f"مرحباً {p.name}،\n\nشكراً لتسجيلك في أبعاد. اضغط الزر لتأكيد بريدك وتفعيل حساب «{p.center_name}».\n\n"
                            f"الرابط صالح لمدة {TOKEN_HOURS} ساعة. إذا لم تطلب التسجيل فتجاهل هذه الرسالة.\n\n{link}",
                            [p.email], button="تفعيل الحساب")
            except Exception:
                log.exception("signup mail failed")
                p.delete()
                form.add_error(None, "تعذّر إرسال رسالة التأكيد الآن. حاول بعد قليل.")
            else:
                return render(request, "core/signup_sent.html", {"email": p.email})
    from .geo import js_data
    from . import permissions as P
    return render(request, "core/signup.html", {"form": form, "referrer": referrer, "geo_json": js_data(),
                                                "trial_days": P.PLANS["trial"]["days"],
                                                "terms_url": getattr(settings, "TERMS_URL", ""),
                                                "privacy_url": getattr(settings, "PRIVACY_URL", "")})


def verify(request, token):
    p = PendingSignup.objects.filter(token=token).select_related("referrer").first()
    if not p or p.created_at < timezone.now() - timedelta(hours=TOKEN_HOURS):
        if p:
            p.delete()
        return render(request, "core/signup_invalid.html", status=410)
    if User.objects.filter(email__iexact=p.email).exists():  # سُجّل بالبريد نفسه بطريق آخر بعد الطلب
        p.delete()
        return render(request, "core/signup_invalid.html", {"taken": True}, status=409)
    with transaction.atomic():
        from . import permissions as P
        days = P.PLANS["trial"]["days"]
        center = Center.objects.create(name=p.center_name, phones=p.phone, country=p.country, city=p.city, plan="trial",
                                       subscription_ends=timezone.localdate() + timedelta(days=days), referred_by=p.referrer)
        u = User(username=p.email, email=p.email, phone=p.phone, display_name=p.name, role="center_admin", center=center)
        u.password = p.password_hash
        u.save()
        AuditLog.objects.create(center=center, user=u, action="self_signup", target=center.name[:200],
                                detail=f"أحاله: {p.referrer.name}" if p.referrer else "")
        p.delete()
    login(request, u, backend="django.contrib.auth.backends.ModelBackend")
    notify = getattr(settings, "PLATFORM_NOTIFY_EMAIL", "") or "info@abadc.com.sa"
    try:
        mailer.send("تسجيل جديد في أبعاد",
                    f"سجّل مركز جديد بنفسه وبدأ تجربة المحترف.\n\nالمركز: {center.name} — {center.city}\nالمسؤول: {u.display_name}\n"
                    f"البريد: {u.email}\nالجوال: {u.phone}\nأحاله: {p.referrer.name if p.referrer else '—'}", [notify])
    except Exception:
        log.exception("signup notify failed")
    messages.success(request, f"أهلاً بك في أبعاد! حساب «{center.name}» جاهز، وكل امتيازات المحترف متاحة لك مجاناً {days} يوماً، "
                              "ثم تستمر مجاناً في باقة «انطلاقة» إن لم تشترك.")
    return redirect("home")
