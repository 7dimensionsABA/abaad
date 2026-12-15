"""إرسال البريد عبر واجهة Brevo على HTTPS، لمن تمنع استضافته منافذ SMTP."""
import json
import logging
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger("core")
API = "https://api.brevo.com/v3/smtp/email"


def _addr(value):
    name, email = parseaddr(value)
    d = {"email": email}
    if name:
        d["name"] = name
    return d


class BrevoBackend(BaseEmailBackend):
    def send_messages(self, messages):
        sent = 0
        for m in messages:
            payload = {"sender": _addr(m.from_email or settings.DEFAULT_FROM_EMAIL),
                       "to": [_addr(a) for a in m.to], "subject": m.subject, "textContent": m.body}
            if m.cc:
                payload["cc"] = [_addr(a) for a in m.cc]
            if m.bcc:
                payload["bcc"] = [_addr(a) for a in m.bcc]
            if m.reply_to:
                payload["replyTo"] = _addr(m.reply_to[0])
            for content, mimetype in getattr(m, "alternatives", []) or []:
                if mimetype == "text/html":
                    payload["htmlContent"] = content
            req = urllib.request.Request(API, data=json.dumps(payload).encode(), method="POST", headers={
                "api-key": settings.BREVO_API_KEY, "content-type": "application/json", "accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=getattr(settings, "EMAIL_TIMEOUT", 20)) as r:
                    if 200 <= r.status < 300:
                        sent += 1
            except Exception as e:  # noqa: BLE001
                body = getattr(e, "read", lambda: b"")()[:300]
                log.error("brevo send failed: %s %s", e, body)
                if not self.fail_silently:
                    raise
        return sent
