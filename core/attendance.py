"""منطق الباقات والمواعيد وسجل الحضور.

الرصيد: المحتسب = حضر + غاب «تُحسب»، المجدول = المواعيد القادمة، والمتبقي للجدولة = الحجم − المحتسب − المجدول.
الغياب الذي «لا يُحسب» لا يستهلك من الباقة، فيظهر مكانه رصيد يُجدول كتعويض.
"""
from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Appointment, SessionPackage

WEEKDAYS = [(6, "الأحد"), (0, "الاثنين"), (1, "الثلاثاء"), (2, "الأربعاء"), (3, "الخميس"), (4, "الجمعة"), (5, "السبت")]
EDIT_DAYS = 2  # بعد يومين من الموعد يحتاج تعديل الحضور صلاحية إدارة الحضور


def balance(pkg, appts=None):
    appts = list(pkg.appointments.all()) if appts is None else appts
    attended = sum(1 for a in appts if a.status == "attended")
    absent_counted = sum(1 for a in appts if a.status == "absent" and a.counts)
    absent_free = sum(1 for a in appts if a.status == "absent" and not a.counts)
    scheduled = sum(1 for a in appts if a.status == "scheduled")
    used = attended + absent_counted
    to_schedule = max(0, pkg.size - used - scheduled)
    remaining = max(0, pkg.size - used)
    return {"size": pkg.size, "attended": attended, "absent_counted": absent_counted, "absent_free": absent_free,
            "scheduled": scheduled, "used": used, "remaining": remaining, "to_schedule": to_schedule,
            "pct": round(used * 100 / pkg.size) if pkg.size else 0,
            "low": pkg.is_active and 0 < remaining <= 2, "done": remaining == 0,
            "expired": bool(pkg.expires_on and pkg.expires_on < timezone.localdate() and remaining)}


def generate(pkg, weekdays, at_time=None, start=None, therapist=None, limit=None, report=None, minutes=None):
    """يولّد مواعيد على الأيام المختارة حتى يكتمل رصيد الباقة (أو limit).
    at_time: وقت واحد لكل الأيام، أو قاموس {اليوم: الوقت} لوقت مختلف لكل يوم.
    يتجاوز أياماً فيها موعد للطفل، أو عطلة/إجازة، أو يكون الأخصائي مشغولاً في الوقت نفسه.
    الأيام المتجاوزة تُضاف إلى report["skipped"] إن مُرّر report."""
    from . import scheduling as SC
    weekdays = sorted({int(w) for w in weekdays if str(w).isdigit() and 0 <= int(w) <= 6})
    if not weekdays:
        return []
    th = therapist or pkg.therapist
    with transaction.atomic():
        SC.lock([th], [pkg.child_id])
        return _generate(pkg, weekdays, at_time, start, th, limit, report, minutes)


def _generate(pkg, weekdays, at_time, start, th, limit, report, minutes):
    from . import scheduling as SC
    need = balance(pkg)["to_schedule"] if limit is None else limit
    d = max(start or pkg.start_date, pkg.start_date)
    # يوم فيه موعد من نفس الباقة أو نفس الخدمة يُتجاوز؛ أما خدمة أخرى في اليوم نفسه فمسموحة ما دام الوقت لا يتداخل
    same = Q(package=pkg) | Q(service_id=pkg.service_id) | Q(package__service_id=pkg.service_id) if pkg.service_id else Q(package=pkg)
    taken = set(Appointment.objects.filter(child=pkg.child, date__gte=d).filter(same).values_list("date", flat=True))
    dur = minutes or pkg.minutes
    out, guard = [], 0
    while len(out) < need and guard < 400:
        if d.weekday() in weekdays and d not in taken and (not pkg.expires_on or d <= pkg.expires_on):
            t = at_time.get(d.weekday()) if isinstance(at_time, dict) else at_time
            issues = [i for i in SC.check(pkg.child.center, th, pkg.child, d, t, dur, service=pkg.service) if i["hard"]]
            if issues:
                if report is not None:
                    report.setdefault("skipped", []).append((d, issues[0]["text"]))
            else:
                out.append(Appointment(package=pkg, child=pkg.child, therapist=th, date=d, service_id=pkg.service_id,
                                       time=t, original_date=d, minutes=minutes))
        d += timedelta(days=1)
        guard += 1
    Appointment.objects.bulk_create(out)
    return out


def suggest_counts(reason, terms):
    """الاقتراح الافتراضي لقرار الاحتساب: يُحسب فقط إذا كان غياب الأسرة غير متوافق مع الشروط."""
    return reason == "family" and terms == "breach"


def appt_dt(a):
    t = a.time or datetime.min.time().replace(hour=8)
    return timezone.make_aware(datetime.combine(a.date, t))


def parent_terms(a, now=None):
    """اعتذار الأسرة: متوافق إذا كان قبل الموعد بمهلة المركز أو أكثر."""
    now = now or timezone.now()
    return "ok" if appt_dt(a) - now >= timedelta(hours=a.child.center.notice_hours or 0) else "breach"


def editable_late(a):
    return a.status != "scheduled" and a.date < timezone.localdate() - timedelta(days=EDIT_DAYS)


def auto_attend(session):
    """عند حفظ جلسة حية: يُعلَّم موعد الطفل في نفس اليوم «حضر» ويُربط بالجلسة."""
    day = timezone.localtime(session.started_at).date()
    cands = list(Appointment.objects.filter(child=session.child, date=day, status="scheduled").order_by("time", "id"))
    cands.sort(key=lambda a: a.therapist_id != session.therapist_id)
    a = cands[0] if cands else None
    if a:
        a.status, a.session, a.counts = "attended", session, True
        a.reason, a.terms = "", ""
        a.recorded_by, a.recorded_at = session.therapist, timezone.now()
        a.save()
        from . import notify as N
        N.later(N.status_changed, a)
    return a


def child_summary(child):
    pkgs = list(child.packages.select_related("service", "therapist").prefetch_related("appointments__therapist", "appointments__recorded_by"))
    out = []
    for p in pkgs:
        appts = list(p.appointments.all())
        out.append({"p": p, "b": balance(p, appts), "appts": appts})
    loose = list(child.appointments.filter(package__isnull=True).select_related("therapist"))
    return {"packages": out, "loose": loose}


def attendance_rate(child, since=None):
    qs = child.appointments.exclude(status="scheduled")
    if since:
        qs = qs.filter(date__gte=since)
    n = qs.count()
    return round(qs.filter(status="attended").count() * 100 / n) if n else None
