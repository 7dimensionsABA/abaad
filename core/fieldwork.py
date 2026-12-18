"""سجل الخبرة الميدانية لمرشحي QBA وQASP-S: معايير المسار، وحساب كل فترة وفحص امتثالها، والتقدّم التراكمي، وروابط توقيع المشرف.

المعايير الافتراضية من صفحات بورد QABA (ديسمبر 2026)، ويعدّلها المركز من «مسارات الشهادات» إن تغيّرت:
- QBA: 2000 ساعة، 1200 منها على الأقل في الإشراف والإشراف على البرامج (60%)، والمباشر حتى 800 (40%).
- QASP-S: 1000 ساعة، 600 منها على الأقل في الإشراف أو تطوير البرامج (60%)، والمباشر حتى 40%.
- كلاهما: إشراف 5% في كل فترة لا تتجاوز 30 يوماً، ومن 20 إلى 140 ساعة في الفترة، والإشراف الجماعي حتى 50%،
  ولقاء حضوري أو مباشر بالفيديو ساعة على الأقل، وتُجمع الساعات خلال 7 سنوات.
"""
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core import signing
from django.utils import timezone

from .models import FieldworkContract, FieldworkEntry, FieldworkPeriod, FieldworkTrack

log = logging.getLogger(__name__)
SALT = "abaad.fieldwork-sign"
LINK_DAYS = 30

PRESETS = {
    "qba": {"name": "QBA — محلل سلوك مؤهل", "total_hours": 2000, "min_indirect_pct": 60, "max_direct_pct": 40,
            "supervision_pct": Decimal("5"), "pct_base": "independent", "period_days": 30, "month_min": 20, "month_max": 140,
            "max_group_pct": 50, "live_contact_minutes": 60, "window_years": 7,
            "notes": "2000 ساعة، منها 1200 على الأقل في الإشراف والإشراف على البرامج (تقييم وظيفي، مراجعة بيانات، تدريب الفريق أو الأسر)، "
                     "والمباشر حتى 800. المشرف: QBA أو محلل سلوك معتمد بمستوى الماجستير."},
    "qasp_s": {"name": "QASP-S — ممارس خدمات التوحد المشرف", "total_hours": 1000, "min_indirect_pct": 60, "max_direct_pct": 40,
               "supervision_pct": Decimal("5"), "pct_base": "total", "period_days": 30, "month_min": 20, "month_max": 140,
               "max_group_pct": 50, "live_contact_minutes": 60, "window_years": 7,
               "notes": "1000 ساعة، منها 600 على الأقل في الإشراف أو تطوير البرامج، والمباشر حتى 40%. "
                        "لا تُحتسب الساعات قبل أول مقرر في مسار QASP-S. المشرف: QBA أو محلل سلوك معتمد."},
}
KIND_LETTER = {"direct": "A", "indirect": "B", "sup_ind": "C", "sup_group": "D"}


def ensure_tracks(center):
    """ينشئ مساري QBA وQASP-S للمركز أول مرة."""
    for key, p in PRESETS.items():
        if not FieldworkTrack.objects.filter(center=center, key=key).exists():
            FieldworkTrack.objects.create(center=center, key=key, **p)
    return FieldworkTrack.objects.filter(center=center)


def reset_track(track):
    """يعيد مسار QBA أو QASP-S لمعايير QABA الافتراضية."""
    p = PRESETS.get(track.key)
    if p:
        for k, v in p.items():
            setattr(track, k, v)
        track.save()


def _h(minutes):
    return round(minutes / 60, 2)


# ------------------------------------------------------------------ الفترة
def period_entries(period):
    return FieldworkEntry.objects.filter(contract=period.contract, date__gte=period.start, date__lte=period.end)


