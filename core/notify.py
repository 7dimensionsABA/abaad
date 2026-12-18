"""إشعارات المواعيد: رسائل البريد للأسرة والإشعارات داخل البرنامج للفريق.

- النصوص الافتراضية هنا، ويعدّلها المركز من «الإشعارات» (NotifyTemplate). المتغيرات بين { }.
- الإرسال بعد حفظ العملية (on_commit)، وأي فشل في البريد لا يوقف الحجز أو النقل.
- ما يُرسل مرة واحدة (التذكير، الملخص اليومي، تنبيه الباقة، الغياب المتكرر) يُسجَّل في NotifyLog فلا يتكرر.
"""
import logging
import re
from datetime import datetime, timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

log = logging.getLogger(__name__)

PARENT, STAFF = "للأسرة", "للفريق"
EMAIL, APP = "email", "app"

COMMON = ["الطفل", "المركز", "ولي_الأمر", "رابط_البوابة"]
APPT = ["التاريخ", "اليوم", "الوقت", "الخدمة", "الأخصائي"]

TEMPLATES = [
    {"key": "booked_parent", "label": "حجز مواعيد جديدة", "group": PARENT, "channel": EMAIL, "button": "عرض المواعيد",
     "vars": COMMON + ["المواعيد", "العدد"],
     "subject": "مواعيد {الطفل} في {المركز}",
     "body": "مرحباً {ولي_الأمر}،\n\nحُجز لـ{الطفل} {العدد}:\n{المواعيد}\n\nتجدون كل المواعيد، ويمكنكم الاعتذار عن أي موعد، من بوابة أبعاد:\n{رابط_البوابة}"},
    {"key": "moved_parent", "label": "تغيير موعد", "group": PARENT, "channel": EMAIL, "button": "عرض المواعيد",
     "vars": COMMON + APPT + ["الموعد_السابق"],
     "subject": "تغيّر موعد {الطفل}",
     "body": "مرحباً {ولي_الأمر}،\n\nتغيّر موعد {الطفل}:\nكان: {الموعد_السابق}\nأصبح: {اليوم} {التاريخ} الساعة {الوقت} · {الخدمة} مع {الأخصائي}\n\n{رابط_البوابة}"},
    {"key": "cancelled_parent", "label": "إلغاء موعد من المركز", "group": PARENT, "channel": EMAIL, "button": "عرض المواعيد",
     "vars": COMMON + APPT,
     "subject": "أُلغي موعد {الطفل} يوم {اليوم} {التاريخ}",
     "body": "مرحباً {ولي_الأمر}،\n\nأُلغي موعد {الطفل} يوم {اليوم} {التاريخ} الساعة {الوقت} ({الخدمة}). سيتواصل معكم المركز لموعد بديل إن لزم.\n\n{رابط_البوابة}"},
    {"key": "reminder_parent", "label": "تذكير قبل الموعد", "group": PARENT, "channel": EMAIL, "button": "الاعتذار أو عرض المواعيد",
     "vars": COMMON + APPT,
     "subject": "تذكير: موعد {الطفل} {اليوم} الساعة {الوقت}",
     "body": "مرحباً {ولي_الأمر}،\n\nنذكّركم بموعد {الطفل}:\n{اليوم} {التاريخ} الساعة {الوقت} · {الخدمة} مع {الأخصائي}\n\nإن تعذّر الحضور فاعتذروا من البوابة مبكراً حسب شروط الخدمة:\n{رابط_البوابة}"},
    {"key": "low_package_parent", "label": "اقتراب انتهاء الباقة", "group": PARENT, "channel": EMAIL, "button": "عرض الباقة",
     "vars": COMMON + ["الخدمة", "المتبقي"],
     "subject": "باقة {الطفل} قاربت على الانتهاء",
     "body": "مرحباً {ولي_الأمر}،\n\nبقي في باقة {الطفل} ({الخدمة}) {المتبقي}. للتجديد تواصلوا مع {المركز}.\n\n{رابط_البوابة}"},
    {"key": "booked_staff", "label": "موعد جديد للأخصائي", "group": STAFF, "channel": APP,
     "vars": ["الطفل", "المواعيد_مختصرة", "العدد"],
     "subject": "", "body": "مواعيد جديدة لك مع {الطفل}: {المواعيد_مختصرة}"},
    {"key": "moved_staff", "label": "تغيير موعد للأخصائي", "group": STAFF, "channel": APP,
     "vars": ["الطفل"] + APPT + ["الموعد_السابق"],
     "subject": "", "body": "تغيّر موعد {الطفل}: من {الموعد_السابق} إلى {اليوم} {التاريخ} {الوقت}"},
    {"key": "cancelled_staff", "label": "إلغاء موعد للأخصائي", "group": STAFF, "channel": APP,
     "vars": ["الطفل"] + APPT,
     "subject": "", "body": "أُلغي موعد {الطفل} يوم {اليوم} {التاريخ} {الوقت}"},
    {"key": "daily_staff", "label": "ملخص الأخصائي اليومي", "group": STAFF, "channel": EMAIL, "button": "فتح الجدول",
     "vars": ["الأخصائي", "المركز", "التاريخ", "اليوم", "العدد", "المواعيد", "رابط_الجدول"],
     "subject": "جدولك اليوم: {العدد}",
     "body": "مرحباً {الأخصائي}،\n\nجدولك اليوم {اليوم} {التاريخ}:\n{المواعيد}\n\n{رابط_الجدول}"},
    {"key": "low_package_staff", "label": "اقتراب انتهاء باقة (للإدارة)", "group": STAFF, "channel": APP,
     "vars": ["الطفل", "الخدمة", "المتبقي"],
     "subject": "", "body": "باقة {الطفل} ({الخدمة}) قاربت على الانتهاء: بقي {المتبقي}"},
    {"key": "absences_staff", "label": "غياب متكرر", "group": STAFF, "channel": APP,
     "vars": ["الطفل", "العدد"],
     "subject": "", "body": "غاب {الطفل} {العدد} مواعيد متتالية. يُقترح التواصل مع الأسرة."},
]
TEMPLATES.insert(5, {"key": "session_summary_parent", "label": "ملخص ما بعد الجلسة", "group": PARENT, "channel": EMAIL,
                     "button": "متابعة تقدّم {الطفل}", "feature": "parent_portal",
                     "vars": ["الطفل", "المركز", "ولي_الأمر", "رابط_البوابة", "التاريخ", "اليوم", "الأخصائي", "الأهداف", "الإنجاز", "نشاط_البيت"],
                     "subject": "ماذا تعلّم {الطفل} اليوم؟",
                     "body": "مرحباً {ولي_الأمر}،\n\nعمل {الطفل} اليوم ({اليوم} {التاريخ}) مع {الأخصائي} على:\n{الأهداف}\n\n{الإنجاز}\n\nنشاط للبيت:\n{نشاط_البيت}\n\nتابعوا تقدّم {الطفل} من البوابة:\n{رابط_البوابة}"})
