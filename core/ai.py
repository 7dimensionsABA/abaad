"""المساعد الذكي: يحسّن صياغة المسودات ويقترح أهدافاً. القرار والاعتماد يبقيان للأخصائي دائماً.

الخصوصية: لا يُرسل اسم الطفل ولا أي معرّف (يُستبدل الاسم برمز {{الطفل}} ثم يُعاد محلياً)، ولا بيانات الأسرة.
يعمل فقط إذا وُجد مفتاح ANTHROPIC_API_KEY في الخادم وفعّل مدير المركز المساعد من الإعدادات.
"""
import json
import re
import urllib.error
import urllib.request

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

API_URL = "https://api.anthropic.com/v1/messages"
DAILY_LIMIT = 300  # لكل مركز يومياً
TOKEN = "{{الطفل}}"


class AIError(Exception):
    pass


def available():
    return bool(getattr(settings, "ANTHROPIC_API_KEY", ""))


def enabled(center):
    return available() and bool(center and center.ai_enabled)


def _names(child):
    full = (child.name or "").strip()
    parts = [full] + [p for p in full.split() if len(p) > 1]
    return sorted(set(p for p in parts if p), key=len, reverse=True)


def mask(text, child):
    for n in _names(child):
        text = re.sub(rf"(?<!\w){re.escape(n)}(?!\w)", TOKEN, text)
    return text


def unmask(text, child):
    first = (child.name or "الطفل").split()[0]
    return text.replace(TOKEN, first)


def _call(system, user, max_tokens=2000):
    body = json.dumps({"model": settings.AI_MODEL, "max_tokens": max_tokens, "system": system,
                       "messages": [{"role": "user", "content": user}]}).encode()
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "content-type": "application/json", "x-api-key": settings.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=50) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise AIError(f"خطأ من خدمة المساعد ({e.code})") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise AIError("تعذر الوصول لخدمة المساعد، حاول بعد قليل") from e
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()


def _quota(center):
    key = f"ai:{center.pk}:{timezone.localdate()}"
    n = cache.get(key, 0)
    if n >= DAILY_LIMIT:
        raise AIError("بلغ المركز الحد اليومي لاستخدام المساعد، يتجدد غداً")
    cache.set(key, n + 1, 60 * 60 * 26)


BASE = ("أنت مساعد كتابة سريرية لأخصائيي تحليل السلوك التطبيقي والتخاطب والعلاج الوظيفي في مركز تأهيل سعودي. "
        "تكتب بالعربية الفصحى المهنية الواضحة. يُشار إلى الطفل دائماً بالرمز {{الطفل}} كما هو حرفياً، ولا تخترع له اسماً. "
        "قواعد صارمة: لا تضف أي معلومة أو رقم أو نتيجة أو تشخيص غير موجود في النص المعطى، واحتفظ بكل الأرقام والنسب والتواريخ كما هي حرفياً، "
        "ولا تحذف معلومة جوهرية. لا تكتب مقدمة ولا خاتمة عنك، وأعد النص النهائي فقط بدون Markdown أو نجوم.")

KINDS = {
    "session_note": ("ملاحظة جلسة", "أعد صياغة ملاحظة الجلسة التالية لتكون مترابطة ومختصرة ومهنية، بفقرات قصيرة: ما تم العمل عليه، الأداء، السلوك، التوصية للجلسة القادمة."),
    "monthly": ("تقرير شهري", "أعد صياغة التقرير الشهري التالي بلغة مهنية يفهمها ولي الأمر أيضاً، مع الحفاظ على عناوينه وترتيبه، وأبرز التقدم والتحديات والتوصيات بوضوح."),
    "initial": ("قسم من تقرير أولي", "أعد صياغة هذا القسم من التقرير الأولي بلغة مهنية متماسكة ومناسبة لتقرير رسمي يُسلَّم للأسرة والجهات."),
    "family": ("رسالة للأسرة", "أعد صياغة النص التالي برسالة دافئة وبسيطة لولي الأمر، بلا مصطلحات تخصصية، في 3 إلى 5 جمل."),
}


def polish(center, child, kind, text, label=""):
    if kind not in KINDS:
        raise AIError("نوع غير مدعوم")
    text = (text or "").strip()
    if len(text) < 15:
        raise AIError("النص قصير جداً، اكتب المسودة أو ولّدها من البيانات أولاً")
    if len(text) > 12000:
        raise AIError("النص طويل جداً على المساعد")
    _quota(center)
    name, task = KINDS[kind]
    head = f"{task}\n" + (f"عنوان القسم: {label}\n" if label else "")
    out = _call(BASE, f"{head}\nالنص ({name}):\n<<<\n{mask(text, child)}\n>>>")
    if not out:
        raise AIError("لم يرجع المساعد نصاً")
    return unmask(out, child)


def suggest_goals(center, child, skills, existing, age_months=None):
    """يقترح أهدافاً قابلة للقياس من مهارات لم يتقنها الطفل في آخر تقييم. يختار فقط من القائمة المعطاة."""
    if not skills:
        raise AIError("لا توجد مهارات غير متقنة في آخر تقييم لاقتراح أهداف منها")
    _quota(center)
    lines = "\n".join(f"{s.pk} | {s.name} | {s.domain.name if s.domain_id else ''}" for s in skills[:60])
    have = "\n".join(f"- {t}" for t in existing[:40]) or "لا يوجد"
    age = f"عمر الطفل: {age_months // 12} سنة و{age_months % 12} شهر\n" if age_months is not None else ""
    system = BASE.replace("وأعد النص النهائي فقط بدون Markdown أو نجوم.", "") + (
        " أعد JSON فقط بالشكل: {\"goals\":[{\"skill\":رقم,\"title\":\"نص الهدف\",\"why\":\"سبب مختصر\"}]} بدون أي نص آخر.")
    user = (f"{age}المهارات التي لم يتقنها {TOKEN} في آخر تقييم (الرقم | المهارة | المجال):\n{lines}\n\n"
            f"الأهداف الحالية في خطته:\n{have}\n\n"
            "اقترح من 3 إلى 6 أهداف ذات أولوية، كل هدف من مهارة واحدة في القائمة (اذكر رقمها في skill)، "
            "ولا تكرر هدفاً موجوداً. صُغ كل هدف بصيغة سلوكية قابلة للقياس: أن + الطفل + السلوك + الظرف + المعيار "
            "(مثال: أن يسمي الطفل 10 صور لأدوات منزلية عند سؤاله «ما هذا؟» بنسبة 80% في 3 جلسات متتالية). "
            "رتّبها: المهارات الأساسية والأصغر عمراً أولاً. why جملة قصيرة.")
    raw = _call(system, user, max_tokens=1500)
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    ids = {s.pk: s for s in skills}
    out = []
    for g in data.get("goals", [])[:6]:
        try:
            sk = ids.get(int(g.get("skill")))
        except (TypeError, ValueError):
            sk = None
        title = str(g.get("title") or "").replace(TOKEN, "الطفل").strip()[:300]
        if sk and title:
            out.append({"skill": sk.pk, "skill_name": sk.name, "kind": sk.kind or "dtt", "title": title,
                        "why": str(g.get("why") or "")[:200]})
    if not out:
        raise AIError("لم يتمكن المساعد من اقتراح أهداف، حاول مرة أخرى")
    return out
