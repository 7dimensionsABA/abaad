"""أولياء الأمور: الدعوة عبر واتساب أو البريد، التفعيل والموافقة، وفك الربط."""
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import mailer
from . import invites as I
from . import permissions as P
from .access import audit, get_child, requires, visible_children
from .models import AuditLog, ParentConsent, ParentInvite, User


def _back(child):
    return redirect(f"/children/{child.pk}/?tab=info#parents")


def find_parent(center, phone="", email=""):
    """حساب ولي أمر موجود في نفس المركز بنفس الجوال أو البريد (للإخوة)."""
    qs = User.objects.filter(center=center, role="parent")
    if phone:
        for u in qs.filter(phone__endswith=phone[-9:]):
            if I.normalize_phone(u.phone) == phone:
                return u
    if email:
        return qs.filter(email__iexact=email).first()
    return None


def parents_ctx(request, child):
    return {
        "parents": child.parents.all(),
        "consents": {c.user_id: c for c in child.consents.all()},
        "invites": child.parent_invites.exclude(status="accepted").exclude(status="revoked"),
        "relations": ParentInvite.RELATIONS,
        "can_invite": P.can(request, "parents_invite") and P.has_feature(request.center, "parent_portal"),
        "portal_on": P.has_feature(request.center, "parent_portal"),
        "smtp_on": bool(settings.EMAIL_HOST),
    }


@require_POST
@requires("parents_invite", feature="parent_portal")
def invite_create(request, pk):
    child = get_child(request, pk)
    name = request.POST.get("name", "").strip()[:150]
    raw_phone = request.POST.get("phone", "").strip()
    phone = I.normalize_phone(raw_phone)
    email = request.POST.get("email", "").strip()[:254]
    relation = request.POST.get("relation") if request.POST.get("relation") in dict(ParentInvite.RELATIONS) else "guardian"
    if raw_phone and not phone:
        messages.error(request, "رقم الجوال غير صحيح. اكتبه مثل 05XXXXXXXX")
        return _back(child)
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        messages.error(request, "البريد الإلكتروني غير صحيح")
        return _back(child)
    if not name or not (phone or email):
        messages.error(request, "اكتب اسم ولي الأمر ورقم جواله أو بريده")
        return _back(child)
    existing = find_parent(request.center, phone, email)
    if existing:
        child.parents.add(existing)
        if not existing.is_active:
            existing.is_active = True
            existing.save(update_fields=["is_active"])
        audit(request, "parent_link", child, existing.name)
        messages.success(request, f"لولي الأمر {existing.name} حساب في المركز، فرُبط بالطفل مباشرة بدون دعوة.")
        return _back(child)
    same = Q()
    if phone:
        same |= Q(phone=phone)
    if email:
        same |= Q(email__iexact=email)
    child.parent_invites.filter(same, status="pending").update(status="revoked")
    inv = ParentInvite.objects.create(center=request.center, child=child, name=name, phone=phone, email=email,
                                      relation=relation, created_by=request.user)
    if not child.guardian_name:
        child.guardian_name, child.guardian_phone = name, raw_phone
        child.save(update_fields=["guardian_name", "guardian_phone"])
    audit(request, "parent_invite_create", child, name)
    messages.success(request, "أُنشئت الدعوة. أرسلها الآن عبر واتساب أو البريد.")
    return redirect(f"/children/{child.pk}/?tab=info&new_invite={inv.pk}#parents")


def _invite_for(request, iid):
    return get_object_or_404(ParentInvite, pk=iid, center=request.center, child__in=visible_children(request))


@require_POST
@requires("parents_invite", feature="parent_portal")
def invite_send(request, iid):
    inv = _invite_for(request, iid)
    via = request.POST.get("via")
    if inv.status != "pending" or via not in ("whatsapp", "email", "link"):
        messages.error(request, "لا يمكن إرسال هذه الدعوة")
        return _back(inv.child)
    if via == "whatsapp" and not inv.phone or via == "email" and not inv.email:
        messages.error(request, "لا يوجد رقم جوال أو بريد لهذه الطريقة")
        return _back(inv.child)
    return render(request, "core/invite_send.html", issue(request, inv, via))


def issue(request, inv, via):
    """رابط جديد في كل إرسال (ويبطل السابق)، ويرسله بالبريد إن أمكن. يعيد سياق صفحة الإرسال."""
    raw, h = I.new_token()  # رابط جديد في كل إرسال، ويبطل الرابط السابق
    inv.token_hash, inv.attempts = h, 0
    inv.expires_at = timezone.now() + timedelta(hours=I.INVITE_HOURS)
    inv.sent_via, inv.sent_at = via, timezone.now()
    inv.save(update_fields=["token_hash", "attempts", "expires_at", "sent_via", "sent_at"])
    link = request.build_absolute_uri(f"/invite/{raw}/")
    text = I.message(inv, link)
    subject = f"دعوة من {inv.center.name} لمتابعة تقدم طفلك"
    sent_now = False
    if via == "email" and settings.EMAIL_HOST:
        try:
            mailer.send(subject, text, inv.email, button="تفعيل حسابي", center=inv.center.name)
            sent_now = True
        except Exception:  # noqa: BLE001 — نعرض الرابط بدل الفشل
            logging.getLogger("core").exception("email send failed")
            messages.error(request, "تعذر الإرسال من بريد المنصة. استخدم «فتح البريد» أو انسخ الرابط.")
    audit(request, "parent_invite_send", inv.child, f"{inv.name} via {via}")
    return {"inv": inv, "via": via, "link": link, "sent_now": sent_now, "child": inv.child, "nav": "children",
            "wa": I.whatsapp_url(inv.phone, text) if inv.phone else "",
            "mail": I.mailto_url(inv.email, subject, text) if inv.email else ""}