TEMPLATES.append({"key": "prep_staff", "label": "تحضير الجلسة قبل موعدها", "group": STAFF, "channel": APP,
                  "vars": ["الطفل", "الوقت", "الخدمة"],
                  "subject": "", "body": "جلسة {الطفل} الساعة {الوقت} ({الخدمة}) بعد قليل. التحضير جاهز: الأهداف وأين توقفتم."})
TEMPLATES.append({"key": "continuity_staff", "label": "تنبيه الاستمرارية", "group": STAFF, "channel": APP,
                  "vars": ["الطفل", "السبب"],
                  "subject": "", "body": "متابعة {الطفل}: {السبب}. يُقترح التواصل مع الأسرة أو مراجعة توزيع الأخصائيين."})
TEMPLATES.append({"key": "slot_freed_staff", "label": "تفرّغ موعد ومقترح من قائمة الانتظار", "group": STAFF, "channel": APP,
                  "vars": ["اليوم", "التاريخ", "الوقت", "الأخصائي", "المقترح"],
                  "subject": "", "body": "تفرّغ موعد {اليوم} {التاريخ} {الوقت} مع {الأخصائي}. من قائمة الانتظار: {المقترح}"})
PREP_MINUTES = 45
TEMPLATES.insert(6, {"key": "challenge_parent", "label": "تحدي البيت الأسبوعي", "group": PARENT, "channel": EMAIL,
                     "button": "سجّلوا أيام التحدي", "feature": "parent_portal",
                     "vars": ["الطفل", "المركز", "ولي_الأمر", "رابط_البوابة", "التحدي", "الطريقة", "الأيام"],
                     "subject": "تحدي هذا الأسبوع مع {الطفل} 🏠",
                     "body": "مرحباً {ولي_الأمر}،\n\nتحدي هذا الأسبوع: {التحدي}\n\nكيف تطبقونه:\n{الطريقة}\n\nالمطلوب {الأيام} أيام من الأحد إلى السبت. "
                             "بعد كل يوم سجّلوه بضغطة من البوابة:\n{رابط_البوابة}"})
