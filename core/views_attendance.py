"""الباقات والمواعيد وسجل الحضور."""
from datetime import datetime, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import attendance as A
from . import notify as N
from . import scheduling as SC
from . import permissions as P
from . import services as S
from .access import audit, get_child, require_perm, staff_required, upgrade_page, visible_children
from .models import Appointment, Service, SessionPackage, User


def _date(v):
    try:
        return datetime.strptime(v or "", "%Y-%m-%d").date()
    except ValueError:
        return None


def _time(v):
    try:
        return datetime.strptime(v or "", "%H:%M").time()
    except ValueError:
        return None


def _times(request):
    """وقت لكل يوم من time_<اليوم>، وإلا الوقت الافتراضي."""
    t = _time(request.POST.get("time"))
    days = [int(x) for x in request.POST.getlist("days") if str(x).isdigit()]
    out = {d: _time(request.POST.get(f"time_{d}")) or t for d in days}
    return out if len(set(out.values())) > 1 else t


def _service(request, pk):
    return Service.objects.filter(center=request.center, pk=pk, is_active=True).first() if str(pk or "").isdigit() else None


def _staff(request, pk):
    u = User.objects.filter(pk=pk or 0, center=request.center, is_active=True,
                            role__in=["therapist", "supervisor", "center_admin"]).first()
    return u


def tab_ctx(request, child):
    ctx = A.child_summary(child)
    ctx.update({"weekdays": A.WEEKDAYS, "sizes": SessionPackage.SIZES, "reasons": Appointment.REASONS,
                "terms_opts": Appointment.TERMS, "today": timezone.localdate(),
                "staff": User.objects.filter(center=request.center, is_active=True,
                                             role__in=["therapist", "supervisor", "center_admin"]),
                "services": Service.objects.filter(center=request.center, is_active=True).prefetch_related("providers"),
                "can_manage": P.can(request, "attendance_manage"), "rate": A.attendance_rate(child),
                "edit_days": A.EDIT_DAYS})
    from . import regularity as R
    reg = R.build(child)
    ctx.update(reg=reg, reg_text=R.sentence(reg, child.name.split()[0] if child.name else "الطفل"),
               reg_chart=P.has_feature(request.center, "charts"))
    return ctx


def _blocked(request, issues):
    """يعرض سبب منع الحجز. يرجع True إن وُجد مانع (التنبيه يمر بتأكيد force من مدير الحضور)."""
    force = request.POST.get("force") == "1" and P.can(request, "attendance_manage")
    bl = SC.blocking(issues, force)
    if bl:
        messages.error(request, "تعذّر الحجز: " + "، ".join(i["text"] for i in bl) +
                       ("" if any(i["hard"] for i in bl) else ". للحجز رغم ذلك استخدم الجدول وأكّد الحجز خارج ساعات العمل."))
    return bool(bl)


def _skipped_msg(request, report):
    sk = report.get("skipped") or []
    if sk:
        messages.warning(request, f"تُجووز {len(sk)} يوماً لتعارضها: " + "، ".join(f"{d:%m-%d} ({t})" for d, t in sk[:5])
                         + ("…" if len(sk) > 5 else ""))


def _back(child, anchor=""):
    return redirect(f"/children/{child.pk}/?tab=attendance{anchor}")


