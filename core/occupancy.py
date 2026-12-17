"""لوحة إشغال الأخصائيين: الساعات المحجوزة مقابل المتاحة، والفراغات القابلة للحجز، وتقدير الإيرادات.

المتاح = ساعات العمل (الخاصة بالأخصائي أو ساعات المركز) ناقص الإجازات والعطل.
المحجوز = مدة المواعيد مع أوقاتها الفاصلة، عدا الغياب بسبب الأخصائي أو المركز (لم يكن الوقت مستخدماً).
"""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from . import attendance as A
from . import scheduling as SC
from .models import Appointment, SessionPackage

MIN_GAP = 45  # أقل فراغ يستحق الذكر (دقيقة)


def _subtract(spans, cuts):
    """يطرح فترات cuts من spans. كلها (بداية، نهاية) بالدقائق."""
    out = list(spans)
    for c0, c1 in cuts:
        nxt = []
        for s0, s1 in out:
            if c1 <= s0 or c0 >= s1:
                nxt.append((s0, s1))
                continue
            if s0 < c0:
                nxt.append((s0, c0))
            if c1 < s1:
                nxt.append((c1, s1))
        out = nxt
    return out


def _len(spans):
    return sum(e - s for s, e in spans)


def build(center, staff, start, days, see_money=False, now=None):
    end = start + timedelta(days=days - 1)
    now = now or timezone.localtime()
    today, now_m = now.date(), now.hour * 60 + now.minute
    ids = [u.pk for u in staff]
    hmap = SC.hours_map(center, staff)
    appts = list(Appointment.objects.filter(therapist_id__in=ids, date__range=(start, end))
                 .select_related("service", "package__service", "child"))
    offs = {}
    d = start
    while d <= end:
        offs[d] = SC.offs_on(center, d, ids)
        d += timedelta(days=1)

    rows, gaps = [], []
    for u in staff:
        avail = booked = sessions = 0
        undefined = True
        mine = [a for a in appts if a.therapist_id == u.pk]
        for i in range(days):
            d = start + timedelta(days=i)
            hours = SC.hours_for(center, u.pk, d.weekday(), hmap)
            if hours is None:
                continue
            undefined = False
            cut = [(s, e) for uid, s, e, _ in offs[d] if uid in (None, u.pk)]
            work = _subtract(hours, cut)
            avail += _len(work)
            busy = []
            for a in mine:
                if a.date != d or not a.time or (a.status == "absent" and a.reason in ("therapist", "center")):
                    continue
                b0, b1 = SC.busy_span(a)
                busy.append((b0, b1))
                sessions += 1
            # المحجوز داخل ساعات العمل فقط (تفادي إشغال فوق 100٪ بسبب مواعيد استثنائية)
            booked += _len(work) - _len(_subtract(work, busy))
            if d > today or (d == today):
                for s, e in _subtract(work, busy):
                    if d == today:
                        s = max(s, now_m)
                    if e - s >= MIN_GAP:
                        gaps.append({"u": u, "d": d, "s": SC.fmt(s), "e": SC.fmt(e), "minutes": e - s,
                                     "day": SC.DAYS[d.weekday()]})
        if undefined and not mine:
            continue  # من لا ساعات عمل له ولا مواعيد (مثل الإداريين) لا يظهر
        rate = round(booked * 100 / avail) if avail else None
        rows.append({"u": u, "avail": avail, "booked": booked, "free": max(0, avail - booked), "sessions": sessions,
                     "rate": rate, "undefined": undefined,
                     "level": "" if rate is None else ("high" if rate >= 90 else "ok" if rate >= 60 else "low")})
    rows.sort(key=lambda r: (r["rate"] is None, -(r["rate"] or 0)))
    gaps.sort(key=lambda g: (g["d"], g["s"]))
    tot_a, tot_b = sum(r["avail"] for r in rows), sum(r["booked"] for r in rows)
    out = {"rows": rows, "gaps": gaps[:60], "n_gaps": len(gaps), "start": start, "end": end,
           "avail_h": round(tot_a / 60, 1), "booked_h": round(tot_b / 60, 1), "free_h": round(max(0, tot_a - tot_b) / 60, 1),
           "rate": round(tot_b * 100 / tot_a) if tot_a else None, "undefined": [r["u"] for r in rows if r["undefined"]]}
    if see_money:
        out["money"] = money(center, appts, ids)
    return out


def _price(a):
    sv = SC.service_of(a)
    return sv.price if sv and sv.price else None


def money(center, appts, ids):
    """الإيرادات المتوقعة للفترة من المواعيد، وقيمة الجلسات المتبقية غير المجدولة في الباقات النشطة."""
    period = Decimal(0)
    unpriced = 0
    for a in appts:
        if a.status == "absent" and not a.counts:
            continue
        p = _price(a)
        if p is None:
            unpriced += 1
        else:
            period += p
    pending = Decimal(0)
    pkgs = (SessionPackage.objects.filter(child__center=center, is_active=True)
            .select_related("service").prefetch_related("appointments"))
    n_pending = 0
    for pkg in pkgs:
        left = A.balance(pkg)["to_schedule"]
        if left and pkg.service and pkg.service.price:
            pending += pkg.service.price * left
            n_pending += left
    return {"period": period, "unpriced": unpriced, "pending": pending, "n_pending": n_pending}
