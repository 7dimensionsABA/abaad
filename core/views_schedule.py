"""الجدول: تقويم أسبوعي ويومي للمواعيد، الحجز والتكرار، النقل بالسحب، وساعات العمل والإجازات."""
import json
import re
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import attendance as A
from . import notify as N
from . import permissions as P
from . import scheduling as SC
from .access import audit, get_child, require_perm, staff_required, upgrade_page, visible_children
from .models import Appointment, Child, Service, SessionPackage, TimeOff, User, WorkHours

PX = 1.2  # بكسل لكل دقيقة (72 بكسل للساعة)
COLORS = ["#1f7a6d", "#3b5bdb", "#c2410c", "#7c3aed", "#0e7490", "#b91c1c", "#4d7c0f", "#a16207"]
DAYNAMES = dict(A.WEEKDAYS)
STAFF_ROLES = ["therapist", "supervisor", "center_admin"]


def _staff_qs(request):
    return User.objects.filter(center=request.center, is_active=True, role__in=STAFF_ROLES).order_by("first_name", "username")


def _feature(request):
    return P.has_feature(request.center, "attendance")


def week_start(d):
    return d - timedelta(days=(d.weekday() + 1) % 7)  # الأسبوع يبدأ الأحد


def _child_info(request):
    """بيانات الأطفال لنافذة الحجز: الأخصائي الافتراضي ومدة الجلسة ورصيد الباقة."""
    kids = list(visible_children(request).filter(is_active=True).prefetch_related("therapists").order_by("name"))
    pkgs = {}
    for p in (SessionPackage.objects.filter(child__in=kids, is_active=True).select_related("service")
              .prefetch_related("appointments").order_by("start_date")):
        pkgs.setdefault(p.child_id, []).append(p)
    out = []
    for k in kids:
        plist = []
        for p in pkgs.get(k.pk, []):
            b = A.balance(p)
            plist.append({"service": p.service_id or "", "minutes": p.minutes, "therapist": p.therapist_id or "",
                          "to_schedule": b["to_schedule"],
                          "label": f"باقة {p.size}" + (f" ({p.service})" if p.service_id else "") + f": متبقٍ للجدولة {b['to_schedule']}"})
        th = next((x["therapist"] for x in plist if x["therapist"]), None) or next((t.pk for t in k.therapists.all()), None)
        out.append({"id": k.pk, "name": k.name, "code": k.ref or k.code or "", "therapist": th, "pkgs": plist})
    return out


def _services(request):
    return list(Service.objects.filter(center=request.center, is_active=True).prefetch_related("providers"))


def _service_get(request, pk):
    return Service.objects.filter(center=request.center, pk=pk).first() if str(pk or "").isdigit() else None


def _pick_package(child, service):
    """الباقة التي يُخصم منها الموعد: أقدم باقة نشطة لها رصيد، من نفس الخدمة أو باقة عامة بلا خدمة."""
    for p in child.packages.filter(is_active=True).select_related("service").order_by("start_date"):
        if service and p.service_id not in (service.pk, None):
            continue
        if A.balance(p)["to_schedule"] > 0:
            return p
    return None


