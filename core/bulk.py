"""الرفع الجماعي من Excel: قوالب جاهزة، قراءة الملف، والتحقق من كل صف قبل الاعتماد.

لا يُحفظ شيء عند الرفع. الصفوف الصالحة تُعرض للمراجعة، ولا تُنشأ الدعوات أو ملفات الأطفال إلا بعد الاعتماد.
"""
import csv
import io
import re
from datetime import date, datetime

from . import invites as I
from . import permissions as P
from .models import Branch, Child, StaffInvite, User

MAX_ROWS = 500
MAX_BYTES = 2 * 1024 * 1024

STAFF_COLS = [("name", "الاسم", True, "اسم الأخصائي كما يظهر في التقارير"),
              ("email", "البريد الإلكتروني", False, "تُرسل الدعوة عليه. يلزم البريد أو الجوال"),
              ("phone", "الجوال", False, "مثل 05XXXXXXXX. يُطلب من الأخصائي آخر 4 أرقام منه"),
              ("role", "الدور", False, "أخصائي أو مشرف (فارغ = أخصائي)"),
              ("branch", "الفرع", False, "اسم الفرع كما هو في البرنامج (باقة المؤسسات)")]

CHILD_COLS = [("name", "اسم الطفل", True, "الاسم الكامل"),
              ("code", "رقم الطفل", False, "رقم الملف في المركز، يمنع التكرار"),
              ("birth_date", "تاريخ الميلاد", False, "مثل 2019-05-30 أو 30/05/2019"),
              ("gender", "الجنس", False, "ذكر أو أنثى"),
              ("diagnosis", "التشخيص", False, ""),
              ("school", "المدرسة/الجهة", False, ""),
              ("guardian_name", "اسم ولي الأمر", False, ""),
              ("guardian_phone", "جوال ولي الأمر", False, "مثل 05XXXXXXXX. تُجهّز له دعوة لبوابة ولي الأمر"),
              ("relation", "صلة ولي الأمر", False, "الأب أو الأم أو ولي أمر آخر"),
              ("branch", "الفرع", False, "اسم الفرع (باقة المؤسسات)"),
              ("therapist", "الأخصائي", False, "اسم المستخدم أو البريد أو الاسم الظاهر للأخصائي المسؤول"),
              ("notes", "ملاحظات", False, "")]

ROLE_MAP = {"أخصائي": "therapist", "اخصائي": "therapist", "أخصائية": "therapist", "اخصائية": "therapist", "therapist": "therapist",
            "مشرف": "supervisor", "مشرفة": "supervisor", "supervisor": "supervisor"}