TEMPLATES.append({"key": "challenge_done_staff", "label": "اكتمال تحدي البيت", "group": STAFF, "channel": APP,
                  "vars": ["الطفل", "التحدي", "الأيام"],
                  "subject": "", "body": "🏆 أكملت أسرة {الطفل} تحدي البيت: {التحدي} ({الأيام} أيام)"})
TEMPLATES.insert(7, {"key": "achievement_parent", "label": "بطاقة الإنجاز الشهرية", "group": PARENT, "channel": EMAIL,
                     "button": "عرض بطاقة {الطفل}", "feature": "parent_portal",
                     "vars": ["الطفل", "المركز", "ولي_الأمر", "رابط_البوابة", "الشهر", "الإنجاز"],
                     "subject": "🏅 بطاقة إنجاز {الطفل} لشهر {الشهر}",
                     "body": "مرحباً {ولي_الأمر}،\n\nانتهى شهر {الشهر}، وهذه حصيلة {الطفل}: {الإنجاز}\n\n"
                             "جهزنا لكم بطاقة إنجاز بصورة جميلة تشاركونها مع العائلة:\n{رابط_البوابة}"})
# فريق الحالة: المسؤولية والتمرير واستحقاق التقارير (core/caseteam.py)
TEMPLATES += [
    {"key": "case_lead_staff", "label": "تعيينك أخصائياً مسؤولاً", "group": STAFF, "channel": APP,
     "vars": ["الطفل", "التخصص", "الملخص"],
     "subject": "", "body": "أصبحت الأخصائي المسؤول عن {الطفل} ({التخصص}). {الملخص}"},
    {"key": "case_handover_staff", "label": "طلب تمرير حالة بانتظار الاعتماد", "group": STAFF, "channel": APP,
     "vars": ["الطفل", "النوع", "إلى", "التخصص"],
     "subject": "", "body": "طلب {النوع} لـ{الطفل} ({التخصص}) إلى {إلى} بانتظار اعتمادك."},
    {"key": "case_cover_staff", "label": "بدء تغطية مؤقتة", "group": STAFF, "channel": APP,
     "vars": ["الطفل", "التخصص", "الفترة"],
     "subject": "", "body": "تغطّي حالة {الطفل} ({التخصص}) {الفترة}، وتصلك تنبيهاتها في هذه الفترة."},
    {"key": "report_due_staff", "label": "تقرير مستحق قريباً", "group": STAFF, "channel": APP,
     "vars": ["الطفل", "التقرير", "التاريخ"],
     "subject": "", "body": "{التقرير} لـ{الطفل} مستحق بتاريخ {التاريخ}."},
    {"key": "member_suggest_staff", "label": "اقتراح إضافة بديل مشاركاً", "group": STAFF, "channel": APP,
     "vars": ["الطفل", "الأخصائي", "العدد"],
     "subject": "", "body": "{الأخصائي} أعطى {الطفل} {العدد} هذا الشهر بديلاً. هل تضيفه مشاركاً في فريق الحالة؟"},
]
BY_KEY = {t["key"]: t for t in TEMPLATES}
DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
LOW_LEFT = 2
ABSENCES = 3
_VAR = re.compile(r"\{([^{}\n]{1,30})\}")


# النصوص --------------------------------------------------------------------

def render(text, ctx):
    return _VAR.sub(lambda m: str(ctx[m.group(1)]) if m.group(1) in ctx else m.group(0), text or "")


def template(center, key):
    """النص الفعلي: تخصيص المركز إن وُجد، وإلا الافتراضي."""
    from .models import NotifyTemplate
    base = BY_KEY[key]
    row = NotifyTemplate.objects.filter(center=center, key=key).first() if center else None
    return {**base, "subject": (row.subject if row and row.subject else base["subject"]),
            "body": (row.body if row and row.body.strip() else base["body"]),
            "enabled": row.enabled if row else True, "custom": bool(row and (row.subject or row.body.strip()))}


def first_name(child):
    return (child.name or "").split()[0] if child.name else ""


def _hm(t):
    return f"{t:%H:%M}" if t else "—"


def appt_vars(a):
    from . import scheduling as SC
    sv = SC.service_of(a)
    end = SC.to_time(SC.mins(a.time) + SC.duration(a)) if a.time else None
    return {"التاريخ": f"{a.date.day}/{a.date.month}", "اليوم": DAYS[a.date.weekday()],
            # «إلى» بدل الشَّرطة: الشَّرطة بين وقتين تنقلب في النص العربي (10:00–09:00)
            "الوقت": f"{_hm(a.time)} إلى {_hm(end)}" if a.time else "بدون وقت محدد",
            "الخدمة": sv.name if sv else "جلسة", "الأخصائي": a.therapist.name if a.therapist_id else "الفريق"}


