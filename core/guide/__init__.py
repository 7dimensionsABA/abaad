"""دليل الاستخدام داخل أبعاد.

المحتوى ملفات نصية بجانب هذا الملف، ويتحدث مع الكود في نفس طلب الدمج:

- ``articles/*.md``: مقالات الدليل. أول الملف بيانات بين سطرين ``---``:
    title:   عنوان المقالة
    roles:   therapist, supervisor, center_admin, parent  (أو all)
    section: القسم الذي تظهر تحته
    order:   ترتيبها داخل القسم (رقم)
    feature: ميزة الباقة التي تحتاجها (اختياري؛ تختفي المقالة إن لم تكن في باقة المركز)
    pages:   أسماء الصفحات (url name) التي تفتح هذه المقالة من زر «شرح هذه الصفحة».
             لتبويب في ملف الطفل: child#skills
    summary: سطر يظهر تحت العنوان في الفهرس
  ثم النص. داخل النص يمكن تخصيص فقرة لدور معين:
    :::role supervisor, center_admin
    نص يظهر لهذه الأدوار فقط
    :::

- ``CHANGELOG.md``: «ما الجديد». كل إضافة تبدأ بسطر ``## YYYY-MM-DD · العنوان``
  ثم أسطر اختيارية ``roles:`` و``feature:`` و``article:`` ثم الوصف.

الفحص ``GuideCoverageTests`` في core/tests.py يفشل إذا أُضيفت صفحة أو تبويب بلا شرح في الدليل.
"""
import datetime
import functools
import html
import re
from pathlib import Path

from django.urls import NoReverseMatch, reverse
from django.utils.safestring import mark_safe

BASE = Path(__file__).resolve().parent
ARTICLES_DIR = BASE / "articles"
CHANGELOG = BASE / "CHANGELOG.md"

ROLES = [("therapist", "الأخصائي"), ("supervisor", "المشرف"), ("center_admin", "مدير المركز"), ("parent", "ولي الأمر")]
ROLE_KEYS = [k for k, _ in ROLES]
ROLE_LABEL = dict(ROLES)

# أقسام الفهرس بترتيبها؛ أي قسم غير مذكور هنا يظهر بعدها
SECTIONS = ["البداية", "الأطفال وملفاتهم", "الخطط والجلسات", "السلوك", "الأسرة والتقارير", "أدوات المشرف", "إدارة الأداء",
            "الحضور والمواعيد", "الشبكة المهنية", "إدارة المركز", "بوابة ولي الأمر", "الحساب والأمان"]

# إظهار «ما الجديد» للمستخدمين (الشارة، الشريط، الصفحة). مخفي في فترة التدشين حتى NEWS_FROM، ثم يظهر تلقائياً
# بالإضافات المسجّلة من ذلك التاريخ فقط (ميزات التدشين تُعرض كميزات أساسية لا كجديد).
# استمر في تسجيل الإضافات في CHANGELOG.md. SHOW_NEWS = True يُظهره فوراً بكل الإضافات.
SHOW_NEWS = False
NEWS_FROM = datetime.date(2027, 1, 19)


def _today():
    return datetime.date.today()


def news_on():
    return SHOW_NEWS or _today() >= NEWS_FROM

# صفحات لا تحتاج شرحاً في الدليل (إدارة المنصة، الاستبيان، والدليل نفسه).
# أي صفحة أخرى جديدة بلا مقالة تُفشل الفحص GuideCoverageTests.
NOT_DOCUMENTED_PREFIXES = ("platform", "help", "survey", "referral_lead")

# من يستطيع عرض الدليل بعين أي دور (مدير المركز يرسل دليل ولي الأمر مثلاً)
VIEWABLE = {
    "platform": ROLE_KEYS,
    "center_admin": ROLE_KEYS,
    "supervisor": ["supervisor", "therapist", "parent"],
    "therapist": ["therapist", "parent"],
    "parent": ["parent"],
}


class GuideError(ValueError):
    pass


# ------------------------------------------------------------------ القراءة
def _split_front(text, name):
    if not text.startswith("---"):
        raise GuideError(f"{name}: يجب أن يبدأ الملف ببيانات بين سطرين ---")
    try:
        _, head, body = text.split("---", 2)
    except ValueError:
        raise GuideError(f"{name}: لم يُغلق قسم البيانات بسطر ---")
    meta = {}
    for line in head.strip().splitlines():
        if not line.strip():
            continue
        if ":" not in line:
            raise GuideError(f"{name}: سطر غير مفهوم في البيانات: {line!r}")
        k, v = line.split(":", 1)
        meta[k.strip()] = v.strip()
    return meta, body.strip()