@require_POST
@staff_required
def package_create(request, pk):
    if not P.has_feature(request.center, "attendance"):
        return upgrade_page(request, "attendance")
    require_perm(request, "attendance_manage")
    child = get_child(request, pk)
    try:
        size = max(1, min(200, int(request.POST.get("size") or 12)))
    except ValueError:
        size = 12
    try:
        minutes = max(10, min(240, int(request.POST.get("minutes") or 60)))
    except ValueError:
        minutes = 60
    p = SessionPackage.objects.create(child=child, size=size, service=_service(request, request.POST.get("service")), start_date=_date(request.POST.get("start")) or timezone.localdate(),
                                      expires_on=_date(request.POST.get("expires")), minutes=minutes,
                                      therapist=_staff(request, request.POST.get("therapist")),
                                      note=(request.POST.get("note") or "")[:300], created_by=request.user)
    rep = {}
    made = A.generate(p, request.POST.getlist("days"), _times(request), report=rep)
    n = len(made)
    N.later(N.booked, made, request.user)
    _skipped_msg(request, rep)
    audit(request, "package_create", child, f"{size} جلسة")
    messages.success(request, f"أُضيفت باقة {size} جلسة" + (f" وجُدول {n} موعداً." if n else ". أضف المواعيد بالتنسيق مع الأسرة."))
    return _back(child, f"#pkg{p.pk}")


@require_POST
@staff_required
def package_action(request, pid):
    if not P.has_feature(request.center, "attendance"):
        return upgrade_page(request, "attendance")
    require_perm(request, "attendance_manage")
    p = get_object_or_404(SessionPackage, pk=pid)
    child = get_child(request, p.child_id)
    act = request.POST.get("action")
    if act == "generate":
        rep = {}
        made = A.generate(p, request.POST.getlist("days"), _times(request),
                          _date(request.POST.get("start")) or timezone.localdate(), _staff(request, request.POST.get("therapist")),
                          report=rep)
        n = len(made)
        N.later(N.booked, made, request.user)
        _skipped_msg(request, rep)
        messages.success(request, f"جُدول {n} موعداً." if n else "لا يوجد رصيد للجدولة، أو لم تُحدَّد الأيام.")
    elif act == "add":
        d = _date(request.POST.get("date"))
        if not d:
            messages.error(request, "حدد تاريخ الموعد.")
        elif A.balance(p)["to_schedule"] < 1:
            messages.error(request, "لا يوجد رصيد في الباقة لموعد جديد.")
        else:
            th = _staff(request, request.POST.get("therapist")) or p.therapist
            t = _time(request.POST.get("time"))
            with transaction.atomic():
                SC.lock([th], [child])
                ok = not _blocked(request, SC.check(request.center, th, child, d, t, p.minutes, service=p.service))
                if ok:
                    new = Appointment.objects.create(package=p, child=child, date=d, original_date=d, time=t, therapist=th,
                                                     service_id=p.service_id)
                    N.later(N.booked, [new], request.user)
            if ok:
                messages.success(request, "أُضيف الموعد.")
    elif act == "close":
        p.is_active = False
        p.save()
        p.appointments.filter(status="scheduled").delete()
        messages.success(request, "أُغلقت الباقة وأُلغيت مواعيدها القادمة.")
    elif act == "reopen":
        p.is_active = True
        p.save()
    elif act == "edit":
        p.expires_on = _date(request.POST.get("expires"))
        p.therapist = _staff(request, request.POST.get("therapist")) or p.therapist
        p.note = (request.POST.get("note") or "")[:300]
        p.save()
    audit(request, "package_" + (act or ""), child, str(p.pk))
    return _back(child, f"#pkg{p.pk}")


def _assigned(request, child):
    return P.can(request, "children_view_all") or child.therapists.filter(pk=request.user.pk).exists()