@require_POST
@requires("parents_invite", feature="parent_portal")
def invite_revoke(request, iid):
    inv = _invite_for(request, iid)
    if inv.status == "pending":
        inv.status = "revoked"
        inv.save(update_fields=["status"])
        audit(request, "parent_invite_revoke", inv.child, inv.name)
        messages.success(request, "أُلغيت الدعوة")
    return _back(inv.child)


@require_POST
@requires("parents_invite")
def parent_unlink(request, pk, uid):
    child = get_child(request, pk)
    u = get_object_or_404(child.parents, pk=uid)
    child.parents.remove(u)
    if not u.parent_children.exists():
        u.is_active = False  # لا أطفال مرتبطون: يُوقف الحساب ولا يُحذف
        u.save(update_fields=["is_active"])
    audit(request, "parent_unlink", child, u.name)
    messages.success(request, f"فُك ربط {u.name} بالطفل")
    return _back(child)


@require_POST
@requires("parents_invite")
def parent_toggle(request, pk, uid):
    """إيقاف حساب ولي الأمر أو إعادة تفعيله من ملف الطفل (أولياء الأمور لا يظهرون في قائمة الفريق)."""
    child = get_child(request, pk)
    u = get_object_or_404(child.parents, pk=uid, role="parent")
    u.is_active = not u.is_active
    u.save(update_fields=["is_active"])
    audit(request, "parent_activate" if u.is_active else "parent_deactivate", child, u.name)
    messages.success(request, f"{'فُعّل' if u.is_active else 'أُوقف'} حساب {u.name}")
    return _back(child)


# ---------------------------------------------------------------- صفحة التفعيل (بدون دخول)
def _client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR")) or None
    return ip


def _unique_username(base):
    base = (base or "parent")[:140]
    name, n = base, 1
    while User.objects.filter(username=name).exists():
        n += 1
        name = f"{base}{n}"
    return name


def invite_accept(request, token):
    inv = ParentInvite.objects.select_related("child", "center").filter(token_hash=I.hash_token(token)).first()
    ok = (inv and inv.state == "pending" and inv.center.is_active and inv.center.subscription_ok and inv.child.is_active)
    if not ok:
        return render(request, "core/invite_accept.html", {"invalid": True}, status=410 if inv else 404)
    ctx = {"inv": inv, "first": inv.child.name.split()[0], "consent": I.CONSENT_TEXT, "ask_digits": bool(inv.phone)}
    if request.user.is_authenticated:
        ctx["logged_in"] = True
        return render(request, "core/invite_accept.html", ctx)
    if request.method == "POST":
        errors = []
        if inv.phone and request.POST.get("digits", "").strip()[-4:] != inv.phone[-4:]:
            inv.attempts += 1
            if inv.attempts >= I.MAX_ATTEMPTS:
                inv.status = "revoked"
                AuditLog.objects.create(center=inv.center, action="parent_invite_locked", target=inv.child.name[:200], detail=inv.name)
            inv.save(update_fields=["attempts", "status"])
            if inv.status == "revoked":
                return render(request, "core/invite_accept.html", {"invalid": True, "locked": True}, status=410)
            errors.append(f"آخر 4 أرقام من الجوال غير صحيحة (بقي {I.MAX_ATTEMPTS - inv.attempts} محاولات)")
        p1, p2 = request.POST.get("password1", ""), request.POST.get("password2", "")
        if p1 != p2:
            errors.append("كلمتا المرور غير متطابقتين")
        if not request.POST.get("consent"):
            errors.append("الموافقة على معالجة البيانات مطلوبة لتفعيل الحساب")
        candidate = User(username=inv.phone or inv.email, email=inv.email, display_name=inv.name)
        if p1 and p1 == p2:
            try:
                validate_password(p1, candidate)
            except ValidationError as e:
                errors += e.messages
        if errors:
            ctx["errors"] = errors
            return render(request, "core/invite_accept.html", ctx, status=400)
        with transaction.atomic():
            u = find_parent(inv.center, inv.phone, inv.email)
            created = u is None
            if created:
                u = User(username=_unique_username(inv.phone or inv.email.split("@")[0]), role="parent", center=inv.center,
                         phone=inv.phone, email=inv.email, display_name=inv.name)
                u.set_password(p1)
                u.save()
            inv.child.parents.add(u)
            ParentConsent.objects.create(user=u, child=inv.child, version=I.CONSENT_VERSION, text=I.CONSENT_TEXT, ip=_client_ip(request))
            inv.status, inv.accepted_at, inv.user, inv.token_hash = "accepted", timezone.now(), u, ""
            inv.save(update_fields=["status", "accepted_at", "user", "token_hash"])
            AuditLog.objects.create(center=inv.center, user=u, action="parent_invite_accept", target=inv.child.name[:200], detail=inv.name)
        if not created:
            messages.success(request, "لديك حساب سابق، ورُبط طفلك به. ادخل بكلمة مرورك الحالية.")
            return redirect("login")
        login(request, u, backend="django.contrib.auth.backends.ModelBackend")
        intake = getattr(inv.child, "intake", None) if hasattr(inv.child, "intake") else None
        if not intake or intake.status == "draft":  # الخطوة التالية: استمارة الطفل
            return redirect(f"/parent/child/{inv.child_id}/intake/?welcome=1")
        return redirect("parent_home")
    return render(request, "core/invite_accept.html", ctx)
