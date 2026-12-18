"""رسائل بريد المنصة: نص عادي + نسخة HTML بتصميم أبعاد، من اليمين لليسار إذا كان النص عربياً."""
import re
from email.utils import parseaddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

URL_RE = re.compile(r"https?://\S+")
ARABIC_RE = re.compile(r"[؀-ۿ]")


def sender():
    """«أبعاد <info@...>» إذا لم يكن للعنوان اسم ظاهر."""
    name, addr = parseaddr(settings.DEFAULT_FROM_EMAIL)
    # بدون ترميز: Django يرمّز الترويسة عند SMTP، وواجهة Brevo تأخذ الاسم كما هو
    return settings.DEFAULT_FROM_EMAIL if name else f"أبعاد <{addr}>"


def render_html(subject, text, button=None, center=None, stars=None):
    links = URL_RE.findall(text)
    link = links[-1] if links else None
    body = text.replace(link, "").rstrip() if link else text
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    if len(paragraphs) == 1:  # رسائل قصيرة بأسطر متتالية: كل سطر فقرة
        paragraphs = [ln.strip() for ln in paragraphs[0].split("\n") if ln.strip()]
    greeting = paragraphs.pop(0) if paragraphs and paragraphs[0].startswith("مرحب") else ""
    rtl = bool(ARABIC_RE.search(text))
    return render_to_string("core/email/message.html", {
        "subject": subject, "greeting": greeting.rstrip("،,"), "paragraphs": paragraphs, "link": link,
        "button": button or ("فتح الرابط" if rtl else "Open link"), "center": center,
        "app_url": settings.APP_URL, "app_host": settings.APP_URL.split("://")[-1],
        "stars": stars or [], "dir": "rtl" if rtl else "ltr", "align": "right" if rtl else "left", "lang": "ar" if rtl else "en",
    })


def send(subject, text, to, button=None, center=None, stars=None):
    """stars: [(1، رابط)، … (5، رابط)] تظهر نجوماً قابلة للضغط فوق الزر (لطلب التقييم)."""
    msg = EmailMultiAlternatives(subject, text, sender(), to if isinstance(to, (list, tuple)) else [to])
    msg.attach_alternative(render_html(subject, text, button, center, stars), "text/html")
    return msg.send()