@require_POST
@staff_required
def appt_action(request, aid):
    if not P.has_feature(request.center, "attendance"):
        return upgrade_page(request, "attendance")
    a = get_object_or_404(Appointment.objects.select_related("child__center", "package"), pk=aid)
    child = get_child(request, a.child_id)
    act = request.POST.get("action")
    manage = P.can(request, "attendance_manage")
    if act in ("move", "delete") and not manage:
        raise PermissionDenied("تعديل المواعيد لمن يملك صلاحية إدارة الحضور.")
    if act in ("attend", "absent", "reset"):
        if not (manage or (P.can(request, "sessions_record") and _assigned(request, child))):
            raise PermissionDenied("لا تملك صلاحية تسجيل الحضور لهذا الطفل.")
        if not manage and (A.editable_late(a) or a.date > timezone.localdate()):
            messages.error(request, "التسجيل لموعد قادم أو تعديل موعد مضى عليه أكثر من يومين يحتاج المشرف أو مدير المركز.")
            return _back(child, f"#a{a.pk}")
    if act == "attend":
        a.status, a.reason, a.terms, a.counts = "attended", "", "", True
    elif act == "absent":
        reason = request.POST.get("reason")
        if reason not in dict(Appointment.REASONS):
            messages.error(request, "اختر سبب الغياب.")
            return _back(child, f"#a{a.pk}")
        terms = request.POST.get("terms") if reason == "family" and request.POST.get("terms") in dict(Appointment.TERMS) else ""
        if reason == "family" and not terms:
            messages.error(request, "حدد هل الغياب متوافق مع شروط وأحكام الخدمة أم لا.")
            return _back(child, f"#a{a.pk}")
        suggested = A.suggest_counts(reason, terms)
        counts = suggested
        if reason == "family" and request.POST.get("counts") in ("1", "0"):
            counts = request.POST.get("counts") == "1"
            if counts != suggested and not manage:
                messages.error(request, "تغيير قرار الاحتساب عن المقترح يحتاج المشرف أو مدير المركز.")
                return _back(child, f"#a{a.pk}")
        a.status, a.reason, a.terms, a.counts = "absent", reason, terms, counts
    elif act == "reset":
        a.status, a.reason, a.terms, a.counts, a.session = "scheduled", "", "", False, None
    elif act == "move":
        d = _date(request.POST.get("date"))
        if not d or a.status != "scheduled":
            messages.error(request, "يمكن تغيير موعد مقرر فقط، بتاريخ صحيح.")
            return _back(child, f"#a{a.pk}")
        t = _staff(request, request.POST.get("therapist")) or a.therapist
        nt = _time(request.POST.get("time")) or a.time
        with transaction.atomic():
            SC.lock([t, a.therapist_id], [child])
            if _blocked(request, SC.check(request.center, t, child, d, nt, SC.duration(a), exclude=a, service=SC.service_of(a))):
                return _back(child, f"#a{a.pk}")
            old = (a.date, a.time, a.therapist_id)
            a.original_date = a.original_date or a.date
            a.date, a.time, a.therapist = d, nt, t
            a.save()
            N.later(N.moved, a, *old, request.user)
    elif act == "delete":
        if a.status != "scheduled":
            messages.error(request, "لا يُحذف موعد مسجَّل حضوره. أعده لـ«مقرر» أولاً.")
            return _back(child, f"#a{a.pk}")
        info = N.cancelled_ctx(a)
        slot = N.slot_info(a)
        a.delete()
        N.later(N.cancelled, info, request.user)
        N.later(N.slot_freed, slot)
        audit(request, "appt_delete", child, str(aid))
        if request.POST.get("next") == "schedule":
            messages.success(request, "حُذف الموعد.")
            return redirect(request.POST.get("back") if (request.POST.get("back") or "").startswith("/schedule/") else "/schedule/")
        return _back(child)
    else:
        return _back(child)
    if act in ("attend", "absent", "reset"):
        a.recorded_by, a.recorded_at = request.user, timezone.now()
    a.note = (request.POST.get("note") or a.note)[:300]
    a.save()
    if act in ("attend", "absent"):
        N.later(N.status_changed, a)
    audit(request, "appt_" + act, child, f"{a.date} {a.get_status_display()} {a.get_reason_display()}")
    if act == "absent" and a.reason == "therapist" and a.package:
        messages.info(request, "سُجّل تعذّر الأخصائي ولم يُحسب من الباقة. جدول موعداً تعويضياً من رصيد الباقة.")
    nxt = request.POST.get("next")
    if nxt == "schedule":
        return redirect(request.POST.get("back") if (request.POST.get("back") or "").startswith("/schedule/") else "/schedule/")
    if nxt == "today":
        return redirect(f"/attendance/?d={a.date:%Y-%m-%d}")
    return _back(child, f"#a{a.pk}")


