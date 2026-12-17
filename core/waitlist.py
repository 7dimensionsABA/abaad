"""قائمة الانتظار الذكية: عند تفرّغ موعد نقترح من ينتظر وقتاً مثله.

المطابقة: اليوم ضمن الأيام المفضلة (أو أي يوم)، والوقت ضمن النافذة المفضلة، والخدمة نفسها (أو بلا تحديد)،
والأخصائي المفضل (أو أي أخصائي)، وأن يكون الطفل المسجّل غير مشغول في ذلك الوقت. الأقدم انتظاراً أولاً.
"""
from django.utils import timezone

from . import scheduling as SC


def matches(entry, d, t, minutes, therapist_id=None, service_id=None):
    reasons = []
    if entry.days and d.weekday() not in entry.days:
        return None
    if t:
        s = SC.mins(t)
        if entry.time_from and s < SC.mins(entry.time_from):
            return None
        if entry.time_to and s + minutes > SC.mins(entry.time_to):
            return None
    if entry.service_id and service_id and entry.service_id != service_id:
        return None
    if entry.therapist_id and therapist_id and entry.therapist_id != therapist_id:
        return None
    if entry.child_id:
        if any(i["hard"] for i in SC.check(entry.center, None, entry.child, d, t, minutes) if i["kind"] in ("child", "off")):
            return None
    if entry.therapist_id and entry.therapist_id == therapist_id:
        reasons.append("أخصائيه المفضل")
    if entry.service_id and entry.service_id == service_id:
        reasons.append("الخدمة نفسها")
    return {"entry": entry, "reasons": reasons, "waiting_days": (timezone.now() - entry.created_at).days}


def candidates(center, d, t, minutes=None, therapist_id=None, service_id=None, limit=5):
    from .models import WaitlistEntry
    minutes = minutes or SC.DEFAULT_MINUTES
    out = []
    for e in (WaitlistEntry.objects.filter(center=center, status="waiting")
              .select_related("child", "service", "therapist", "center").order_by("created_at")):
        m = matches(e, d, t, minutes, therapist_id, service_id)
        if m:
            out.append(m)
            if len(out) >= limit:
                break
    # المفضّل لنفس الأخصائي/الخدمة أولاً، ثم الأقدم
    out.sort(key=lambda m: (-len(m["reasons"]), -m["waiting_days"]))
    return out