def appt_line(a, with_child=False):
    v = appt_vars(a)
    who = f" · {first_name(a.child)}" if with_child else ""
    return f"• {v['اليوم']} {v['التاريخ']} · {v['الوقت']} · {v['الخدمة']}{who}" + (f" مع {v['الأخصائي']}" if not with_child else "")


def count_label(n):
    return "موعد واحد" if n == 1 else "موعدان" if n == 2 else f"{n} مواعيد" if n <= 10 else f"{n} موعداً"


def child_vars(child):
    return {"الطفل": first_name(child), "المركز": child.center.name if child.center_id else "",
            "رابط_البوابة": f"{settings.APP_URL}/parent/child/{child.pk}/#att"}


# الإرسال -------------------------------------------------------------------

def _email(center, key, to, ctx):
    t = template(center, key)
    if not t["enabled"] or not to:
        return 0
    from . import mailer
    n = 0
    for addr, extra in to:
        c = {**ctx, **extra}
        try:
            mailer.send(render(t["subject"], c)[:200], render(t["body"], c), addr, button=render(t.get("button") or "", c) or None,
                        center=center.name if center else None)
            n += 1
        except Exception:  # البريد لا يوقف العمل أبداً
            log.exception("notify email failed: %s", key)
    return n


def _app(center, key, users, ctx, url=""):
    t = template(center, key)
    if not t["enabled"]:
        return 0
    from . import services as S
    seen = set()
    for u in users:
        if u and u.pk not in seen and u.is_active:
            seen.add(u.pk)
            S.notify(u, render(t["body"], ctx), url)
    return len(seen)


def parent_recipients(child):
    return [(u.email, {"ولي_الأمر": u.name if u.display_name or u.first_name else "ولي الأمر"})
            for u in child.parents.filter(is_active=True).exclude(email="")]


def managers(center):
    from . import permissions as P
    from .models import User
    return [u for u in User.objects.filter(center=center, is_active=True, role__in=["center_admin", "supervisor"])
            if "attendance_manage" in P.user_perms(u, center)]


def once(kind, ref):
    """True أول مرة فقط لهذا (النوع، المرجع)."""
    from .models import NotifyLog
    try:
        with transaction.atomic():
            NotifyLog.objects.create(kind=kind, ref=str(ref)[:80])
        return True
    except IntegrityError:
        return False


def later(fn, *args):
    """ينفّذ بعد حفظ العملية الحالية، ولا يرفع أي خطأ للمستخدم."""
    def run():
        try:
            fn(*args)
        except Exception:
            log.exception("notify failed: %s", getattr(fn, "__name__", fn))
    transaction.on_commit(run)


def _feature(center):
    from . import permissions as P
    return center is not None and P.has_feature(center, "attendance")


# الأحداث -------------------------------------------------------------------

def booked(appts, actor=None):
    """حجز موعد أو سلسلة: بريد واحد للأسرة لكل طفل، وإشعار لكل أخصائي (عدا من حجز)."""
    from collections import defaultdict
    today = timezone.localdate()
    by_child = defaultdict(list)
    for a in appts:
        if a.date >= today:
            by_child[a.child_id].append(a)
    for items in by_child.values():
        items.sort(key=lambda a: (a.date, a.time or datetime.min.time()))
        child = items[0].child
        if not _feature(child.center):
            continue
        ctx = {**child_vars(child), "العدد": count_label(len(items)),
               "المواعيد": "\n".join(appt_line(a) for a in items[:30]) + (f"\n… و{len(items) - 30} غيرها" if len(items) > 30 else "")}
        _email(child.center, "booked_parent", parent_recipients(child), ctx)
        by_th = defaultdict(list)
        for a in items:
            if a.therapist_id and (not actor or a.therapist_id != actor.pk):
                by_th[a.therapist_id].append(a)
        for lst in by_th.values():
            short = "، ".join(f"{appt_vars(a)['اليوم']} {appt_vars(a)['التاريخ']} {_hm(a.time)}" for a in lst[:6]) + ("…" if len(lst) > 6 else "")
            _app(child.center, "booked_staff", [lst[0].therapist], {"الطفل": first_name(child), "العدد": len(lst),
                                                                    "المواعيد_مختصرة": short}, f"/schedule/?d={lst[0].date:%Y-%m-%d}")


