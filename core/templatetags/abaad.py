import json

from django import template

register = template.Library()


@register.filter
def tojson(v):
    return json.dumps(v, ensure_ascii=False, default=str)


@register.filter
def get(d, key):
    """{{ dict|get:key }}"""
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def months(n):
    """{{ 9|months }} → 9 أشهر"""
    from core.arabic import months as m
    return m(n)


@register.filter
def years(n):
    """{{ 5|years }} → 5 سنوات"""
    from core.arabic import years as y
    return y(n)


@register.filter
def site_label(url):
    """https://www.example.com/ → www.example.com"""
    import re as _re
    return _re.sub(r"^https?://", "", (url or "").strip()).rstrip("/")


@register.filter
def jsval(v):
    """قيمة JSON آمنة داخل <script>."""
    from django.utils.safestring import mark_safe
    s = json.dumps(v, ensure_ascii=False, default=str)
    return mark_safe(s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


@register.filter
def streak(n):
    from ..challenge import streak_label
    try:
        return streak_label(int(n))
    except (TypeError, ValueError):
        return ""


@register.filter
def first_word(s):
    return (s or "").split()[0] if (s or "").split() else ""


@register.filter
def stars(v):
    """4 ← ★★★★☆ (لعرض تقييم الأسرة)."""
    try:
        n = max(0, min(5, int(v)))
    except (TypeError, ValueError):
        return ""
    return "★" * n + "☆" * (5 - n)


@register.filter
def ar_count(n, forms):
    """العدد مع المعدود بالعربية: {{ n|ar_count:"تقييم واحد,تقييمين,تقييمات,تقييماً" }} ← 1 تقييم واحد، 2 تقييمين، 5 تقييمات، 12 تقييماً."""
    one, two, few, many = (forms.split(",") + ["", "", "", ""])[:4]
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    if n == 1:
        return one
    if n == 2:
        return two
    return f"{n} {few if 3 <= n % 100 <= 10 else many}"