GENDER_MAP = {"ذكر": "m", "m": "m", "male": "m", "ولد": "m", "أنثى": "f", "انثى": "f", "f": "f", "female": "f", "بنت": "f"}
RELATION_MAP = {"الأب": "father", "الاب": "father", "أب": "father", "اب": "father", "father": "father",
                "الأم": "mother", "الام": "mother", "أم": "mother", "ام": "mother", "mother": "mother"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------- القوالب
def template_xlsx(cols, title, notes):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.sheet_view.rightToLeft = True
    ws.append([label + (" *" if req else "") for _, label, req, _ in cols])
    for i, (key, _, req, _) in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F7A6D" if req else "4B6B7A")
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[cell.column_letter].width = 24
        lists = {"role": '"أخصائي,مشرف"', "gender": '"ذكر,أنثى"', "relation": '"الأب,الأم,ولي أمر آخر"'}
        if key in lists:
            dv = DataValidation(type="list", formula1=lists[key], allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{cell.column_letter}2:{cell.column_letter}{MAX_ROWS + 1}")
        if key in ("phone", "guardian_phone", "code", "birth_date"):
            for r in range(2, MAX_ROWS + 2):
                ws.cell(row=r, column=i).number_format = "@"
    ws.freeze_panes = "A2"
    info = wb.create_sheet("تعليمات")
    info.sheet_view.rightToLeft = True
    info.column_dimensions["A"].width = 24
    info.column_dimensions["B"].width = 70
    info.append(["العمود", "الوصف"])
    for _, label, req, help_ in cols:
        info.append([label + (" (إلزامي)" if req else ""), help_])
    info.append([])
    for n in notes:
        info.append(["", n])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- قراءة الملف
def _norm(v):
    return re.sub(r"\s+", " ", str(v or "").replace("*", "")).strip()


def read_rows(f, cols):
    """يعيد (الصفوف كقواميس مع رقم الصف، خطأ). يقبل xlsx و csv."""
    if f.size > MAX_BYTES:
        return [], "حجم الملف أكبر من 2 ميجابايت"
    name = (f.name or "").lower()
    raw = f.read()
    try:
        if name.endswith(".csv"):
            text = raw.decode("utf-8-sig", errors="replace")
            table = list(csv.reader(io.StringIO(text)))
        else:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            table = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    except Exception:  # noqa: BLE001 — أي ملف تالف أو بصيغة أخرى
        return [], "تعذرت قراءة الملف. استخدم القالب بصيغة Excel (.xlsx) أو CSV"
    if not table:
        return [], "الملف فارغ"
    header = [_norm(h) for h in table[0]]
    labels = {_norm(label): key for key, label, _, _ in cols}
    idx = {labels[h]: i for i, h in enumerate(header) if h in labels}
    missing = [label for key, label, req, _ in cols if req and key not in idx]
    if missing:
        return [], "عمود إلزامي غير موجود في الصف الأول: " + "، ".join(missing) + ". استخدم القالب الجاهز."
    rows = []
    for n, r in enumerate(table[1:], start=2):
        vals = {k: (r[i] if i < len(r) else None) for k, i in idx.items()}
        if all(v is None or str(v).strip() == "" for v in vals.values()):
            continue
        vals["_row"] = n
        rows.append(vals)
        if len(rows) > MAX_ROWS:
            return [], f"الحد الأقصى {MAX_ROWS} صف في الملف الواحد"
    if not rows:
        return [], "لا توجد صفوف بيانات تحت العناوين"
    return rows, None


def _s(v, n=200):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return _norm(v)[:n]


def _phone(v):
    s = _s(v, 30)
    if s and re.fullmatch(r"5\d{8}", s):  # Excel يحذف الصفر الأول
        s = "0" + s
    return s, I.normalize_phone(s)


def _date(v):
    if v in (None, ""):
        return None, None
    if isinstance(v, datetime):
        return v.date(), None
    if isinstance(v, date):
        return v, None
    s = _s(v, 20).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            d = datetime.strptime(s, fmt).date()
            break
        except ValueError:
            d = None
    if not d:
        return None, f"تاريخ الميلاد غير مفهوم «{s}»"
    if d > date.today() or d.year < 1990:
        return None, f"تاريخ الميلاد غير منطقي «{s}»"
    return d, None


def _branch(center, name, out):
    if not name:
        return None
    if not P.has_feature(center, "multi_branch"):
        out["warn"].append("الفروع غير متاحة في باقتك: تُجاهل عمود الفرع")
        return None
    b = Branch.objects.filter(center=center, name__iexact=name).first()
    if not b:
        out["warn"].append(f"فرع «{name}» غير موجود: يُضاف بدون فرع")
        return None
    return b.pk


def _new(row):
    return {"row": row["_row"], "data": {}, "err": [], "warn": [], "cells": []}


# ---------------------------------------------------------------- تحقق الفريق
def check_staff(center, rows):
    out, seen = [], set()
    existing = User.objects.filter(center=center, is_active=True).exclude(role="parent")
    pending = [i for i in center.staff_invites.filter(status="pending") if i.state in ("pending", "unsent")]
    for row in rows:
        o = _new(row)
        name = _s(row.get("name"), 150)
        email = _s(row.get("email"), 254).lower()
        raw_phone, phone = _phone(row.get("phone"))
        role_txt = _s(row.get("role"), 30)
        role = ROLE_MAP.get(role_txt.lower(), ROLE_MAP.get(role_txt)) if role_txt else "therapist"
        if not name:
            o["err"].append("الاسم فارغ")
        if email and not EMAIL_RE.match(email):
            o["err"].append("البريد غير صحيح")
        if raw_phone and not phone:
            o["err"].append("الجوال غير صحيح")
        if not email and not phone:
            o["err"].append("يلزم البريد أو الجوال")
        if role_txt and not role:
            o["err"].append(f"الدور «{role_txt}» غير معروف (أخصائي أو مشرف)")
        keys = {k for k in (email, phone) if k}
        if keys & seen:
            o["err"].append("مكرر في الملف")
        seen |= keys
        if email and existing.filter(email__iexact=email).exists() or phone and any(I.normalize_phone(u.phone) == phone for u in existing.filter(phone__endswith=phone[-9:])):
            o["err"].append("موجود في الفريق مسبقاً")
        elif any((email and p.email.lower() == email) or (phone and p.phone == phone) for p in pending):
            o["err"].append("لديه دعوة معلّقة: أعد إرسالها من قائمة الدعوات")
        branch = _branch(center, _s(row.get("branch"), 150), o)
        o["data"] = {"name": name, "email": email, "phone": phone, "role": role or "therapist", "branch": branch}
        o["cells"] = [name, email, raw_phone, dict(StaffInvite.ROLES).get(role or "therapist"), _s(row.get("branch"))]
        out.append(o)
    return _seats(out, _staff_seats(center), "حد الحسابات")


def _staff_seats(center):
    lim = P.limit_staff(center)
    if lim is None:
        return None
    used = User.objects.filter(center=center, is_active=True, is_demo=False).exclude(role="parent").count()
    pend = sum(1 for i in center.staff_invites.filter(status="pending") if i.state in ("pending", "unsent"))
    return lim - used - pend


def _seats(out, left, label):
    """الصفوف الصالحة بعد آخر مقعد متاح تُعلَّم بتجاوز حد الباقة."""
    if left is None:
        return out
    for o in out:
        if o["err"]:
            continue
        if left <= 0:
            o["err"].append(f"تجاوز {label} في باقتك")
        else:
            left -= 1
    return out


# ---------------------------------------------------------------- تحقق الأطفال
def _find_therapist(center, ident):
    qs = User.objects.filter(center=center, is_active=True, role__in=["therapist", "supervisor", "center_admin"])
    return (qs.filter(username__iexact=ident).first() or qs.filter(email__iexact=ident).first()
            or (qs.filter(display_name=ident).first() if qs.filter(display_name=ident).count() == 1 else None))


def check_children(center, rows):
    out, seen = [], set()
    kids = Child.objects.filter(center=center)
    for row in rows:
        o = _new(row)
        name = _s(row.get("name"), 200)
        code = _s(row.get("code"), 50)
        bd, bd_err = _date(row.get("birth_date"))
        g_txt = _s(row.get("gender"), 10)
        gender = GENDER_MAP.get(g_txt.lower(), GENDER_MAP.get(g_txt, "")) if g_txt else ""
        raw_phone, phone = _phone(row.get("guardian_phone"))
        rel_txt = _s(row.get("relation"), 30)
        relation = RELATION_MAP.get(rel_txt.lower(), RELATION_MAP.get(rel_txt, "guardian")) if rel_txt else "guardian"
        if not name:
            o["err"].append("اسم الطفل فارغ")
        if bd_err:
            o["err"].append(bd_err)
        if g_txt and not gender:
            o["warn"].append(f"الجنس «{g_txt}» غير مفهوم: يُترك فارغاً")
        if raw_phone and not phone:
            o["warn"].append("جوال ولي الأمر غير صحيح: لن تُجهّز دعوة")
        key = ("code", code.lower()) if code else ("nb", name, bd)
        if key in seen:
            o["err"].append("مكرر في الملف")
        seen.add(key)
        if code and kids.filter(code__iexact=code).exists():
            o["err"].append(f"رقم الطفل «{code}» موجود مسبقاً")
        elif name and kids.filter(name=name, birth_date=bd).exists():
            o["err"].append("طفل بنفس الاسم وتاريخ الميلاد موجود مسبقاً")
        branch = _branch(center, _s(row.get("branch"), 150), o)
        th_txt = _s(row.get("therapist"), 150)
        th = _find_therapist(center, th_txt) if th_txt else None
        if th_txt and not th:
            o["warn"].append(f"الأخصائي «{th_txt}» غير موجود في الفريق: يُضاف بدون إسناد")
        o["data"] = {"name": name, "code": code, "birth_date": bd.isoformat() if bd else None, "gender": gender,
                     "diagnosis": _s(row.get("diagnosis"), 200), "school": _s(row.get("school"), 200),
                     "guardian_name": _s(row.get("guardian_name"), 150), "guardian_phone": raw_phone if phone else "",
                     "phone": phone, "relation": relation, "branch": branch, "therapist": th.pk if th else None,
                     "notes": _s(row.get("notes"), 2000)}
        o["cells"] = [name, code, bd.isoformat() if bd else "", {"m": "ذكر", "f": "أنثى"}.get(gender, ""),
                      o["data"]["diagnosis"], o["data"]["guardian_name"], raw_phone, th.name if th else th_txt]
        out.append(o)
    from .access import active_children_count
    lim = P.limit_children(center)
    left = None if lim is None else lim - active_children_count(center)
    return _seats(out, left, "حد الأطفال النشطين")


CHILD_REVIEW_COLS = ["اسم الطفل", "رقم الطفل", "تاريخ الميلاد", "الجنس", "التشخيص", "ولي الأمر", "جواله", "الأخصائي"]
STAFF_REVIEW_COLS = ["الاسم", "البريد", "الجوال", "الدور", "الفرع"]


def summary(out):
    ok = [o for o in out if not o["err"]]
    return {"ok": len(ok), "bad": len(out) - len(ok), "warn": sum(1 for o in ok if o["warn"]), "total": len(out)}

