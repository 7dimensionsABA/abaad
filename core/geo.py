"""الدول ومفاتيحها ومدنها لتسجيل المراكز، وتوحيد أرقام الجوال بصيغة دولية (+966…)."""
import re
from collections import OrderedDict

COUNTRIES = OrderedDict([
    ("SA", {"name": "السعودية", "dial": "966", "cities": [
        "الرياض", "جدة", "مكة المكرمة", "المدينة المنورة", "الدمام", "الخبر", "الظهران", "الأحساء", "القطيف", "الجبيل",
        "حفر الباطن", "الطائف", "تبوك", "بريدة", "عنيزة", "الرس", "حائل", "أبها", "خميس مشيط", "جازان", "نجران",
        "الباحة", "سكاكا", "عرعر", "القريات", "ينبع", "رابغ", "الخرج", "المجمعة", "الدوادمي", "القنفذة", "بيشة",
        "صبيا", "الزلفي", "شقراء", "وادي الدواسر", "العلا", "الوجه", "محايل عسير", "النماص"]}),
    ("AE", {"name": "الإمارات", "dial": "971", "cities": [
        "أبوظبي", "دبي", "الشارقة", "عجمان", "أم القيوين", "رأس الخيمة", "الفجيرة", "العين", "خورفكان", "دبا الفجيرة"]}),
    ("KW", {"name": "الكويت", "dial": "965", "cities": [
        "مدينة الكويت", "حولي", "الفروانية", "الجهراء", "الأحمدي", "مبارك الكبير", "السالمية"]}),
    ("QA", {"name": "قطر", "dial": "974", "cities": ["الدوحة", "الريان", "الوكرة", "الخور", "أم صلال", "الشمال", "الشحانية"]}),
    ("BH", {"name": "البحرين", "dial": "973", "cities": ["المنامة", "المحرق", "الرفاع", "مدينة عيسى", "مدينة حمد", "سترة", "البديع"]}),
    ("OM", {"name": "عُمان", "dial": "968", "cities": [
        "مسقط", "صلالة", "صحار", "نزوى", "صور", "البريمي", "عبري", "الرستاق", "إبراء", "السيب"]}),
    ("JO", {"name": "الأردن", "dial": "962", "cities": ["عمّان", "إربد", "الزرقاء", "العقبة", "السلط", "مادبا", "جرش", "الكرك", "المفرق"]}),
    ("EG", {"name": "مصر", "dial": "20", "cities": [
        "القاهرة", "الجيزة", "الإسكندرية", "المنصورة", "طنطا", "الزقازيق", "أسيوط", "سوهاج", "الأقصر", "أسوان",
        "بورسعيد", "الإسماعيلية", "السويس", "المنيا", "بني سويف", "الفيوم", "دمياط", "الغردقة"]}),
    ("IQ", {"name": "العراق", "dial": "964", "cities": ["بغداد", "البصرة", "الموصل", "أربيل", "النجف", "كربلاء", "السليمانية", "كركوك"]}),
    ("LB", {"name": "لبنان", "dial": "961", "cities": ["بيروت", "طرابلس", "صيدا", "صور", "زحلة", "جونيه"]}),
    ("SY", {"name": "سوريا", "dial": "963", "cities": ["دمشق", "حلب", "حمص", "اللاذقية", "حماة", "طرطوس"]}),
    ("PS", {"name": "فلسطين", "dial": "970", "cities": ["القدس", "رام الله", "غزة", "نابلس", "الخليل", "بيت لحم", "جنين"]}),
    ("YE", {"name": "اليمن", "dial": "967", "cities": ["صنعاء", "عدن", "تعز", "الحديدة", "المكلا", "إب"]}),
    ("SD", {"name": "السودان", "dial": "249", "cities": ["الخرطوم", "أم درمان", "بورتسودان", "كسلا", "مدني"]}),
    ("LY", {"name": "ليبيا", "dial": "218", "cities": ["طرابلس", "بنغازي", "مصراتة", "سبها", "الزاوية"]}),
    ("TN", {"name": "تونس", "dial": "216", "cities": ["تونس", "صفاقس", "سوسة", "القيروان", "بنزرت", "نابل"]}),
    ("DZ", {"name": "الجزائر", "dial": "213", "cities": ["الجزائر", "وهران", "قسنطينة", "عنابة", "سطيف", "البليدة"]}),
    ("MA", {"name": "المغرب", "dial": "212", "cities": ["الرباط", "الدار البيضاء", "مراكش", "فاس", "طنجة", "أغادير", "مكناس"]}),
])
DEFAULT = "SA"
OTHER = "__other"


def country(code):
    return COUNTRIES.get(code or DEFAULT) or COUNTRIES[DEFAULT]


def dial(code):
    return country(code)["dial"]


def country_choices():
    return [(k, f"{v['name']} (+{v['dial']})") for k, v in COUNTRIES.items()]


def city_choices(code, current=""):
    cities = country(code)["cities"]
    ch = [("", "— اختر المدينة —")] + [(c, c) for c in cities]
    if current and current not in cities:
        ch.append((current, current))
    ch.append((OTHER, "مدينة أخرى…"))
    return ch


def _one(num, d):
    s = re.sub(r"[^\d+]", "", num.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")))
    if not s:
        return ""
    if s.startswith("+"):
        s = s[1:]
    elif s.startswith("00"):
        s = s[2:]
    elif s.startswith(d) and len(s) > len(d) + 6:
        pass
    else:
        s = d + s.lstrip("0")
    s = s.replace("+", "")
    if not (8 <= len(s) <= 15):
        raise ValueError(num)
    if s.startswith(d) and s[len(d):len(d) + 1] == "0":  # +966 05… ← +966 5…
        s = d + s[len(d):].lstrip("0")
    return "+" + s


def normalize(value, code=None, multi=False):
    """يحوّل الرقم إلى صيغة دولية: 0501234567 أو 501234567 أو 00966… ← +966501234567."""
    value = (value or "").strip()
    if not value:
        return ""
    d = dial(code)
    if multi:
        parts = [p for p in re.split(r"\s*[,،/؛;|·]\s*|\s{2,}", value) if p.strip()]
        return " · ".join(_one(p, d) for p in parts)
    return _one(value, d)


def local_part(value, code=None):
    """للعرض داخل الحقل: يحذف مفتاح الدولة إن طابق دولة المركز."""
    v = (value or "").strip()
    d = "+" + dial(code)
    return v[len(d):] if v.startswith(d) else v


def same_phone(a, b, code=None):
    try:
        return bool(a and b) and normalize(a, code) == normalize(b, code)
    except ValueError:
        return False


def js_data():
    return {k: {"dial": v["dial"], "cities": v["cities"]} for k, v in COUNTRIES.items()}
