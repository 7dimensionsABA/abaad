"""التسجيل الذاتي: يختار المسجّل نوع حسابه (مركز أو أخصائي مستقل) ثم باقته من الباقات المتاحة لنوعه.
المؤسسات لا تُختار هنا بل بالتواصل معنا. الباقة المدفوعة تبدأ بتجربة 14 يوماً ثم «انطلاقة» المجانية، مع تأكيد البريد قبل إنشاء المركز والحساب."""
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
    from . import permissions as P
    referrer = _referrer(code or request.GET.get("ref") or request.POST.get("ref"))
    # روابط التسويق تختار النوع والباقة مسبقاً: /signup/?type=solo&plan=pro
    kind = request.GET.get("type") if request.GET.get("type") in dict(P.SIGNUP_ACCOUNT_TYPES) else ""
    initial = {}
    if kind:
        plan = request.GET.get("plan")
        initial = {"account_type": kind,
                   "plan": plan if kind in P.PLANS.get(plan, {}).get("for", ()) else P.default_signup_plan(kind)}
    form = SignupForm(request.POST or None, initial=initial)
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
                account_type=d["account_type"], plan=P.PLANS[d["plan"]].get("trial") or d["plan"],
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
    return render(request, "core/signup.html", {"form": form, "referrer": referrer, "geo_json": js_data(),
                                                "trial_days": P.PLANS["trial"]["days"],
                                                "enterprise_price": P.price_label(P.PLANS["center"]),
                                                "launch_discount": P.LAUNCH_DISCOUNT,
                                                "account_types": P.SIGNUP_ACCOUNT_TYPES,
                                                "plans_by_type": {k: P.signup_plans(k) for k, _ in P.SIGNUP_ACCOUNT_TYPES},
                                                "sel_type": form["account_type"].value() or "",
                                                "sel_plan": form["plan"].value() or "",
                                                "terms_url": getattr(settings, "TERMS_URL", ""),
                                                "privacy_url": getattr(settings, "PRIVACY_URL", "")})


def verify(request, token):
    if request.user.is_authenticated:  # مسجّل الدخول (فتح الرابط مرة ثانية مثلاً): لا شيء يحدث
        return redirect("home")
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
        plan = p.plan if p.plan in P.PLANS else "trial"
        days = P.PLANS[plan].get("days", 0)
        center = Center.objects.create(name=p.center_name, phones=p.phone, country=p.country, city=p.city, plan=plan,
                                       account_type=p.account_type,
                                       subscription_ends=timezone.localdate() + timedelta(days=days) if days else None,
                                       referred_by=p.referrer)
        u = User(username=p.email, email=p.email, phone=p.phone, display_name=p.name, role="center_admin", center=center)
        u.password = p.password_hash
        u.save()
        kind_label = dict(P.ACCOUNT_TYPES)[center.account_type]
        AuditLog.objects.create(center=center, user=u, action="self_signup", target=center.name[:200],
                                detail=f"{kind_label} · {P.PLANS[plan]['name']}" + (f" · أحاله: {p.referrer.name}" if p.referrer else ""))
        p.delete()
    if plan == "trial":  # تجربة المحترف تبدأ ببيانات تجريبية واضحة لرؤية الرسوم والتقارير، ويحذفها المدير بزر
        try:
            from . import demo
            demo.seed(center, u)
        except Exception:
            log.exception("demo seed failed")
    login(request, u, backend="django.contrib.auth.backends.ModelBackend")
    notify = getattr(settings, "PLATFORM_NOTIFY_EMAIL", "") or "info@abadc.com.sa"
    try:
        mailer.send("تسجيل جديد في أبعاد",
                    f"تسجيل ذاتي جديد: {kind_label}، بدأ بباقة «{P.PLANS[plan]['name']}».\n\nالاسم: {center.name} — {center.city}\nالمسؤول: {u.display_name}\n"
                    f"البريد: {u.email}\nالجوال: {u.phone}\nأحاله: {p.referrer.name if p.referrer else '—'}", [notify])
    except Exception:
        log.exception("signup notify failed")
    if days:
        paid = "المؤسسات" if plan == "trial_center" else "المحترف"
        messages.success(request, f"أهلاً بك في أبعاد! حساب «{center.name}» جاهز، وكل امتيازات {paid} متاحة لك مجاناً {days} يوماً، "
                                  "ثم تستمر مجاناً في باقة «انطلاقة» إن لم تشترك.")
    else:
        messages.success(request, f"أهلاً بك في أبعاد! حساب «{center.name}» جاهز في باقة «انطلاقة» المجانية. "
                                  "وتقدر الترقية متى شئت.")
    return redirect("home")