def _roles(value, name):
    value = (value or "").strip()
    if value == "all":
        return list(ROLE_KEYS)
    roles = [r.strip() for r in value.split(",") if r.strip()]
    bad = [r for r in roles if r not in ROLE_KEYS]
    if bad or not roles:
        raise GuideError(f"{name}: أدوار غير معروفة {bad or value!r}. المتاح: {', '.join(ROLE_KEYS)} أو all")
    return roles


def _list(value):
    return [x.strip() for x in (value or "").split(",") if x.strip()]


@functools.lru_cache(maxsize=1)
def articles():
    out = {}
    for path in sorted(ARTICLES_DIR.glob("*.md")):
        slug = path.stem
        meta, body = _split_front(path.read_text(encoding="utf-8"), path.name)
        if not meta.get("title"):
            raise GuideError(f"{path.name}: العنوان title مطلوب")
        out[slug] = {
            "slug": slug,
            "title": meta["title"],
            "roles": _roles(meta.get("roles"), path.name),
            "section": meta.get("section") or "أخرى",
            "order": int(meta.get("order") or 100),
            "feature": meta.get("feature") or "",
            "pages": _list(meta.get("pages")),
            "summary": meta.get("summary", ""),
            "body": body,
        }
    return out


_HEAD = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s*[·\-|]\s*(.+?)\s*$")


@functools.lru_cache(maxsize=1)
def changes():
    """إضافات «ما الجديد» من الأحدث للأقدم."""
    items, cur = [], None
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        m = _HEAD.match(line)
        if m:
            cur = {"date": datetime.date.fromisoformat(m.group(1)), "title": m.group(2), "roles": list(ROLE_KEYS),
                   "feature": "", "article": "", "lines": []}
            items.append(cur)
            continue
        if cur is None:
            continue
        if not line.strip() and not cur["lines"]:
            continue
        meta = re.match(r"^(roles|feature|article):\s*(.*)$", line.strip())
        if meta and not cur["lines"]:
            k, v = meta.groups()
            cur[k] = _roles(v, f"CHANGELOG «{cur['title']}»") if k == "roles" else v.strip()
        else:
            cur["lines"].append(line)
    for c in items:
        c["body"] = "\n".join(c.pop("lines")).strip()
    items.sort(key=lambda c: c["date"], reverse=True)
    return items


def reload():
    articles.cache_clear()
    changes.cache_clear()


# ------------------------------------------------------------------ التصفية حسب الدور والباقة
def guide_role(user):
    """دور المستخدم كما يراه الدليل. مدير المنصة يرى الدليل بعين مدير المركز افتراضياً."""
    if user.is_platform:
        return "center_admin"
    return user.role if user.role in ROLE_KEYS else "therapist"


def viewable_roles(user):
    return VIEWABLE["platform" if user.is_platform else user.role] if (user.is_platform or user.role in VIEWABLE) else ["therapist"]


def _feature_ok(feature, center):
    if not feature:
        return True
    if center is None:  # مدير المنصة خارج المراكز يرى كل شيء
        return True
    from core import permissions as P
    return P.has_feature(center, feature)


def for_role(role, center):
    return [a for a in articles().values() if role in a["roles"] and _feature_ok(a["feature"], center)]


def grouped(role, center):
    by = {}
    for a in for_role(role, center):
        by.setdefault(a["section"], []).append(a)
    order = SECTIONS + sorted(s for s in by if s not in SECTIONS)
    return [(s, sorted(by[s], key=lambda a: (a["order"], a["title"]))) for s in order if s in by]


def changes_for(role, center):
    return [c for c in changes() if role in c["roles"] and _feature_ok(c["feature"], center)
            and (SHOW_NEWS or c["date"] >= NEWS_FROM)]


def seen_since(user):
    if user.guide_seen:
        return user.guide_seen
    joined = user.date_joined
    return joined.date() if joined else datetime.date.today()


def unseen(user, center):
    """الإضافات الجديدة على المستخدم منذ آخر زيارة لـ«ما الجديد». الحساب الجديد لا يُغرق بالقديم."""
    since = seen_since(user)
    return [c for c in changes_for(guide_role(user), center) if c["date"] > since]