def moved(a, old_date, old_time, old_therapist_id, actor=None):
    from .models import User
    child = a.child
    if not _feature(child.center) or a.date < timezone.localdate():
        return
    old = f"{DAYS[old_date.weekday()]} {old_date.day}/{old_date.month} الساعة {_hm(old_time)}"
    ctx = {**child_vars(child), **appt_vars(a), "الموعد_السابق": old}
    _email(child.center, "moved_parent", parent_recipients(child), ctx)
    users = [u for u in User.objects.filter(pk__in={a.therapist_id, old_therapist_id} - {None})
             if not actor or u.pk != actor.pk]
    _app(child.center, "moved_staff", users, ctx, f"/schedule/?d={a.date:%Y-%m-%d}")


def cancelled_ctx(a):
    """يُجمع قبل الحذف، ثم يُرسل بعد الحفظ."""
    return {"center": a.child.center, "child": a.child, "therapist": a.therapist, "past": a.date < timezone.localdate(),
            "ctx": {**child_vars(a.child), **appt_vars(a)}, "date": a.date}


def cancelled(info, actor=None):
    if info["past"] or not _feature(info["center"]):
        return
    _email(info["center"], "cancelled_parent", parent_recipients(info["child"]), info["ctx"])
    if info["therapist"] and (not actor or info["therapist"].pk != actor.pk):
        _app(info["center"], "cancelled_staff", [info["therapist"]], info["ctx"], f"/schedule/?d={info['date']:%Y-%m-%d}")


def challenge_launched(ch):
    child = ch.child
    if not once("challenge", ch.pk):
        return 0
    ctx = {**child_vars(child), "رابط_البوابة": f"{settings.APP_URL}/parent/child/{child.pk}/#challenge",
           "التحدي": ch.title, "الأيام": ch.target_days}
    ctx["الطريقة"] = render(ch.how_to or "", ctx) or "اسألوا الأخصائي عن طريقة التطبيق."
    return _email(child.center, "challenge_parent", parent_recipients(child), ctx)


def challenge_done(ch):
    child = ch.child
    if not once("challenge_done", ch.pk):
        return 0
    users = list(child.therapists.all()) + ([ch.created_by] if ch.created_by_id else [])
    return _app(child.center, "challenge_done_staff", users,
                {"الطفل": first_name(child), "التحدي": ch.title, "الأيام": ch.target_days}, f"/children/{child.pk}/?tab=family")


def slot_freed(info):
    """بعد إلغاء موعد قادم أو اعتذار عنه: اقتراح من قائمة الانتظار لمن يدير الحضور."""
    from . import waitlist as W
    center = info["center"]
    if info["past"] or not _feature(center):
        return 0
    c = W.candidates(center, info["date"], info["time"], info["minutes"], info["therapist_id"], info["service_id"], limit=3)
    if not c:
        return 0
    names = "، ".join(f"{m['entry'].label} (ينتظر منذ {m['waiting_days']} يوماً)" for m in c)
    url = f"/schedule/waitlist/?d={info['date']:%Y-%m-%d}&t={info['time']:%H:%M}&m={info['minutes']}" \
          + (f"&th={info['therapist_id']}" if info["therapist_id"] else "") + (f"&sv={info['service_id']}" if info["service_id"] else "")
    return _app(center, "slot_freed_staff", managers(center), {**info["vars"], "المقترح": names}, url)


def slot_info(a):
    from . import scheduling as SC
    sv = SC.service_of(a)
    return {"center": a.child.center, "date": a.date, "time": a.time, "minutes": SC.duration(a), "therapist_id": a.therapist_id,
            "service_id": sv.pk if sv else None, "past": a.date < timezone.localdate() or not a.time, "vars": appt_vars(a)}


def status_changed(a):
    """بعد تسجيل الحضور أو الغياب: تنبيه اقتراب انتهاء الباقة، والغياب المتكرر."""
    from . import attendance as A
    from . import scheduling as SC
    child = a.child
    if not _feature(child.center):
        return
    p = a.package
    if p and p.is_active:
        b = A.balance(p)
        if 0 < b["remaining"] <= LOW_LEFT and once("low_package", p.pk):
            sv = p.service.name if p.service_id else "الجلسات"
            ctx = {**child_vars(child), "الخدمة": sv, "المتبقي": "جلسة واحدة" if b["remaining"] == 1 else "جلستان"}
            _email(child.center, "low_package_parent", parent_recipients(child), ctx)
            _app(child.center, "low_package_staff", managers(child.center), ctx, f"/children/{child.pk}/?tab=attendance#pkg{p.pk}")
    if a.status == "absent":
        # مرة واحدة لكل سلسلة: عند بلوغها 3 بالضبط (ما قبلها حضور أو لا شيء)
        last = list(child.appointments.exclude(status="scheduled").order_by("-date", "-time")[:ABSENCES + 1])
        streak = len(last) >= ABSENCES and all(x.status == "absent" for x in last[:ABSENCES]) and \
            (len(last) == ABSENCES or last[ABSENCES].status != "absent")
        if streak and once("absences", f"{child.pk}:{last[0].pk}"):
            users = managers(child.center) + [u for u in child.therapists.all()]
            _app(child.center, "absences_staff", users, {"الطفل": first_name(child), "العدد": ABSENCES},
                 f"/children/{child.pk}/?tab=attendance")


