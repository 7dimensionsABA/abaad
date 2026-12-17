"""الجدول: ساعات العمل والإجازات ومنع التعارض واقتراح الأوقات المتاحة.

الأوقات تُحسب بالدقائق من منتصف الليل. التعارض نوعان:
- «مانع» (hard): الأخصائي أو الطفل لديه موعد متداخل، أو إجازة/عطلة. لا يُحجز.
- «تنبيه» (soft): خارج ساعات العمل المحددة. يُحجز فقط بتأكيد من يملك إدارة الحضور.
"""
from datetime import datetime, time as dtime, timedelta

from django.db import transaction
from django.db.models import Q

from .models import Appointment, Child, TimeOff, User, WorkHours

DEFAULT_MINUTES = 60
STEP = 15
ACTIVE = ("scheduled", "attended")  # الغياب لا يشغل الوقت
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def mins(t):
    return t.hour * 60 + t.minute if t else None


def to_time(m):
    m = max(0, min(23 * 60 + 59, int(m)))
    return dtime(m // 60, m % 60)


def fmt(m):
    return f"{int(m) // 60:02d}:{int(m) % 60:02d}"


def service_of(a):
    return a.service if a.service_id else (a.package.service if a.package_id and a.package and a.package.service_id else None)


def duration(a):
    sv = a.service if a.service_id else None
    return (a.minutes or (a.package.minutes if a.package_id and a.package else None)
            or (sv.minutes if sv else None) or DEFAULT_MINUTES)


def buffers(service):
    """(قبل، بعد) بالدقائق: وقت فاصل يُحجز للأخصائي حول الجلسة."""
    return (service.buffer_before, service.buffer_after) if service else (0, 0)


def busy_span(a):
    """فترة انشغال الأخصائي بموعد قائم، شاملة الوقت الفاصل للخدمة."""
    st = mins(a.time)
    b0, b1 = buffers(service_of(a))
    return st - b0, st + duration(a) + b1


def overlap(a0, a1, b0, b1):
    return a0 < b1 and b0 < a1


# ساعات العمل ---------------------------------------------------------------

def hours_map(center, users=None):
    """{user_id|None: {weekday: [(start, end), …]}} لمن له ساعات محددة."""
    qs = WorkHours.objects.filter(center=center)
    if users is not None:
        qs = qs.filter(Q(user__isnull=True) | Q(user__in=users))
    out = {}
    for h in qs:
        out.setdefault(h.user_id, {}).setdefault(h.weekday, []).append((mins(h.start), mins(h.end)))
    return out


def hours_for(center, user_id, weekday, hmap=None):
    """فترات العمل لموظف في يوم: ساعاته الخاصة إن حُددت له أي ساعات، وإلا ساعات المركز. None = غير محددة."""
    hmap = hours_map(center) if hmap is None else hmap
    if user_id and user_id in hmap:
        return sorted(hmap[user_id].get(weekday, []))
    if None in hmap:
        return sorted(hmap[None].get(weekday, []))
    return None


# الإجازات -----------------------------------------------------------------

def offs_on(center, d, user_ids=None):
    """إجازات تشمل اليوم d: [(user_id|None, start, end, reason)]."""
    qs = TimeOff.objects.filter(center=center, start_date__lte=d, end_date__gte=d)
    if user_ids is not None:
        qs = qs.filter(Q(user__isnull=True) | Q(user__in=user_ids))
    out = []
    for o in qs:
        s = mins(o.start_time) if o.start_time else 0
        e = mins(o.end_time) if o.end_time else 24 * 60
        out.append((o.user_id, s, e, o.reason or ("عطلة المركز" if o.user_id is None else "إجازة")))
    return out


# التحقق -------------------------------------------------------------------

def check(center, therapist, child, d, t, minutes=None, exclude=None, service=None):
    """قائمة مشكلات الحجز: [{"kind", "text", "hard"}]. فارغة = متاح.
    الوقت الفاصل للخدمة (قبل/بعد) يُحسب لانشغال الأخصائي فقط، لا للطفل ولا لساعات العمل."""
    issues = []
    minutes = minutes or (service.minutes if service else None) or DEFAULT_MINUTES
    tid = getattr(therapist, "pk", therapist)
    s = mins(t)
    e = s + minutes if s is not None else None
    b0, b1 = buffers(service)
    uids = [tid] if tid else []
    for uid, os, oe, reason in offs_on(center, d, uids):
        if s is None or overlap(s, e, os, oe):
            who = "المركز" if uid is None else "الأخصائي"
            issues.append({"kind": "off", "hard": True, "text": f"{reason} ({who})"})
    busy = Appointment.objects.filter(date=d, status__in=ACTIVE).select_related("package__service", "service", "child", "therapist")
    if exclude:
        busy = busy.exclude(pk=getattr(exclude, "pk", exclude))
    for a in busy.filter(Q(child=child) | Q(therapist_id=tid) if tid else Q(child=child)):
        a_s = mins(a.time)
        if s is None or a_s is None:
            if a.child_id == getattr(child, "pk", child):
                issues.append({"kind": "child", "hard": True, "text": f"للطفل موعد آخر في هذا اليوم"})
            continue
        same_child = a.child_id == getattr(child, "pk", child)
        if same_child and overlap(s, e, a_s, a_s + duration(a)):
            sv = service_of(a)
            issues.append({"kind": "child", "hard": True,
                           "text": f"للطفل موعد متداخل {fmt(a_s)}" + (f" ({sv})" if sv else "") + (f" مع {a.therapist}" if a.therapist else "")})
        elif tid and a.therapist_id == tid:
            bs, be = busy_span(a)
            if overlap(s - b0, e + b1, bs, be):
                gap = "" if overlap(s, e, a_s, a_s + duration(a)) else " (يشمل الوقت الفاصل)"
                issues.append({"kind": "therapist", "hard": True,
                               "text": f"الأخصائي مشغول {fmt(a_s)}–{fmt(a_s + duration(a))} مع {a.child.name}{gap}"})
    if service and tid and service.pk and service.providers.exists() and not service.providers.filter(pk=tid).exists():
        issues.append({"kind": "service", "hard": False, "text": f"الأخصائي غير معيّن لخدمة {service}"})
    if s is not None and tid:
        hrs = hours_for(center, tid, d.weekday())
        if hrs is not None and not any(hs <= s and e <= he for hs, he in hrs):
            issues.append({"kind": "hours", "hard": False,
                           "text": "خارج ساعات العمل" + (f" ({'، '.join(f'{fmt(a)}–{fmt(b)}' for a, b in hrs)})" if hrs else " (يوم إجازة أسبوعية)")})
    return issues


def lock(therapists=(), children=()):
    """يقفل صفوف الأخصائيين والأطفال المعنيين حتى نهاية المعاملة الحالية (PostgreSQL: SELECT … FOR UPDATE).
    حجزان متزامنان لنفس الأخصائي أو نفس الطفل يُنفَّذان واحداً بعد الآخر، فيرى الثاني موعد الأول ويُمنع.
    يُستدعى داخل transaction.atomic() قبل check() ثم الحفظ. الترتيب ثابت (حسب المعرّف) لتجنب الجمود."""
    tids = sorted({getattr(t, "pk", t) for t in therapists if t})
    cids = sorted({getattr(c, "pk", c) for c in children if c})
    if tids:
        list(User.objects.select_for_update().filter(pk__in=tids).order_by("pk").values_list("pk", flat=True))
    if cids:
        list(Child.objects.select_for_update().filter(pk__in=cids).order_by("pk").values_list("pk", flat=True))


def blocking(issues, force=False):
    return [i for i in issues if i["hard"] or not force]


def free_slots(center, therapist, child, d, minutes=None, limit=None, exclude=None, service=None):
    """الأوقات المتاحة في يوم داخل ساعات العمل (أو 8:00–20:00 إن لم تُحدد)."""
    minutes = minutes or (service.minutes if service else None) or DEFAULT_MINUTES
    b0, b1 = buffers(service)
    tid = getattr(therapist, "pk", therapist)
    hrs = hours_for(center, tid, d.weekday()) if tid else None
    if hrs is None:
        hrs = [(8 * 60, 20 * 60)]
    blocks = [(s, e) for uid, s, e, _ in offs_on(center, d, [tid] if tid else [])]
    tblocks = []  # انشغال الأخصائي (مع الوقت الفاصل)
    busy = Appointment.objects.filter(date=d, status__in=ACTIVE, time__isnull=False).select_related("package__service", "service")
    if exclude:
        busy = busy.exclude(pk=getattr(exclude, "pk", exclude))
    busy = busy.filter(Q(child=child) | Q(therapist_id=tid)) if tid else busy.filter(child=child)
    cid = getattr(child, "pk", child)
    for a in busy:
        if a.child_id == cid:
            blocks.append((mins(a.time), mins(a.time) + duration(a)))
        if tid and a.therapist_id == tid:
            tblocks.append(busy_span(a))
    out = []
    for hs, he in hrs:
        m = hs + (-hs) % STEP
        while m + minutes <= he:
            if not any(overlap(m, m + minutes, bs, be) for bs, be in blocks) and \
                    not any(overlap(m - b0, m + minutes + b1, bs, be) for bs, be in tblocks):
                out.append(m)
                if limit and len(out) >= limit:
                    return out
            m += STEP
    return out


def suggest(center, therapist, child, d, t, minutes=None, exclude=None, days=14, n=6, service=None):
    """أقرب أوقات متاحة: نفس اليوم ثم الأيام التالية، مع تفضيل نفس الساعة."""
    want = mins(t) if t else None
    out = []
    for i in range(days):
        day = d + timedelta(days=i)
        slots = free_slots(center, therapist, child, day, minutes, exclude=exclude, service=service)
        if not slots:
            continue
        if want is not None:
            slots.sort(key=lambda m: abs(m - want))
        for m in slots[: (3 if i == 0 else 1)]:
            out.append({"date": f"{day:%Y-%m-%d}", "time": fmt(m), "label": f"{DAYS[day.weekday()]} {day.day}/{day.month} · {fmt(m)}"})
        if len(out) >= n:
            break
    return out[:n]


def parse_date(v):
    try:
        return datetime.strptime(v or "", "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_time(v):
    try:
        return datetime.strptime((v or "")[:5], "%H:%M").time()
    except ValueError:
        return None