def period_summary(period, entries=None):
    """أرقام الفترة وفحص كل شرط. counted = ما يُحتسب من الساعات إن استوفت الفترة الشروط."""
    c, t = period.contract, period.contract.track
    entries = list(period_entries(period) if entries is None else entries)
    m = {k: sum(e.minutes for e in entries if e.kind == k) for k in KIND_LETTER}
    A, B, C, D = (_h(m[k]) for k in ("direct", "indirect", "sup_ind", "sup_group"))
    indep, sup = round(A + B, 2), round(C + D, 2)
    base = indep if t.pct_base == "independent" else round(indep + sup, 2)
    pct = round(sup * 100 / base, 1) if base else 0
    group_pct = round(D * 100 / sup, 1) if sup else 0
    live = [e for e in entries if e.is_supervision and e.live and e.minutes >= t.live_contact_minutes]
    days = (period.end - period.start).days + 1
    need_sup = round(float(t.supervision_pct) * base / 100, 2)
    checks = [
        {"ok": days <= t.period_days, "label": f"مدة الفترة {days} يوماً (الحد {t.period_days})", "key": "days"},
        {"ok": indep >= t.month_min, "label": f"ساعات الخبرة {indep:g} (الحد الأدنى {t.month_min} لتُحتسب الفترة)", "key": "min"},
        {"ok": float(pct) >= float(t.supervision_pct),
         "label": f"الإشراف {sup:g} ساعة = {pct:g}% (المطلوب {t.supervision_pct:g}% = {need_sup:g} ساعة)", "key": "pct"},
        {"ok": group_pct <= t.max_group_pct, "label": f"الإشراف الجماعي {group_pct:g}% من ساعات الإشراف (الحد {t.max_group_pct}%)",
         "key": "group"},
    ]
    if t.live_contact_minutes:
        checks.append({"ok": bool(live), "label": f"لقاء حضوري أو مباشر بالفيديو {t.live_contact_minutes} دقيقة على الأقل", "key": "live"})
    if t.require_observation:
        checks.append({"ok": any(e.observation for e in entries), "label": "ملاحظة المرشح أثناء العمل", "key": "obs"})
    early = [e for e in entries if e.date < c.start_date or (c.end_date and e.date > c.end_date)
             or (c.coursework_start and e.date < c.coursework_start)]
    if early:
        checks.append({"ok": False, "label": f"{len(early)} تسجيلات خارج مدة العقد أو قبل بدء المقررات (لا تُحتسب)", "key": "contract"})
    warn = []
    if indep > t.month_max:
        warn.append(f"تجاوزت الفترة {t.month_max} ساعة، فيُحتسب منها {t.month_max} فقط.")
    ok = all(x["ok"] for x in checks if x["key"] != "contract")
    valid = [e for e in entries if e not in early]
    vA = _h(sum(e.minutes for e in valid if e.kind == "direct"))
    vB = _h(sum(e.minutes for e in valid if e.kind == "indirect"))
    v_ind = vA + vB
    scale = min(1, t.month_max / v_ind) if v_ind else 0
    cA, cB = round(vA * scale, 2), round(vB * scale, 2)
    counted_sup = sup if t.count_supervision else 0
    return {"A": A, "B": B, "C": C, "D": D, "independent": indep, "supervised": sup, "base": base, "pct": pct,
            "need_sup": need_sup, "group_pct": group_pct, "checks": checks, "warn": warn, "ok": ok, "days": days,
            "counted": round(cA + cB + counted_sup, 2) if ok else 0, "counted_direct": cA if ok else 0,
            "counted_indirect": round(cB + counted_sup, 2) if ok else 0, "n": len(entries)}


def open_period(contract):
    return contract.periods.filter(status__in=("draft", "returned")).order_by("-start").first()


def next_period_start(contract):
    last = contract.periods.order_by("-end").first()
    return last.end + timedelta(days=1) if last else contract.start_date


def new_period(contract, start=None, end=None):
    """فترة جديدة تبدأ بعد آخر فترة. تُقصّ إلى الحد الأقصى للمسار ونهاية العقد."""
    start = start or next_period_start(contract)
    last = contract.periods.order_by("-end").first()
    if last and start <= last.end:
        start = last.end + timedelta(days=1)
    max_end = start + timedelta(days=contract.track.period_days - 1)
    end = min(end or max_end, max_end)
    if contract.end_date:
        end = min(end, contract.end_date)
    if end < start:
        return None
    return FieldworkPeriod.objects.create(contract=contract, start=start, end=end)


def period_for_date(contract, d):
    return contract.periods.filter(start__lte=d, end__gte=d).first()