def article_for_page(url_name, tab, role, center):
    """المقالة التي يفتحها زر «شرح هذه الصفحة»."""
    keys = ([f"{url_name}#{tab}"] if tab else []) + [url_name]
    pool = for_role(role, center)
    for key in keys:
        for a in pool:
            if key in a["pages"]:
                return a
    return None


# ------------------------------------------------------------------ عرض النص
_INLINE = [
    (re.compile(r"\*\*(.+?)\*\*"), r"<b>\1</b>"),
    (re.compile(r"`(.+?)`"), r"<code>\1</code>"),
]
_LINK = re.compile(r"\[([^\]]+)\]\((help|page):([a-z0-9_\-#]+)\)")


def _link(m):
    text, kind, target = m.groups()
    if kind == "help":
        slug, _, anchor = target.partition("#")
        return f'<a href="{reverse("help_article", args=[slug])}{"#" + anchor if anchor else ""}">{text}</a>'
    name, _, tab = target.partition("#")
    try:
        url = reverse(name)
    except NoReverseMatch:  # صفحة تحتاج رقماً (مثل ملف طفل): نص بلا رابط
        return f"<b>{text}</b>"
    return f'<a href="{url}{"?tab=" + tab if tab else ""}">{text}</a>'


def _inline(s):
    s = html.escape(s, quote=False)
    for rx, rep in _INLINE:
        s = rx.sub(rep, s)
    return _LINK.sub(_link, s)


def _visible(body, role):
    """يبقي فقرات :::role التي تخص هذا الدور (أو كل الأدوار إن كان role=None)."""
    out, keep = [], True
    for line in body.splitlines():
        st = line.strip()
        if st.startswith(":::role"):
            roles = _list(st[len(":::role"):])
            keep = role is None or role in roles
            continue
        if st == ":::":
            keep = True
            continue
        if keep:
            out.append(line)
    return "\n".join(out)


def render(body, role=None):
    """Markdown مختصر وآمن: عناوين ##/###، فقرات، قوائم - و1.، ملاحظة > ، **غامق**، روابط help: وpage:."""
    lines = _visible(body, role).splitlines()
    out, para, lst, tip = [], [], None, []
    heads = []

    def flush():
        nonlocal para, lst, tip
        if para:
            out.append(f"<p>{_inline(' '.join(para))}</p>")
            para = []
        if lst:
            tag, items = lst
            lis = []
            for text, sub in items:
                inner = ("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in sub) + "</ul>") if sub else ""
                lis.append(f"<li>{_inline(text)}{inner}</li>")
            out.append(f"<{tag}>" + "".join(lis) + f"</{tag}>")
            lst = None
        if tip:
            out.append(f'<div class="gtip">{_inline(" ".join(tip))}</div>')
            tip = []

    for raw in lines:
        line = raw.rstrip()
        st = line.strip()
        if not st:
            flush()
            continue
        h = re.match(r"^(#{2,3})\s+(.+)$", st)
        if h:
            flush()
            level = len(h.group(1))
            anchor = f"s{len(heads) + 1}"
            heads.append((level, h.group(2), anchor))
            out.append(f'<h{level + 1} id="{anchor}">{_inline(h.group(2))}</h{level + 1}>')
            continue
        if st.startswith(">"):
            if para or lst:
                flush()
            tip.append(st.lstrip("> ").strip())
            continue
        b = re.match(r"^[-•]\s+(.+)$", st)
        n = re.match(r"^\d+[.)]\s+(.+)$", st)
        nested = raw.startswith(("  ", "\t"))
        if b and nested and lst:  # قائمة فرعية تحت البند السابق
            lst[1][-1][1].append(b.group(1))
            continue
        if b or n:
            tag = "ul" if b else "ol"
            if para or tip or (lst and lst[0] != tag):
                flush()
            if lst is None:
                lst = (tag, [])
            lst[1].append([(b or n).group(1), []])
            continue
        if lst and nested:  # تكملة بند القائمة
            item = lst[1][-1]
            if item[1]:
                item[1][-1] += " " + st
            else:
                item[0] += " " + st
            continue
        if lst or tip:
            flush()
        para.append(st)
    flush()
    return mark_safe("\n".join(out))


def plain(body, role=None):
    """نص بلا تنسيق للبحث."""
    t = _visible(body, role)
    t = _LINK.sub(lambda m: m.group(1), t)
    return re.sub(r"[#>*`\-]", " ", t)
