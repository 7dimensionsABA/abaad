"""استعادة كلمة المرور بالبريد.

- يقبل البريد أو الجوال أو اسم المستخدم، ويرسل رابطاً لبريد الحساب المسجل.
- الرد واحد دائماً سواء وُجد الحساب أم لا، حتى لا تُستغل الصفحة لمعرفة الحسابات.
- الرابط صالح لساعة واحدة (PASSWORD_RESET_TIMEOUT) ولمرة واحدة، ويبطل عند تغيير كلمة المرور.
- حد للطلبات: 5 في الساعة لكل عنوان IP ولكل معرّف.
- لا يتجاوز التحقق الثنائي: بعد التعيين يسجّل المستخدم دخوله بالطريقة المعتادة.
"""
import hashlib
import logging

from django import forms
from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .invites import normalize_phone
from .models import AuditLog, User

log = logging.getLogger("core")

RATE_LIMIT = 5
RATE_WINDOW = 60 * 60


class ResetRequestForm(forms.Form):
    ident = forms.CharField(label="البريد أو الجوال أو اسم المستخدم", max_length=150,
                            widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True}))


def find_users(ident):
    """الحسابات النشطة المطابقة للمعرّف والتي لها بريد وكلمة مرور قابلة للاستخدام."""
    ident = (ident or "").strip()
    if not ident:
        return []
    found = {}
    if "@" in ident:
        for u in User.objects.filter(email__iexact=ident, is_active=True):
            found[u.pk] = u
    else:
        for u in User.objects.filter(username=ident, is_active=True):
            found[u.pk] = u
        phone = normalize_phone(ident)
        if phone:
            for u in User.objects.filter(phone__endswith=phone[-9:], is_active=True):
                if normalize_phone(u.phone) == phone:
                    found[u.pk] = u
    return [u for u in found.values() if u.email and u.has_usable_password()]


def _client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR", "")) or "?"


def _over_limit(key):
    n = cache.get(key, 0)
    if n >= RATE_LIMIT:
        return True
    cache.set(key, n + 1, RATE_WINDOW)
    return False


def _mail_ready():
    # بدون خادم بريد لا نطبع الروابط في السجلات؛ بيئة الاختبار تستخدم صندوقاً في الذاكرة
    return bool(settings.EMAIL_HOST) or "locmem" in settings.EMAIL_BACKEND


def _send_link(request, u):
    uid = urlsafe_base64_encode(force_bytes(u.pk))
    token = default_token_generator.make_token(u)
    link = request.build_absolute_uri(reverse("password_reset_confirm", args=[uid, token]))
    name = u.display_name or u.username
    text = (f"مرحباً {name}،\n\n"
            f"وصلنا طلب لاستعادة كلمة المرور لحسابك في أبعاد (اسم المستخدم: {u.username}).\n"
            f"لتعيين كلمة مرور جديدة افتح الرابط التالي خلال ساعة:\n{link}\n\n"
            "إن لم تطلب ذلك فتجاهل هذه الرسالة، ولن يتغير شيء في حسابك.\n\n"
            "أبعاد")
    send_mail("استعادة كلمة المرور — أبعاد", text, settings.DEFAULT_FROM_EMAIL, [u.email])


def reset_request(request):
    if request.user.is_authenticated:
        return redirect("password_change")
    form = ResetRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ident = form.cleaned_data["ident"].strip()
        if _over_limit(f"pwreset:ip:{_client_ip(request)}") or _over_limit("pwreset:id:" + hashlib.sha256(ident.lower().encode()).hexdigest()):
            log.warning("password reset rate limit hit")
            return redirect("password_reset_done")
        users = find_users(ident)
        if users and not _mail_ready():
            log.warning("password reset requested but EMAIL_HOST is not configured; no email sent")
        elif users:
            for u in users:
                try:
                    _send_link(request, u)
                    AuditLog.objects.create(center=u.center, user=u, action="password_reset_request", target=u.username)
                except Exception:  # لا نكشف للمستخدم فشل الإرسال؛ يظهر في السجلات
                    log.exception("password reset email failed for user %s", u.pk)
        return redirect("password_reset_done")
    return render(request, "core/password_reset.html", {"form": form})


def reset_done(request):
    return render(request, "core/password_reset_done.html")


class ResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "core/password_reset_confirm.html"
    success_url = reverse_lazy("password_reset_complete")
    post_reset_login = False

    def form_valid(self, form):
        resp = super().form_valid(form)
        u = form.user
        AuditLog.objects.create(center=u.center, user=u, action="password_reset", target=u.username)
        try:  # فك قفل محاولات الدخول الخاطئة لهذا الحساب
            from axes.models import AccessAttempt
            names = [x for x in (u.username, u.email, u.phone) if x]
            AccessAttempt.objects.filter(username__in=names).delete()
        except Exception:
            log.exception("could not clear axes lockout")
        return resp


def reset_complete(request):
    return render(request, "core/password_reset_complete.html")