# ------------------------------------------------------------------ التقدّم التراكمي
def progress(contract):
    """التقدّم نحو الشهادة من الفترات الموقّعة، مع ما بانتظار التوقيع كتقدير."""
    t = contract.track
    signed = {"total": 0, "direct": 0, "indirect": 0, "periods": 0}
    pending = 0
    for p in contract.periods.all():
        s = p.summary if p.status == "signed" and p.summary else period_summary(p)
        if p.status == "signed":
            signed["total"] += s["counted"]
            signed["direct"] += s["counted_direct"]
            signed["indirect"] += s["counted_indirect"]
            signed["periods"] += 1
        elif p.status == "submitted":
            pending += s["counted"]
    total = round(signed["total"], 1)
    min_indirect = round(t.total_hours * t.min_indirect_pct / 100)
    max_direct = round(t.total_hours * t.max_direct_pct / 100)
    # المباشر الزائد على الحد لا يُحتسب ضمن الإجمالي
    usable = round(min(signed["direct"], max_direct) + signed["indirect"], 1)
    first = contract.periods.order_by("start").first()
    begin = first.start if first else contract.start_date
    try:
        window_end = begin.replace(year=begin.year + t.window_years)
    except ValueError:  # 29 فبراير
        window_end = begin.replace(year=begin.year + t.window_years, day=28)
    months = max(signed["periods"], 1)
    rate = usable / months
    left = max(t.total_hours - usable, 0)
    return {"total": total, "usable": usable, "direct": round(signed["direct"], 1), "indirect": round(signed["indirect"], 1),
            "pending": round(pending, 1), "required": t.total_hours, "pct": min(100, round(usable * 100 / t.total_hours)) if t.total_hours else 0,
            "min_indirect": min_indirect, "max_direct": max_direct, "direct_over": signed["direct"] > max_direct,
            "indirect_left": max(min_indirect - signed["indirect"], 0), "left": round(left, 1),
            "months_left": round(left / rate) if rate and left else None, "window_end": window_end,
            "periods": signed["periods"], "done": usable >= t.total_hours and signed["indirect"] >= min_indirect}


# ------------------------------------------------------------------ التوقيع
def token(kind, obj):
    return signing.dumps({"k": kind, "id": obj.pk}, salt=SALT, compress=True)


def from_token(tok):
    try:
        d = signing.loads(tok, salt=SALT, max_age=timedelta(days=LINK_DAYS))
    except signing.BadSignature:
        return None, None
    if d.get("k") == "p":
        return "p", FieldworkPeriod.objects.filter(pk=d.get("id")).select_related("contract__track", "contract__supervisee").first()
    if d.get("k") == "f":
        return "f", FieldworkContract.objects.filter(pk=d.get("id")).select_related("track", "supervisee").first()
    return None, None


def sign_link(kind, obj):
    return f"{settings.APP_URL}/fieldwork/sign/{token(kind, obj)}/"


def can_sign(user, contract):
    return bool(user and user.is_authenticated and contract.supervisor_id == user.pk)


def notify_submitted(period):
    """إشعار المشرف: داخل أبعاد إن كان من فريق المركز، وإلا رابط توقيع بالبريد."""
    from . import mailer
    from .services import notify
    c = period.contract
    if c.supervisor_id:
        notify(c.supervisor, f"📝 {c.supervisee.name} رفع فترة الخبرة الميدانية {period.start:%Y-%m-%d} إلى {period.end:%Y-%m-%d} لتوقيعك",
               f"/fieldwork/{c.pk}/#p{period.pk}")
        return True
    if c.ext_email:
        try:
            mailer.send(f"توقيع سجل الخبرة الميدانية: {c.supervisee.name}",
                        f"مرحباً {c.ext_name or ''}،\n\nرفع {c.supervisee.name} سجل الخبرة الميدانية ({c.track.name}) "
                        f"للفترة من {period.start:%Y-%m-%d} إلى {period.end:%Y-%m-%d}. راجعوا الساعات وقيّموا الأداء ووقّعوا من الرابط "
                        f"(صالح {LINK_DAYS} يوماً):\n\n{sign_link('p', period)}", c.ext_email, button="مراجعة السجل وتوقيعه",
                        center=c.center.name)
            return True
        except Exception:
            log.exception("fieldwork sign email failed")
    return False


def sign_period(period, name, rating, notes, user=None, ip=None):
    s = period_summary(period)
    period.status, period.rating, period.rating_notes = "signed", rating, notes[:2000]
    period.signed_at, period.signed_name, period.signed_by, period.signed_ip = timezone.now(), name[:150], user, ip
    period.summary = s
    period.save()
    from .services import notify
    notify(period.contract.supervisee, f"✓ وقّع المشرف فترة الخبرة الميدانية {period.start:%Y-%m-%d} إلى {period.end:%Y-%m-%d}",
           f"/fieldwork/{period.contract_id}/#p{period.pk}")


def return_period(period, notes):
    period.status, period.rating_notes = "returned", notes[:2000]
    period.save()
    from .services import notify
    notify(period.contract.supervisee, f"↩︎ أعاد المشرف فترة {period.start:%Y-%m-%d} للتصحيح: {notes[:120]}",
           f"/fieldwork/{period.contract_id}/#p{period.pk}")


def sign_final(contract, name):
    contract.final_signed_at, contract.final_signed_name = timezone.now(), name[:150]
    contract.final_summary = {k: (str(v) if hasattr(v, "isoformat") else v) for k, v in progress(contract).items()}
    contract.status = "ended"
    if not contract.end_date:
        contract.end_date = timezone.localdate()
    contract.save()
