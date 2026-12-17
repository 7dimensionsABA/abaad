"""ملف تقويم (iCalendar) لمواعيد الطفل، لتطبيق التقويم في جوال ولي الأمر.

لا يحمل إلا الحد الأدنى: الخدمة واسم الطفل الأول واسم المركز والوقت. لا رقم ملف ولا تشخيص ولا اسم كامل.
"""
from datetime import datetime, timedelta, timezone as dt_tz

from django.utils import timezone

from . import scheduling as SC

ALARM = "-P1D"  # تذكير قبل الموعد بيوم


def _esc(s):
    return (str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r", "").replace("\n", "\\n"))


def _fold(line):
    """أسطر iCalendar لا تتجاوز 75 بايت؛ يُكمل الباقي بسطر يبدأ بمسافة."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > 73:
            out.append(cur.decode("utf-8"))
            cur = b" "
        cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n".join(out)


def _utc(d, t):
    return timezone.make_aware(datetime.combine(d, t)).astimezone(dt_tz.utc).strftime("%Y%m%dT%H%M%SZ")


def build(child, appts, host):
    first = (child.name or "").split()[0] if child.name else ""
    center = child.center.name if child.center_id else ""
    now = datetime.now(dt_tz.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Abaad//Appointments//AR", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_esc(f'مواعيد {first} — {center}')}", "X-WR-TIMEZONE:Asia/Riyadh",
             "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H"]
    for a in appts:
        sv = SC.service_of(a)
        title = f"{sv.name if sv else 'جلسة'} — {first}"
        lines += ["BEGIN:VEVENT", f"UID:abaad-appt-{a.pk}@{host}", f"DTSTAMP:{now}", f"SUMMARY:{_esc(title)}",
                  f"LOCATION:{_esc(center)}"]
        if a.time:
            end = SC.to_time(SC.mins(a.time) + SC.duration(a))
            lines += [f"DTSTART:{_utc(a.date, a.time)}", f"DTEND:{_utc(a.date, end)}"]
        else:
            lines += [f"DTSTART;VALUE=DATE:{a.date:%Y%m%d}", f"DTEND;VALUE=DATE:{a.date + timedelta(days=1):%Y%m%d}"]
        desc = [f"مع {a.therapist.name}" if a.therapist_id else "", "للاعتذار عن الموعد ادخلوا بوابة أبعاد."]
        lines.append(f"DESCRIPTION:{_esc(chr(10).join(x for x in desc if x))}")
        if a.status == "absent":
            lines.append("STATUS:CANCELLED")
        else:
            lines += ["STATUS:CONFIRMED", "BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:{ALARM}",
                      f"DESCRIPTION:{_esc('تذكير: ' + title)}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def feed_appts(child):
    """المواعيد القادمة (والمعتذَر عنها لتُلغى من التقويم) وآخر 14 يوماً."""
    since = timezone.localdate() - timedelta(days=14)
    return list(child.appointments.filter(date__gte=since).select_related("therapist", "service", "package__service")
                .order_by("date", "time")[:200])
