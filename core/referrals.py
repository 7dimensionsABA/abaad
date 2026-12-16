"""نظام الإحالات: لكل مركز رابط، والمركز الجديد الذي يشترك بباقة مدفوعة يكافَأ هو ومن أحاله.

المكافأة: REWARD_DAYS يوماً تُضاف إلى نهاية الاشتراك لكل منهما، مرة واحدة لكل مركز مُحال.
المُحيل الذي ليس في باقة مدفوعة تُحفظ أيامه رصيداً (referral_credit_days) وتُضاف عند أول اشتراك مدفوع له.
"""
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

REWARD_DAYS = 60
PAID_PLANS = ("pro", "center")
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # بلا O/0 و I/1 حتى لا تلتبس


def new_code():
    from .models import Center
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(7))
        if not Center.objects.filter(referral_code=code).exists():
            return code


def ensure_code(center):
    if not center.referral_code:
        center.referral_code = new_code()
        center.save(update_fields=["referral_code"])
    return center.referral_code


def _extend(center, days):
    """تمديد الاشتراك من تاريخ نهايته أو من اليوم إن كان منتهياً. الاشتراك بلا نهاية لا يحتاج تمديداً."""
    if center.subscription_ends is None:
        return
    base = max(center.subscription_ends, timezone.localdate())
    center.subscription_ends = base + timedelta(days=days)
    center.save(update_fields=["subscription_ends"])


def _log(center, user, action, detail):
    from .models import AuditLog
    AuditLog.objects.create(center=center, user=user if user and user.is_authenticated else None,
                            action=action, target=center.name[:200], detail=detail[:2000])


def _notify(center, text):
    from . import mailer
    from .models import User
    to = list(User.objects.filter(center=center, role="center_admin", is_active=True)
              .exclude(email="").values_list("email", flat=True))
    if to:
        try:
            mailer.send("مكافأة إحالة من أبعاد", text, to, center=center)
        except Exception:  # البريد لا يوقف حفظ المكافأة
            pass


def apply_rewards(center, user=None):
    """يُستدعى بعد حفظ المركز من لوحة المنصة. يعيد وصفاً لما طُبّق (للرسائل)."""
    done = []
    if center.plan not in PAID_PLANS:
        return done
    # 1) رصيد مؤجل لهذا المركز من إحالات سابقة
    if center.referral_credit_days:
        days = center.referral_credit_days
        center.referral_credit_days = 0
        center.save(update_fields=["referral_credit_days"])
        _extend(center, days)
        _log(center, user, "referral_credit_used", f"{days} يوماً")
        done.append(f"أُضيف رصيد إحالات {days} يوماً إلى {center.name}")
    # 2) مكافأة المركز المُحال ومن أحاله، مرة واحدة
    ref = center.referred_by
    if ref and ref.pk != center.pk and not center.referral_rewarded_at:
        center.referral_rewarded_at = timezone.localdate()
        center.save(update_fields=["referral_rewarded_at"])
        _extend(center, REWARD_DAYS)
        _log(center, user, "referral_reward", f"مُحال من {ref.name}: {REWARD_DAYS} يوماً")
        if ref.plan in PAID_PLANS:
            _extend(ref, REWARD_DAYS)
            note = f"أُضيف {REWARD_DAYS} يوماً إلى اشتراككم"
        else:
            ref.referral_credit_days += REWARD_DAYS
            ref.save(update_fields=["referral_credit_days"])
            note = f"حُفظ لكم {REWARD_DAYS} يوماً مجانية تُضاف عند اشتراككم في باقة مدفوعة"
        _log(ref, user, "referral_reward", f"أحال {center.name}: {REWARD_DAYS} يوماً")
        _notify(ref, f"مرحباً،\n\nاشترك «{center.name}» في أبعاد عن طريق رابط الإحالة الخاص بكم. شكراً لكم!\n\n{note}.")
        done.append(f"مكافأة الإحالة: {REWARD_DAYS} يوماً لـ{center.name} ولـ{ref.name}")
    return done


def notify_lead(lead):
    from . import mailer
    to = getattr(settings, "PLATFORM_NOTIFY_EMAIL", "") or "info@abadc.com.sa"
    text = (f"طلب تجربة جديد عن طريق إحالة «{lead.referrer.name}»\n\n"
            f"المركز: {lead.center_name}\nالمسؤول: {lead.contact_name}\nالجوال: {lead.phone}\n"
            f"البريد: {lead.email or '—'}\nالمدينة: {lead.city or '—'}\nعدد الأطفال: {lead.children_count or '—'}")
    try:
        mailer.send("طلب تجربة عبر إحالة", text, [to])
    except Exception:
        pass