@staff_required
def today(request):
    if not P.has_feature(request.center, "attendance"):
        return upgrade_page(request, "attendance")
    d = _date(request.GET.get("d")) or timezone.localdate()
    kids = visible_children(request).filter(is_active=True)
    appts = (Appointment.objects.filter(child__in=kids, date=d).select_related("child", "therapist", "package")
             .order_by("time", "child__name"))
    mine = request.GET.get("mine") == "1"
    if mine:
        appts = appts.filter(therapist=request.user)
    rows = list(appts)
    stats = {"total": len(rows), "attended": sum(1 for a in rows if a.status == "attended"),
             "absent": sum(1 for a in rows if a.status == "absent"), "pending": sum(1 for a in rows if a.status == "scheduled")}
    alerts = []
    if P.can(request, "attendance_manage"):
        from . import continuity as C
        alerts = C.center_alerts(request.center, visible=visible_children(request))
    return render(request, "core/attendance_today.html", {"alerts": alerts,
        "rows": rows, "d": d, "prev": d - timedelta(days=1), "next": d + timedelta(days=1), "stats": stats, "mine": mine,
        "reasons": Appointment.REASONS, "terms_opts": Appointment.TERMS, "nav": "attendance",
        "is_today": d == timezone.localdate(), "today": timezone.localdate(), "can_manage": P.can(request, "attendance_manage")})


@require_POST
def parent_apologize(request, aid):
    if not request.user.is_authenticated or not request.user.is_parent:
        raise PermissionDenied
    a = get_object_or_404(Appointment.objects.select_related("child__center"), pk=aid,
                          child__in=request.user.parent_children.all(), status="scheduled")
    if not P.has_feature(a.child.center, "attendance"):
        raise PermissionDenied
    if A.appt_dt(a) < timezone.now():
        messages.error(request, "لا يمكن الاعتذار عن موعد مضى.")
        return redirect("parent_child", pk=a.child_id)
    terms = A.parent_terms(a)
    a.status, a.reason, a.terms, a.counts, a.by_parent = "absent", "family", terms, A.suggest_counts("family", terms), True
    a.note = (request.POST.get("note") or "")[:300]
    a.recorded_by, a.recorded_at = request.user, timezone.now()
    a.save()
    N.later(N.status_changed, a)
    N.later(N.slot_freed, N.slot_info(a))
    first = a.child.name.split()[0] if a.child.name else ""
    txt = (f"اعتذرت أسرة {first} عن موعد {a.date:%Y-%m-%d}"
           + (" (متوافق مع الشروط — لا يُحسب)" if terms == "ok" else " (غير متوافق مع الشروط — يُحسب من الباقة)"))
    users = set(u for u in a.child.therapists.all() if u.is_active)
    if a.therapist and a.therapist.is_active:
        users.add(a.therapist)
    for u in users:
        S.notify(u, txt, f"/children/{a.child_id}/?tab=attendance#a{a.pk}")
    messages.success(request, "وصل اعتذارك للمركز." + ("" if terms == "ok" else
                     f" الاعتذار جاء بعد مهلة {a.child.center.notice_hours} ساعة المحددة في شروط الخدمة، لذا تُحسب الجلسة من الباقة ما لم يقرر المركز غير ذلك."))
    return redirect("parent_child", pk=a.child_id)


def _week_label(d, today):
    ws = lambda x: x - timedelta(days=(x.weekday() + 1) % 7)
    diff = (ws(d) - ws(today)).days // 7
    return "هذا الأسبوع" if diff == 0 else "الأسبوع القادم" if diff == 1 else f"أسبوع {ws(d):%d/%m}"