# ملخص ما بعد الجلسة ---------------------------------------------------------

HOME_DEFAULT = "شجّعوا {الطفل} على استخدام ما تدرّب عليه اليوم في مواقف البيت اليومية، وامدحوه فور نجاحه."


def session_summary(sess):
    """ما عمل عليه الطفل في الجلسة: نسبة الأداء المستقل لكل هدف، والاتجاه مقارنة بالجلسة السابقة، وما حقق الإتقان."""
    from . import services as S
    from .models import TrialRecord
    rows, achieved = [], []
    seen = set()
    for r in sess.trials.select_related("goal").order_by("recorded_at"):
        g = r.goal
        if g.pk in seen or g.status == "paused" or not r.total and r.value is None:
            continue
        seen.add(g.pk)
        prev = (TrialRecord.objects.filter(goal=g, recorded_at__lt=r.recorded_at).exclude(session=sess)
                .order_by("-recorded_at").first())
        arrow = ""
        if prev and (prev.total or prev.value is not None):
            d = r.pct - prev.pct
            arrow = "↑" if d >= 5 else "↓" if d <= -5 else ""
        rows.append({"goal": g.title, "pct": round(r.pct), "arrow": arrow})
        st = S.goal_status(g)
        if st.get("mastery") and g.status != "mastered":
            achieved.append(g.title)
    return {"rows": rows, "achieved": achieved}


def home_activity(child):
    fg = child.family_goals.filter(is_active=True).order_by("-created_at").first()
    if not fg:
        return None
    how = (fg.how_to or "").strip().split("\n")[0][:200]
    return f"{fg.title}" + (f": {how}" if how else "")


def send_session_summary(sess):
    from . import permissions as P
    child = sess.child
    if not P.has_feature(child.center, "parent_portal") or not once("session_summary", sess.pk):
        return 0
    data = session_summary(sess)
    if not data["rows"]:
        return 0
    day = timezone.localtime(sess.started_at).date()
    ctx = {**child_vars(child), "رابط_البوابة": f"{settings.APP_URL}/parent/child/{child.pk}/",
           "التاريخ": f"{day.day}/{day.month}", "اليوم": DAYS[day.weekday()],
           "الأخصائي": sess.therapist.name if sess.therapist_id else "الفريق",
           "الأهداف": "\n".join(f"• {x['goal']}: {x['pct']}% بدون مساعدة {x['arrow']}".rstrip() for x in data["rows"][:8]),
           "الإنجاز": ("🎉 حقق {0} معيار الإتقان في: {1}".format(first_name(child), "، ".join(data["achieved"]))
                       if data["achieved"] else "كل جلسة خطوة إلى الأمام، شكراً لمتابعتكم."),
           }
    ctx["نشاط_البيت"] = home_activity(child) or render(HOME_DEFAULT, ctx)
    return _email(child.center, "session_summary_parent", parent_recipients(child), ctx)


# المهمة المجدولة -------------------------------------------------------------

def send_reminders(now=None):
    """تذكير الأسرة قبل الموعد بعدد ساعات المركز. يُرسل مرة واحدة لكل موعد بتاريخه ووقته."""
    from . import attendance as A
    from .models import Appointment, Center
    now = now or timezone.now()
    sent = 0
    for center in Center.objects.filter(is_active=True, reminder_hours__gt=0):
        if not _feature(center):
            continue
        horizon = now + timedelta(hours=center.reminder_hours)
        qs = (Appointment.objects.filter(child__center=center, child__is_active=True, status="scheduled", time__isnull=False,
                                         date__gte=timezone.localtime(now).date(), date__lte=timezone.localtime(horizon).date())
              .select_related("child__center", "therapist", "service", "package__service"))
        for a in qs:
            at = A.appt_dt(a)
            if now < at <= horizon and once("reminder", f"{a.pk}:{a.date}:{a.time}"):
                sent += _email(center, "reminder_parent", parent_recipients(a.child), {**child_vars(a.child), **appt_vars(a)})
    return sent


