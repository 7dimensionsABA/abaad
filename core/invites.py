"""دعوات أولياء الأمور: تطبيع الأرقام، رموز الدعوة، ونص الرسالة والموافقة."""
import hashlib
import re
import secrets
from urllib.parse import quote

INVITE_HOURS = 72
MAX_ATTEMPTS = 5

CONSENT_VERSION = "1"
# مسودة — تُراجع من المستشار القانوني للمنشأة قبل الاستخدام مع بيانات حقيقية
CONSENT_TEXT = (
    "أوافق على أن يجمع المركز بيانات طفلي المتعلقة بالتقييم والجلسات والسلوك والخطط والتقارير، "
    "ويحفظها في منصة «أبعاد» لغرض تقديم الخدمة ومتابعة التقدم فقط. "
    "يطّلع على البيانات فريق المركز المسؤول عن طفلي، وأطّلع أنا على التقارير المعتمدة. "
    "لا تُشارك البيانات مع جهة أخرى دون موافقتي، ويمكنني سحب موافقتي بالتواصل مع المركز."
)


def normalize_phone(raw):
    """يحوّل الرقم إلى صيغة دولية بالأرقام فقط، مثل 9665XXXXXXXX. يعيد "" إذا لم يكن رقماً صالحاً."""
    if not raw:
        return ""
    s = str(raw).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    d = re.sub(r"\D", "", s)
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("05") and len(d) == 10:
        d = "966" + d[1:]
    elif d.startswith("5") and len(d) == 9:
        d = "966" + d
    return d if 8 <= len(d) <= 15 else ""


def new_token():
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw):
    return hashlib.sha256(str(raw).encode()).hexdigest()


def message(invite, link):
    first = invite.child.name.split()[0] if invite.child.name else ""
    return (f"مرحباً {invite.name}،\n"
            f"يدعوك {invite.center.name} لمتابعة تقدم {first} على منصة أبعاد.\n"
            f"فعّل حسابك من هذا الرابط (صالح {INVITE_HOURS} ساعة):\n{link}")


def whatsapp_url(phone, text):
    return f"https://wa.me/{phone}?text={quote(text)}"


def mailto_url(email, subject, text):
    return f"mailto:{email}?subject={quote(subject)}&body={quote(text)}"