def parent_ctx(child, user=None, host=None):
    if not P.has_feature(child.center, "attendance"):
        return {}
    today = timezone.localdate()
    pkgs = list(child.packages.filter(is_active=True).select_related("service").prefetch_related("appointments"))
    upcoming = list(child.appointments.filter(status="scheduled", date__gte=today, date__lte=today + timedelta(days=56))
                    .select_related("therapist", "service", "package__service").order_by("date", "time")[:40])
    weeks = []
    for a in upcoming:
        sv = SC.service_of(a)
        a.sv = sv
        a.end = SC.to_time(SC.mins(a.time) + SC.duration(a)) if a.time else None
        lbl = _week_label(a.date, today)
        if not weeks or weeks[-1]["label"] != lbl:
            weeks.append({"label": lbl, "items": []})
        weeks[-1]["items"].append(a)
    history = list(child.appointments.exclude(status="scheduled").select_related("service", "package__service")
                   .order_by("-date", "-time")[:12])
    for a in history:
        a.sv = SC.service_of(a)
    from . import regularity as R
    reg = R.build(child)
    ctx = {"reg": reg, "reg_text": R.sentence(reg, child.name.split()[0] if child.name else "طفلكم"),
           "att_pkgs": [{"p": p, "b": A.balance(p)} for p in pkgs], "att_upcoming": upcoming, "att_weeks": weeks,
           "att_history": history, "att_terms_url": child.center.terms_url, "att_notice": child.center.notice_hours}
    if user is not None and getattr(user, "is_parent", False) and host:
        from urllib.parse import quote
        path = f"/cal/{calendar_key(user)}/{child.pk}.ics"
        ctx.update(att_cal_https=f"https://{host}{path}", att_cal_webcal=f"webcal://{host}{path}",
                   att_cal_google="https://calendar.google.com/calendar/r?cid=" + quote(f"webcal://{host}{path}", safe=""))
    return ctx


def calendar_key(user):
    if not user.calendar_key:
        import secrets
        user.calendar_key = secrets.token_urlsafe(24)
        user.save(update_fields=["calendar_key"])
    return user.calendar_key


def _parent_child_ok(user, child_pk):
    from .models import Child
    child = Child.objects.filter(pk=child_pk, parents=user).select_related("center").first()
    if not child or not P.has_feature(child.center, "attendance"):
        return None
    return child


def calendar_feed(request, key, pk):
    """رابط الاشتراك (بدون دخول): المفتاح السري لولي الأمر + رقم الطفل. يتحدث تلقائياً في تقويم الجوال."""
    from django.http import Http404, HttpResponse
    from . import ics
    if len(key or "") < 20:
        raise Http404
    user = User.objects.filter(calendar_key=key, is_active=True, role="parent").first()
    child = _parent_child_ok(user, pk) if user else None
    if not child:
        raise Http404
    r = HttpResponse(ics.build(child, ics.feed_appts(child), request.get_host()), content_type="text/calendar; charset=utf-8")
    r["Cache-Control"] = "private, max-age=900"
    return r


def parent_calendar_download(request, pk):
    from django.http import Http404, HttpResponse
    from . import ics
    if not request.user.is_authenticated or not request.user.is_parent:
        raise PermissionDenied
    child = _parent_child_ok(request.user, pk)
    if not child:
        raise Http404
    r = HttpResponse(ics.build(child, ics.feed_appts(child), request.get_host()), content_type="text/calendar; charset=utf-8")
    r["Content-Disposition"] = 'attachment; filename="abaad-appointments.ics"'
    return r


@require_POST
def parent_calendar_reset(request, pk):
    """إيقاف رابط الاشتراك القديم وإنشاء رابط جديد (عند مشاركته بالخطأ مثلاً)."""
    import secrets
    if not request.user.is_authenticated or not request.user.is_parent:
        raise PermissionDenied
    request.user.calendar_key = secrets.token_urlsafe(24)
    request.user.save(update_fields=["calendar_key"])
    messages.success(request, "أُوقف رابط التقويم القديم. اشتركوا من جديد بالرابط الجديد.")
    return redirect(f"/parent/child/{pk}/#att")