def send_prep(now=None):
    """قبل الموعد بـ45 دقيقة: إشعار للأخصائي برابط تحضير الجلسة. مرة واحدة لكل موعد بوقته."""
    from . import attendance as A
    from .models import Appointment, Center
    now = now or timezone.now()
    soon = now + timedelta(minutes=PREP_MINUTES)
    n = 0
    for center in Center.objects.filter(is_active=True):
        if not _feature(center):
            continue
        for a in (Appointment.objects.filter(child__center=center, status="scheduled", therapist__isnull=False, time__isnull=False,
                                             date=timezone.localtime(now).date())
                  .select_related("child", "therapist", "service", "package__service")):
            if now < A.appt_dt(a) <= soon and once("prep", f"{a.pk}:{a.date}:{a.time}"):
                v = appt_vars(a)
                n += _app(center, "prep_staff", [a.therapist], {"الطفل": first_name(a.child), "الوقت": _hm(a.time), "الخدمة": v["الخدمة"]},
                          f"/children/{a.child_id}/prep/?a={a.pk}")
    return n


def send_continuity(now=None):
    """مرة يومياً بعد ساعة الملخص: تنبيه الإدارة وأخصائيي الطفل بالانقطاع أو كثرة تغيّر الأخصائي. مرة لكل حالة."""
    from . import continuity as C
    from .models import Center
    now = now or timezone.now()
    local = timezone.localtime(now)
    n = 0
    for center in Center.objects.filter(is_active=True):
        if not _feature(center) or local.hour < center.daily_hour or not once("continuity_run", f"{center.pk}:{local.date()}"):
            continue
        mgr = managers(center)
        for x in C.center_alerts(center, today=local.date()):
            if once("continuity_" + x["kind"], x["ref"]):
                users = mgr + list(x["child"].therapists.all())
                n += _app(center, "continuity_staff", users, {"الطفل": first_name(x["child"]), "السبب": x["text"]},
                          f"/children/{x['child'].pk}/?tab=attendance")
    return n


def send_achievements(now=None):
    """في اليوم الأول من الشهر بعد ساعة المركز: رسالة بطاقة إنجاز الشهر الماضي لكل أسرة، مرة لكل طفل وشهر."""
    from datetime import timedelta
    from . import achievement as AC
    from . import permissions as P
    from .models import Center
    now = now or timezone.now()
    local = timezone.localtime(now)
    if local.day != 1:
        return 0
    m = (local.date() - timedelta(days=1)).replace(day=1)
    n = 0
    for center in Center.objects.filter(is_active=True):
        if not P.has_feature(center, "parent_portal") or local.hour < center.daily_hour \
                or not once("achievement_run", f"{center.pk}:{m:%Y-%m}"):
            continue
        for child in center.children.filter(is_active=True, parents__isnull=False).distinct():
            card = AC.build(child, m)
            if card["empty"] or not once("achievement", f"{child.pk}:{m:%Y-%m}"):
                continue
            ctx = {**child_vars(child), "الشهر": card["month_label"], "الإنجاز": card["headline"],
                   "رابط_البوابة": f"{settings.APP_URL}/parent/child/{child.pk}/achievement/?m={m:%Y-%m}"}
            n += _email(center, "achievement_parent", parent_recipients(child), ctx)
    return n


def send_daily(now=None):
    """ملخص يومي لكل أخصائي له مواعيد اليوم وبريد، بعد ساعة المركز المحددة. مرة واحدة في اليوم."""
    from collections import defaultdict
    from .models import Appointment, Center
    now = now or timezone.now()
    local = timezone.localtime(now)
    today = local.date()
    sent = 0
    for center in Center.objects.filter(is_active=True):
        if not _feature(center) or local.hour < center.daily_hour:
            continue
        by_th = defaultdict(list)
        for a in (Appointment.objects.filter(child__center=center, date=today, status="scheduled", therapist__isnull=False)
                  .select_related("child", "therapist", "service", "package__service").order_by("time")):
            by_th[a.therapist].append(a)
        for th, items in by_th.items():
            if not th.email or not th.is_active or not once("daily", f"{th.pk}:{today}"):
                continue
            ctx = {"الأخصائي": th.name, "المركز": center.name, "التاريخ": f"{today.day}/{today.month}", "اليوم": DAYS[today.weekday()],
                   "العدد": count_label(len(items)), "المواعيد": "\n".join(appt_line(a, with_child=True) for a in items),
                   "رابط_الجدول": f"{settings.APP_URL}/schedule/?view=day&d={today:%Y-%m-%d}&t={th.pk}"}
            sent += _email(center, "daily_staff", [(th.email, {})], ctx)
    return sent


# المعاينة ------------------------------------------------------------------