@staff_required
def calendar(request):
    if not _feature(request):
        return upgrade_page(request, "attendance")
    today = timezone.localdate()
    d = SC.parse_date(request.GET.get("d")) or today
    view = "day" if request.GET.get("view") == "day" else "week"
    manage = P.can(request, "attendance_manage")
    staff = list(_staff_qs(request))
    color = {u.pk: COLORS[i % len(COLORS)] for i, u in enumerate(staff)}
    tparam = request.GET.get("t")
    if tparam is None and not manage and request.user.role == "therapist":
        tparam = str(request.user.pk)
    sel = next((u for u in staff if str(u.pk) == (tparam or "")), None)

    if view == "week":
        start = week_start(d)
        days = [start + timedelta(days=i) for i in range(7)]
    else:
        days = [d]
    kids = visible_children(request)
    appts = list(Appointment.objects.filter(child__in=kids, date__gte=days[0], date__lte=days[-1])
                 .select_related("child", "therapist", "package__service", "service").order_by("time"))
    if sel:
        appts = [a for a in appts if a.therapist_id == sel.pk]
    services = _services(request)
    ssel = next((x for x in services if str(x.pk) == (request.GET.get("s") or "")), None)
    if ssel:
        appts = [a for a in appts if (SC.service_of(a) or None) and SC.service_of(a).pk == ssel.pk]
    hmap = SC.hours_map(request.center)

    # الأعمدة: أيام الأسبوع، أو الأخصائيون في عرض اليوم
    cols = []
    if view == "week":
        for day in days:
            uid = sel.pk if sel else None
            hrs = SC.hours_for(request.center, uid, day.weekday(), hmap)
            has = any(a.date == day for a in appts)
            if not has and (hrs == [] or (hrs is None and day.weekday() in (4, 5))):
                continue  # يوم إجازة أسبوعية بلا مواعيد
            cols.append({"key": f"{day:%Y-%m-%d}", "date": day, "therapist": sel.pk if sel else "",
                         "label": DAYNAMES[day.weekday()], "sub": f"{day:%m-%d}", "today": day == today, "hrs": hrs,
                         "events": [a for a in appts if a.date == day],
                         "offs": SC.offs_on(request.center, day, [sel.pk] if sel else [])})
    else:
        busy_ids = {a.therapist_id for a in appts}
        people = [sel] if sel else [u for u in staff if u.role in ("therapist", "supervisor") or u.pk in busy_ids]
        for u in people:
            cols.append({"key": f"{d:%Y-%m-%d}-{u.pk}", "date": d, "therapist": u.pk, "label": u.name,
                         "sub": "", "today": False, "hrs": SC.hours_for(request.center, u.pk, d.weekday(), hmap),
                         "events": [a for a in appts if a.therapist_id == u.pk],
                         "offs": SC.offs_on(request.center, d, [u.pk])})
        free = [a for a in appts if not a.therapist_id]
        if free:
            cols.append({"key": f"{d:%Y-%m-%d}-0", "date": d, "therapist": "", "label": "بدون أخصائي", "sub": "",
                         "today": False, "hrs": None, "events": free, "offs": []})

    # نطاق الساعات المعروض
    lo, hi = 8 * 60, 18 * 60
    for c in cols:
        for s, e in (c["hrs"] or []):
            lo, hi = min(lo, s), max(hi, e)
        for a in c["events"]:
            if a.time:
                lo, hi = min(lo, SC.mins(a.time)), max(hi, SC.mins(a.time) + SC.duration(a))
    lo, hi = (lo // 60) * 60, -(-hi // 60) * 60
    height = round((hi - lo) * PX)

    def y(m):
        return round((m - lo) * PX)

    for c in cols:
        shades = []
        if c["hrs"] is not None:
            edges = [lo] + [v for s, e in sorted(c["hrs"]) for v in (s, e)] + [hi]
            for i in range(0, len(edges), 2):
                if edges[i + 1] > edges[i]:
                    shades.append({"top": y(edges[i]), "h": y(edges[i + 1]) - y(edges[i]), "kind": "closed", "label": ""})
        for uid, s, e, reason in c["offs"]:
            s, e = max(s, lo), min(e, hi)
            if e > s:
                shades.append({"top": y(s), "h": y(e) - y(s), "kind": "off", "label": reason})
        c["shades"] = shades
        evs, untimed = [], []
        for a in c["events"]:
            dur = SC.duration(a)
            sv = SC.service_of(a)
            item = {"service": sv.name if sv else "", "scolor": sv.color if sv else "","id": a.pk, "child": a.child.name, "child_id": a.child_id, "status": a.status,
                    "status_label": a.get_status_display(), "therapist": str(a.therapist or "بدون أخصائي"),
                    "therapist_id": a.therapist_id or "", "minutes": dur, "date": f"{a.date:%Y-%m-%d}",
                    "time": SC.fmt(SC.mins(a.time)) if a.time else "", "color": color.get(a.therapist_id, "#64748b"),
                    "drag": manage and a.status == "scheduled", "pkg": f"باقة {a.package.size}" if a.package_id else "",
                    "reason": a.get_reason_display() if a.status == "absent" else ""}
            if a.time:
                item["end"] = SC.fmt(SC.mins(a.time) + dur)
                item["top"], item["h"] = y(SC.mins(a.time)), max(22, round(dur * PX) - 2)
                evs.append(item)
            else:
                untimed.append(item)
        # تداخل بصري (مثلاً جلسات مختلف الأخصائيين في عرض الأسبوع للجميع): أعمدة فرعية
        evs.sort(key=lambda e: (e["top"], -e["h"]))
        lanes = []
        for e in evs:
            for i, end in enumerate(lanes):
                if end <= e["top"]:
                    lanes[i] = e["top"] + e["h"]
                    e["lane"] = i
                    break
            else:
                e["lane"] = len(lanes)
                lanes.append(e["top"] + e["h"])
        n = max(1, len(lanes))
        for e in evs:
            e["w"] = round(100 / n, 3)
            e["x"] = round(e["lane"] * 100 / n, 3)
        c["evs"], c["untimed"] = evs, untimed

    hours = [{"label": f"{m // 60:02d}:00", "top": y(m)} for m in range(lo, hi, 60)]
    step = timedelta(days=7 if view == "week" else 1)
    qs = lambda **kw: "?" + "&".join(f"{k}={v}" for k, v in {"view": view, "t": sel.pk if sel else "", "s": ssel.pk if ssel else "", **kw}.items() if v != "")
    stats = {"total": len(appts), "scheduled": sum(1 for a in appts if a.status == "scheduled"),
             "attended": sum(1 for a in appts if a.status == "attended"), "absent": sum(1 for a in appts if a.status == "absent")}
    return render(request, "core/schedule.html", {
        "nav": "schedule", "cols": cols, "hours": hours, "height": height, "lo": lo, "px": PX, "view": view, "d": d,
        "days": days, "sel": sel, "staff": staff, "colors": [(u, color[u.pk]) for u in staff], "manage": manage,
        "prev": qs(d=f"{d - step:%Y-%m-%d}"), "next": qs(d=f"{d + step:%Y-%m-%d}"), "today_q": qs(),
        "week_q": "?" + "&".join(x for x in [f"d={d:%Y-%m-%d}", f"t={sel.pk}" if sel else "", f"s={ssel.pk}" if ssel else ""] if x),
        "day_q": "?" + "&".join(x for x in ["view=day", f"d={d:%Y-%m-%d}", f"t={sel.pk}" if sel else "", f"s={ssel.pk}" if ssel else ""] if x),
        "services": services, "ssel": ssel,
        "services_data": [{"id": x.pk, "name": x.name, "minutes": x.minutes, "color": x.color,
                           "providers": [u.pk for u in x.providers.all()]} for x in services] if manage else [],
        "stats": stats, "kids": _child_info(request) if manage else [], "weekdays": A.WEEKDAYS,
        "back": request.get_full_path(), "today": today, "reasons": Appointment.REASONS, "terms_opts": Appointment.TERMS,
        "can_manage": manage, "has_hours": bool(hmap),
    })


def _json(request):
    try:
        return json.loads(request.body or "{}")
    except ValueError:
        return {}


def _staff_get(request, pk):
    return _staff_qs(request).filter(pk=pk or 0).first() if str(pk or "").isdigit() else None


def _kid(request, pk):
    if not str(pk or "").isdigit():
        return None
    return visible_children(request).filter(pk=pk).first()


@require_POST
@staff_required
def check_api(request):
    if not _feature(request) or not P.can(request, "attendance_manage"):
        raise PermissionDenied
    j = _json(request)
    child = _kid(request, j.get("child"))
    d, t = SC.parse_date(j.get("date")), SC.parse_time(j.get("time"))
    if not child or not d:
        return JsonResponse({"issues": [], "suggestions": []})
    th = _staff_get(request, j.get("therapist"))
    try:
        minutes = max(10, min(240, int(j.get("minutes") or SC.DEFAULT_MINUTES)))
    except ValueError:
        minutes = SC.DEFAULT_MINUTES
    ex = j.get("exclude") if str(j.get("exclude") or "").isdigit() else None
    sv = _service_get(request, j.get("service"))
    issues = SC.check(request.center, th, child, d, t, minutes, exclude=ex, service=sv)
    sug = SC.suggest(request.center, th, child, d, t, minutes, exclude=ex, service=sv) if issues else []
    return JsonResponse({"issues": issues, "suggestions": sug})


@require_POST
@staff_required
def book(request):
    if not _feature(request):
        return upgrade_page(request, "attendance")
    require_perm(request, "attendance_manage")
    back = request.POST.get("back") if (request.POST.get("back") or "").startswith("/schedule/") else "/schedule/"
    child = get_child(request, request.POST.get("child") or 0)
    th = _staff_get(request, request.POST.get("therapist"))
    d, t = SC.parse_date(request.POST.get("date")), SC.parse_time(request.POST.get("time"))
    if not d or not t:
        messages.error(request, "حدد التاريخ والوقت.")
        return redirect(back)
    try:
        minutes = max(10, min(240, int(request.POST.get("minutes") or SC.DEFAULT_MINUTES)))
    except ValueError:
        minutes = SC.DEFAULT_MINUTES
    force = request.POST.get("force") == "1"
    sv = _service_get(request, request.POST.get("service"))
    pkg = _pick_package(child, sv)
    sv = sv or (pkg.service if pkg else None)
    if request.POST.get("repeat") == "1":
        days = request.POST.getlist("days") or [str(d.weekday())]
        # وقت مستقل لكل يوم (time_<اليوم>)، وإلا وقت الحجز
        times = {int(x): SC.parse_time(request.POST.get(f"time_{x}")) or t for x in days if str(x).isdigit()}
        try:
            count = max(1, min(60, int(request.POST.get("count") or 0))) if request.POST.get("count") else None
        except ValueError:
            count = None
        rep = {}
        if pkg:
            made = A.generate(pkg, days, times, start=d, therapist=th, limit=min(count, A.balance(pkg)["to_schedule"]) if count else None,
                              report=rep, minutes=None if minutes == pkg.minutes else minutes)
        else:
            with transaction.atomic():
                SC.lock([th], [child])
                made, day, guard, need = [], d, 0, count or 4
                wd = {int(x) for x in days if str(x).isdigit()}
                while len(made) < need and guard < 200:
                    if day.weekday() in wd:
                        tt = times.get(day.weekday(), t)
                        iss = SC.blocking(SC.check(request.center, th, child, day, tt, minutes, service=sv), force)
                        if iss:
                            rep.setdefault("skipped", []).append((day, iss[0]["text"]))
                        else:
                            made.append(Appointment.objects.create(child=child, therapist=th, date=day, original_date=day,
                                                                   time=tt, minutes=minutes, service=sv))
                    day += timedelta(days=1)
                    guard += 1
        sk = rep.get("skipped") or []
        N.later(N.booked, made, request.user)
        if made:
            messages.success(request, f"جُدول {len(made)} موعداً لـ{child.name}" + (" من رصيد الباقة." if pkg else " (بدون باقة)."))
        else:
            messages.error(request, "لم يُجدول أي موعد." + ("" if pkg or count else ""))
        if sk:
            messages.warning(request, f"تُجووز {len(sk)} يوماً لتعارضها: " + "، ".join(f"{x:%m-%d} ({why})" for x, why in sk[:5]))
        audit(request, "schedule_book", child, f"{len(made)} موعد متكرر")
        return redirect(back)
    with transaction.atomic():
        SC.lock([th], [child])  # حجزان متزامنان لنفس الأخصائي/الطفل لا يمران معاً
        issues = SC.blocking(SC.check(request.center, th, child, d, t, minutes, service=sv), force)
        if not issues:
            a = Appointment.objects.create(package=pkg, child=child, therapist=th, date=d, original_date=d, time=t, service=sv,
                                           minutes=None if pkg and minutes == pkg.minutes else minutes)
            N.later(N.booked, [a], request.user)
            wl = request.POST.get("waitlist")
            if str(wl or "").isdigit():
                from .models import WaitlistEntry
                WaitlistEntry.objects.filter(center=request.center, pk=wl, child=child).update(status="booked")
    if issues:
        messages.error(request, "تعذّر الحجز: " + "، ".join(i["text"] for i in issues))
        return redirect(back)
    audit(request, "schedule_book", child, f"{d} {SC.fmt(SC.mins(t))}")
    messages.success(request, f"حُجز موعد {child.name} {d:%m-%d} {SC.fmt(SC.mins(t))}" +
                     ("" if pkg else ". الطفل بلا رصيد في باقة نشطة، فأُضيف الموعد خارج الباقات."))
    return redirect(back)


@require_POST
@staff_required
def move_api(request):
    if not _feature(request):
        raise PermissionDenied
    if not P.can(request, "attendance_manage"):
        return JsonResponse({"error": "نقل المواعيد لمن يملك صلاحية إدارة الحضور."}, status=403)
    j = _json(request)
    a = get_object_or_404(Appointment.objects.select_related("child", "package"), pk=j.get("id") or 0)
    child = get_child(request, a.child_id)
    if a.status != "scheduled":
        return JsonResponse({"error": "يُنقل الموعد المقرر فقط."}, status=400)
    d = SC.parse_date(j.get("date")) or a.date
    t = SC.parse_time(j.get("time")) or a.time
    th = _staff_get(request, j.get("therapist")) if j.get("therapist") not in (None, "") else a.therapist
    old = f"{a.date} {SC.fmt(SC.mins(a.time)) if a.time else ''}"
    with transaction.atomic():
        SC.lock([th, a.therapist_id], [child])
        a = Appointment.objects.select_for_update(of=("self",)).select_related("package__service", "service").get(pk=a.pk)
        if a.status != "scheduled":
            return JsonResponse({"error": "تغيّرت حالة الموعد. حدّث الصفحة."}, status=409)
        issues = SC.blocking(SC.check(request.center, th, child, d, t, SC.duration(a), exclude=a, service=SC.service_of(a)),
                             bool(j.get("force")))
        if not issues:
            prev = (a.date, a.time, a.therapist_id)
            a.original_date = a.original_date or a.date
            a.date, a.time, a.therapist = d, t, th
            a.save()
            N.later(N.moved, a, *prev, request.user)
    if issues:
        return JsonResponse({"issues": issues, "soft": not any(i["hard"] for i in issues),
                             "suggestions": SC.suggest(request.center, th, child, d, t, SC.duration(a), exclude=a,
                                                       service=SC.service_of(a))}, status=409)
    audit(request, "appt_move", child, f"{old} ← {d} {SC.fmt(SC.mins(t)) if t else ''}")
    return JsonResponse({"ok": True})


# ساعات العمل والإجازات --------------------------------------------------------

_RANGE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*[-–—]\s*(\d{1,2})(?::(\d{2}))?")


def parse_ranges(text):
    """«8-14، 16:30-20» ← [(480, 840), (990, 1200)]. يرجع None إن كان النص غير مفهوم."""
    text = (text or "").strip()
    if not text:
        return []
    out = []
    for part in re.split(r"[,،;]+", text):
        part = part.strip()
        if not part:
            continue
        m = _RANGE.fullmatch(part)
        if not m:
            return None
        s = int(m.group(1)) * 60 + int(m.group(2) or 0)
        e = int(m.group(3)) * 60 + int(m.group(4) or 0)
        if not (0 <= s < e <= 24 * 60):
            return None
        out.append((s, e))
    out.sort()
    if any(out[i][1] > out[i + 1][0] for i in range(len(out) - 1)):
        return None
    return out


def _short(m):
    return f"{m // 60}" if m % 60 == 0 else f"{m // 60}:{m % 60:02d}"


def ranges_text(rs):
    return "، ".join(f"{_short(s)}-{_short(e)}" for s, e in rs)


@staff_required
def hours(request):
    if not _feature(request):
        return upgrade_page(request, "attendance")
    require_perm(request, "attendance_manage")
    staff = list(_staff_qs(request))
    if request.method == "POST":
        act = request.POST.get("action")
        if act == "hours":
            bad = []
            rows = []
            for key, user in [("c", None)] + [(str(u.pk), u) for u in staff]:
                if user is not None and request.POST.get(f"own_{key}") != "1":
                    continue
                for wd, name in A.WEEKDAYS:
                    rs = parse_ranges(request.POST.get(f"h_{key}_{wd}"))
                    if rs is None:
                        bad.append(f"{name} ({user or 'المركز'})")
                        continue
                    rows += [WorkHours(center=request.center, user=user, weekday=wd, start=SC.to_time(s),
                                       end=SC.to_time(e) if e < 24 * 60 else SC.to_time(24 * 60 - 1)) for s, e in rs]
            if bad:
                messages.error(request, "صيغة غير مفهومة في: " + "، ".join(bad[:6]) + ". اكتب الفترات مثل 8-14 أو 8:30-12، 16-20.")
            else:
                WorkHours.objects.filter(center=request.center).delete()
                WorkHours.objects.bulk_create(rows)
                audit(request, "work_hours", "", f"{len(rows)} فترة")
                messages.success(request, "حُفظت ساعات العمل.")
        elif act == "off":
            s, e = SC.parse_date(request.POST.get("start")), SC.parse_date(request.POST.get("end"))
            uid = request.POST.get("user")
            user = _staff_get(request, uid) if uid else None
            if not s or (uid and not user):
                messages.error(request, "حدد تاريخ البداية والموظف.")
            else:
                e = max(e or s, s)
                o = TimeOff.objects.create(center=request.center, user=user, start_date=s, end_date=e,
                                           start_time=SC.parse_time(request.POST.get("from")),
                                           end_time=SC.parse_time(request.POST.get("to")),
                                           reason=(request.POST.get("reason") or "")[:200], created_by=request.user)
                hit = Appointment.objects.filter(child__center=request.center, status="scheduled", date__gte=s, date__lte=e)
                if user:
                    hit = hit.filter(therapist=user)
                n = hit.count()
                audit(request, "time_off", "", f"{user or 'المركز'} {s}–{e}")
                messages.success(request, "أُضيفت الإجازة." + (f" تنبيه: يوجد {n} موعداً مقرراً في هذه الفترة، راجعها في الجدول." if n else ""))
        elif act == "off_delete":
            TimeOff.objects.filter(center=request.center, pk=request.POST.get("id") or 0).delete()
            messages.success(request, "حُذفت الإجازة.")
        return redirect("schedule_hours")
    hm = SC.hours_map(request.center)
    def row(key, user):
        own = user is None or user.pk in hm
        src = hm.get(None if user is None else user.pk, {})
        return {"key": key, "user": user, "own": own,
                "days": [(wd, name, ranges_text(sorted(src.get(wd, []))) if own else "") for wd, name in A.WEEKDAYS]}
    offs = TimeOff.objects.filter(center=request.center, end_date__gte=timezone.localdate() - timedelta(days=30)).select_related("user")
    return render(request, "core/schedule_hours.html", {
        "nav": "schedule", "center_row": row("c", None), "rows": [row(str(u.pk), u) for u in staff], "offs": offs,
        "staff": staff, "today": timezone.localdate(), "has_center": None in hm})


# الخدمات ---------------------------------------------------------------------

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


@staff_required
def services(request):
    if not _feature(request):
        return upgrade_page(request, "attendance")
    require_perm(request, "attendance_manage")
    staff = list(_staff_qs(request))
    if request.method == "POST":
        act = request.POST.get("action")
        sv = _service_get(request, request.POST.get("id")) if request.POST.get("id") else None
        if act == "save":
            name = (request.POST.get("name") or "").strip()[:100]
            if not name:
                messages.error(request, "اكتب اسم الخدمة.")
                return redirect("schedule_services")
            sv = sv or Service(center=request.center, order=Service.objects.filter(center=request.center).count())
            sv.name = name
            sv.color = request.POST.get("color") if _HEX.match(request.POST.get("color") or "") else sv.color
            sv.minutes = _int(request.POST.get("minutes"), 10, 240, 60)
            sv.buffer_before = _int(request.POST.get("before"), 0, 120, 0)
            sv.buffer_after = _int(request.POST.get("after"), 0, 120, 0)
            if "price" in request.POST and P.can(request, "dashboard_view"):
                try:
                    pr = round(float(request.POST.get("price") or 0), 2)
                    sv.price = pr if 0 < pr < 1000000 else None
                except ValueError:
                    sv.price = None
            sv.is_active = request.POST.get("active", "1") == "1"
            sv.save()
            ids = {int(x) for x in request.POST.getlist("providers") if str(x).isdigit()}
            sv.providers.set([u for u in staff if u.pk in ids])
            audit(request, "service_save", sv.name, f"{sv.minutes} دقيقة")
            messages.success(request, f"حُفظت خدمة «{sv.name}».")
        elif act == "toggle" and sv:
            sv.is_active = not sv.is_active
            sv.save()
            messages.success(request, f"{'فُعّلت' if sv.is_active else 'أوقفت'} خدمة «{sv.name}».")
        return redirect("schedule_services")
    allsv = list(Service.objects.filter(center=request.center).prefetch_related("providers"))
    for x in allsv:
        x.pids = {u.pk for u in x.providers.all()}
        x.n_upcoming = x.appointments.filter(status="scheduled", date__gte=timezone.localdate()).count()
    return render(request, "core/schedule_services.html", {"nav": "schedule", "services": allsv, "see_money": P.can(request, "dashboard_view"), "staff": staff,
                                                           "palette": COLORS})


# الإشعارات وقوالب البريد ----------------------------------------------------------

@staff_required
def notifications(request):
    from .models import NotifyTemplate
    if not _feature(request):
        return upgrade_page(request, "attendance")
    require_perm(request, "attendance_manage")
    c = request.center
    if request.method == "POST":
        act, key = request.POST.get("action"), request.POST.get("key")
        if act == "settings":
            c.reminder_hours = _int(request.POST.get("reminder_hours"), 0, 72, 24)
            c.daily_hour = _int(request.POST.get("daily_hour"), 0, 23, 7)
            c.save(update_fields=["reminder_hours", "daily_hour"])
            audit(request, "notify_settings", "", f"تذكير {c.reminder_hours} ساعة، ملخص {c.daily_hour}:00")
            messages.success(request, "حُفظت الإعدادات.")
        elif key in N.BY_KEY and act == "save":
            base = N.BY_KEY[key]
            subject = (request.POST.get("subject") or "").strip()[:200]
            body = (request.POST.get("body") or "").replace("\r\n", "\n").strip()[:3000]
            row, _ = NotifyTemplate.objects.get_or_create(center=c, key=key)
            row.subject = "" if subject == base["subject"] else subject
            row.body = "" if body == base["body"] else body
            row.enabled = request.POST.get("enabled") == "1"
            row.save()
            audit(request, "notify_template", base["label"], "مفعّل" if row.enabled else "موقوف")
            messages.success(request, f"حُفظ «{base['label']}».")
        elif key in N.BY_KEY and act == "reset":
            NotifyTemplate.objects.filter(center=c, key=key).update(subject="", body="")
            messages.success(request, f"أُعيد النص الافتراضي لـ«{N.BY_KEY[key]['label']}».")
        elif key in N.BY_KEY and act == "test":
            t = N.template(c, key)
            if t["channel"] != N.EMAIL:
                messages.error(request, "هذا إشعار داخل البرنامج، لا رسالة بريد.")
            elif not request.user.email:
                messages.error(request, "أضف بريدك الإلكتروني في حسابك لتصلك الرسالة التجريبية.")
            else:
                from . import mailer
                ctx = {**N.SAMPLE, "المركز": c.name, "الأخصائي": request.user.name if key == "daily_staff" else N.SAMPLE["الأخصائي"]}
                try:
                    mailer.send("[تجربة] " + N.render(t["subject"], ctx)[:190], N.render(t["body"], ctx), request.user.email,
                                button=t.get("button"), center=c.name)
                    messages.success(request, f"أُرسلت رسالة تجريبية إلى {request.user.email}.")
                except Exception:
                    messages.error(request, "تعذّر إرسال الرسالة التجريبية. تأكد من إعدادات البريد أو حاول لاحقاً.")
        return redirect(f"{request.path}#{key}" if key else request.path)
    rows = []
    for t in N.TEMPLATES:
        cur = N.template(c, t["key"])
        rows.append({**cur, "default_subject": t["subject"], "default_body": t["body"],
                     "preview_subject": N.render(cur["subject"], {**N.SAMPLE, "المركز": c.name}),
                     "preview_body": N.render(cur["body"], {**N.SAMPLE, "المركز": c.name})})
    groups = [(g, [r for r in rows if r["group"] == g]) for g in (N.PARENT, N.STAFF)]
    from .models import Child
    no_email = Child.objects.filter(center=c, is_active=True, parents__isnull=False).exclude(parents__email__gt="").distinct().count()
    return render(request, "core/schedule_notifications.html", {
        "nav": "schedule", "groups": groups, "center": c, "sample": {**N.SAMPLE, "المركز": c.name},
        "hours_opts": [(0, "بلا تذكير"), (2, "قبل ساعتين"), (6, "قبل 6 ساعات"), (12, "قبل 12 ساعة"), (24, "قبل يوم"), (48, "قبل يومين")],
        "daily_opts": list(range(5, 13)), "no_email": no_email, "me_email": request.user.email})


# تحضير الجلسة -------------------------------------------------------------------

@staff_required
def prep(request, pk):
    from . import prep as PR
    child = get_child(request, pk)
    appt = None
    aid = request.GET.get("a")
    if str(aid or "").isdigit():
        appt = Appointment.objects.filter(pk=aid, child=child).select_related("therapist", "service", "package__service").first()
    if not appt:
        appt = (child.appointments.filter(status="scheduled", date__gte=timezone.localdate())
                .select_related("therapist", "service", "package__service").order_by("date", "time").first())
    return render(request, "core/session_prep.html", {"nav": "schedule", **PR.build(child, appt),
                                                      "can_live": P.can(request, "sessions_record") and P.has_feature(request.center, "live_session")})


# قائمة الانتظار ------------------------------------------------------------------

@staff_required
def waitlist(request):
    from . import waitlist as W
    from .models import WaitlistEntry
    if not _feature(request):
        return upgrade_page(request, "attendance")
    require_perm(request, "attendance_manage")
    c = request.center
    if request.method == "POST":
        act = request.POST.get("action")
        if act == "add":
            child = visible_children(request).filter(pk=request.POST.get("child") or 0).first() if str(request.POST.get("child") or "").isdigit() else None
            name = (request.POST.get("name") or "").strip()[:150]
            if not child and not name:
                messages.error(request, "اختر طفلاً مسجلاً أو اكتب اسم الطفل الجديد.")
                return redirect("schedule_waitlist")
            days = sorted({int(x) for x in request.POST.getlist("days") if str(x).isdigit() and 0 <= int(x) <= 6})
            e = WaitlistEntry.objects.create(center=c, child=child, name="" if child else name,
                                             contact=(request.POST.get("contact") or "")[:40], days=days,
                                             service=_service_get(request, request.POST.get("service")),
                                             therapist=_staff_get(request, request.POST.get("therapist")),
                                             time_from=SC.parse_time(request.POST.get("from")), time_to=SC.parse_time(request.POST.get("to")),
                                             note=(request.POST.get("note") or "")[:300], created_by=request.user)
            audit(request, "waitlist_add", e.label, "")
            messages.success(request, f"أُضيف {e.label} لقائمة الانتظار.")
        elif act in ("remove", "restore"):
            e = WaitlistEntry.objects.filter(center=c, pk=request.POST.get("id") or 0).first()
            if e:
                e.status = "removed" if act == "remove" else "waiting"
                e.save(update_fields=["status"])
        return redirect(request.POST.get("back") if (request.POST.get("back") or "").startswith("/schedule/waitlist/") else "schedule_waitlist")
    # وقت متفرّغ لاقتراح من ينتظره
    d, t = SC.parse_date(request.GET.get("d")), SC.parse_time(request.GET.get("t"))
    slot = None
    if d and t:
        minutes = _int(request.GET.get("m"), 10, 240, SC.DEFAULT_MINUTES)
        th = _staff_get(request, request.GET.get("th"))
        sv = _service_get(request, request.GET.get("sv"))
        slot = {"d": d, "t": t, "minutes": minutes, "th": th, "sv": sv, "day": N.DAYS[d.weekday()],
                "c": W.candidates(c, d, t, minutes, th.pk if th else None, sv.pk if sv else None, limit=10)}
    entries = list(WaitlistEntry.objects.filter(center=c).exclude(status="booked").select_related("child", "service", "therapist")
                   .order_by("status", "created_at"))
    now = timezone.now()
    for e in entries:
        e.waiting_days = (now - e.created_at).days
        e.day_names = "، ".join(N.DAYS[x] for x in sorted(e.days, key=lambda x: (x + 1) % 7)) if e.days else "أي يوم"
    return render(request, "core/schedule_waitlist.html", {
        "nav": "schedule", "entries": entries, "slot": slot, "services": _services(request), "staff": _staff_qs(request),
        "kids": visible_children(request).filter(is_active=True).order_by("name"), "weekdays": A.WEEKDAYS,
        "back": request.get_full_path(), "n_waiting": sum(1 for e in entries if e.status == "waiting")})


# لوحة الإشغال --------------------------------------------------------------------

@staff_required
def occupancy(request):
    from . import occupancy as O
    if not _feature(request):
        return upgrade_page(request, "attendance")
    require_perm(request, "attendance_manage")
    today = timezone.localdate()
    period = "month" if request.GET.get("p") == "month" else "week"
    d = SC.parse_date(request.GET.get("d")) or today
    if period == "week":
        start, days = week_start(d), 7
        prev, nxt = start - timedelta(days=7), start + timedelta(days=7)
    else:
        start = d.replace(day=1)
        nxt = (start + timedelta(days=32)).replace(day=1)
        days, prev = (nxt - start).days, (start - timedelta(days=1)).replace(day=1)
    see_money = P.can(request, "dashboard_view")
    data = O.build(request.center, list(_staff_qs(request)), start, days, see_money=see_money)
    return render(request, "core/schedule_occupancy.html", {
        "nav": "schedule", "o": data, "period": period, "prev": prev, "next": nxt, "today": today,
        "see_money": see_money, "has_waitlist": request.center.waitlist.filter(status="waiting").exists()})