SAMPLE = {"الطفل": "ريم", "المركز": "المركز", "ولي_الأمر": "أم ريم", "رابط_البوابة": f"{settings.APP_URL}/parent/",
          "التاريخ": "21/12", "اليوم": "الأحد", "الوقت": "09:00 إلى 10:00", "الخدمة": "تحليل السلوك التطبيقي",
          "الأخصائي": "أ. سارة", "الموعد_السابق": "الأحد 14/12 الساعة 16:00", "العدد": "3 مواعيد", "المتبقي": "جلستان",
          "المواعيد": "• الأحد 21/12 · 09:00 إلى 10:00 · تحليل السلوك التطبيقي مع أ. سارة\n• الثلاثاء 23/12 · 09:00 إلى 10:00 · تحليل السلوك التطبيقي مع أ. سارة\n• الأحد 28/12 · 11:00 إلى 11:45 · علاج النطق مع أ. محمد",
          "المواعيد_مختصرة": "الأحد 21/12 09:00، الثلاثاء 23/12 09:00", "رابط_الجدول": f"{settings.APP_URL}/schedule/",
          "الأهداف": "• يطلب ما يريد بكلمة: 80% بدون مساعدة ↑\n• يتبع تعليمة من خطوتين: 60% بدون مساعدة",
          "الإنجاز": "🎉 حقق ريم معيار الإتقان في: يطلب ما يريد بكلمة",
          "نشاط_البيت": "اطلبوا منها اختيار الفاكهة بالكلمة قبل إعطائها لها",
          "التحدي": "تطلب الماء بكلمة «ماء» في كل وجبة", "الطريقة": "ضعوا الكوب قريباً، وانتظروا 5 ثوانٍ لتطلب، وامدحوها فوراً.",
          "الأيام": 5, "الشهر": "ديسمبر 2026"}


# فريق الحالة ------------------------------------------------------------------

def _case_on(center):
    from . import caseteam as CT
    return CT.enabled(center)


def case_lead_assigned(lead, handover=False):
    from . import caseteam as CT
    child = lead.child
    _app(child.center, "case_lead_staff", [lead.user],
         {"الطفل": first_name(child), "التخصص": lead.get_discipline_display(), "الملخص": CT.summary(child)},
         f"/children/{child.pk}/?tab=info#case-team")


def case_handover_pending(h):
    from . import caseteam as CT
    users = [u for u in CT.approvers(h.child.center) if u.pk != getattr(h.requested_by, "pk", None)]
    _app(h.child.center, "case_handover_staff", users,
         {"الطفل": first_name(h.child), "النوع": h.get_kind_display(), "إلى": h.to_user.name, "التخصص": h.get_discipline_display()},
         f"/children/{h.child.pk}/?tab=info#case-team")


def case_cover_started(h):
    period = f"من {h.start:%Y-%m-%d} إلى {h.end:%Y-%m-%d}" if h.start and h.end else ""
    _app(h.child.center, "case_cover_staff", [h.to_user],
         {"الطفل": first_name(h.child), "التخصص": h.get_discipline_display(), "الفترة": period},
         f"/children/{h.child.pk}/?tab=info#case-team")


def send_case(now=None):
    """مرة يومياً بعد ساعة المركز: التقارير المستحقة قريباً (للمسؤول أو البديل والمشرفين)، واقتراح إضافة البدلاء."""
    from . import caseteam as CT
    from . import permissions as P
    from .models import Center
    now = now or timezone.now()
    local = timezone.localtime(now)
    today = local.date()
    n = 0
    for center in Center.objects.filter(is_active=True):
        if not _case_on(center) or local.hour < center.daily_hour or not once("case_run", f"{center.pk}:{today}"):
            continue
        if P.has_feature(center, "reports"):
            for x in CT.reports_due(center, today):
                if once("report_due", f"{x['child'].pk}:{x['kind']}:{x['due']}"):
                    label = "التقييم الأولي" if x["kind"] == "initial" else "تقرير التقدم"
                    n += _app(center, "report_due_staff", CT.case_recipients(x["child"], today),
                              {"الطفل": first_name(x["child"]), "التقرير": label, "التاريخ": f"{x['due']:%Y-%m-%d}"},
                              f"/children/{x['child'].pk}/?tab=reports")
        for child in center.children.filter(is_active=True, transferred_at__isnull=True, appointments__date__gte=today.replace(day=1)).distinct():
            for s in CT.suggestions(child, today):
                if once("member_suggest", f"{child.pk}:{s['user'].pk}:{today:%Y-%m}"):
                    n += _app(center, "member_suggest_staff", CT.approvers(center),
                              {"الطفل": first_name(child), "الأخصائي": s["user"].name, "العدد": count_label(s["n"])},
                              f"/children/{child.pk}/?tab=info#case-team")
    return n
