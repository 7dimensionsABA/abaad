"""الرفع الجماعي من Excel للفريق (دعوات) وللأطفال: تنزيل القالب، الرفع والمراجعة، ثم الاعتماد."""
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from . import bulk as B
from . import permissions as P
from .access import audit, requires
from .models import Child, ParentInvite, StaffInvite, User
from .views_parents import find_parent
from .views_team import issue

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SESSION_TTL = 3600  # ثانية: صلاحية المراجعة قبل الاعتماد


def _file(data, name):
    r = HttpResponse(data, content_type=XLSX)
    r["Content-Disposition"] = f'attachment; filename="{name}"'
    return r


def _stash(request, key, out):
    request.session[key] = {"center": request.center.pk, "at": timezone.now().timestamp(),
                            "rows": [o["data"] for o in out if not o["err"]]}


def _unstash(request, key):
    d = request.session.pop(key, None)
    if not d or d.get("center") != request.center.pk or timezone.now().timestamp() - d.get("at", 0) > SESSION_TTL:
        return None
    return d["rows"]


# ---------------------------------------------------------------- الفريق
@requires("staff_manage", feature="team")
def staff_import(request):
    ctx = {"nav": "staff", "kind": "staff", "title": "رفع الفريق من Excel", "cols": B.STAFF_COLS, "review_cols": B.STAFF_REVIEW_COLS,
           "template_url": "/staff/import/template/", "back": "/staff/", "smtp_on": bool(settings.EMAIL_HOST)}
    if request.method == "POST" and request.FILES.get("file"):
        rows, err = B.read_rows(request.FILES["file"], B.STAFF_COLS)
        if err:
            messages.error(request, err)
            return render(request, "core/bulk_import.html", ctx)
        out = B.check_staff(request.center, rows)
        _stash(request, "bulk_staff", out)
        ctx.update({"out": out, "sum": B.summary(out)})
        return render(request, "core/bulk_import.html", ctx)
    if request.method == "POST" and request.POST.get("confirm"):
        rows = _unstash(request, "bulk_staff")
        if rows is None:
            messages.error(request, "انتهت صلاحية المراجعة. ارفع الملف مرة أخرى.")
            return redirect("staff_import")
        # إعادة التحقق وقت الاعتماد: قد يكون حد الحسابات تغيّر
        fresh = B.check_staff(request.center, [{"_row": 0, **{k: r[k] for k in ("name", "email", "phone")},
                                                "role": dict(StaffInvite.ROLES)[r["role"]], "branch": ""} for r in rows])
        results = []
        for r, f in zip(rows, fresh):
            if f["err"]:
                results.append({"name": r["name"], "role": "", "error": "، ".join(f["err"]), "link": ""})
                continue
            inv = StaffInvite.objects.create(center=request.center, name=r["name"], email=r["email"], phone=r["phone"],
                                             role=r["role"], branch_id=r["branch"], created_by=request.user, all_children=True)
            results.append(dict(issue(request, inv, "email" if r["email"] else "whatsapp"), name=inv.name, role=inv.get_role_display(), error=""))
        audit(request, "staff_import", f"{sum(1 for x in results if 'inv' in x)} دعوة")
        return render(request, "core/bulk_staff_done.html", {"results": results, "nav": "staff",
                                                             "sent": sum(1 for x in results if x.get("sent_now"))})
    return render(request, "core/bulk_import.html", ctx)


@requires("staff_manage", feature="team")
def staff_template(request):
    notes = ["الحقول المعلّمة بنجمة إلزامية. يلزم البريد أو الجوال لكل شخص.",
             "بعد الرفع تظهر صفحة مراجعة، ولا تُرسل أي دعوة قبل الضغط على «اعتماد وإرسال الدعوات».",
             "كل أخصائي يختار اسم المستخدم وكلمة المرور بنفسه من رابط الدعوة (صالح 72 ساعة)."]
    return _file(B.template_xlsx(B.STAFF_COLS, "الفريق", notes), "abaad-staff-template.xlsx")


# ---------------------------------------------------------------- الأطفال
@requires("children_manage")
def children_import(request):
    portal = P.has_feature(request.center, "parent_portal") and P.can(request, "parents_invite")
    ctx = {"nav": "children", "kind": "children", "title": "رفع الأطفال من Excel", "cols": B.CHILD_COLS,
           "review_cols": B.CHILD_REVIEW_COLS, "template_url": "/children/import/template/", "back": "/children/", "portal": portal}
    if request.method == "POST" and request.FILES.get("file"):
        rows, err = B.read_rows(request.FILES["file"], B.CHILD_COLS)
        if err:
            messages.error(request, err)
            return render(request, "core/bulk_import.html", ctx)
        out = B.check_children(request.center, rows)
        _stash(request, "bulk_children", out)
        ctx.update({"out": out, "sum": B.summary(out)})
        return render(request, "core/bulk_import.html", ctx)
    if request.method == "POST" and request.POST.get("confirm"):
        rows = _unstash(request, "bulk_children")
        if rows is None:
            messages.error(request, "انتهت صلاحية المراجعة. ارفع الملف مرة أخرى.")
            return redirect("children_import")
        from .access import active_children_count
        lim = P.limit_children(request.center)
        left = None if lim is None else lim - active_children_count(request.center)
        created, skipped, invites, linked = [], [], [], 0
        with transaction.atomic():
            for r in rows:
                if left is not None and left <= 0:
                    skipped.append((r["name"], "تجاوز حد الأطفال النشطين في باقتك"))
                    continue
                kids = Child.objects.filter(center=request.center)
                if r["code"] and kids.filter(code__iexact=r["code"]).exists() or kids.filter(
                        name=r["name"], birth_date=r["birth_date"]).exists():
                    skipped.append((r["name"], "أُضيف مسبقاً"))
                    continue
                c = Child.objects.create(
                    center=request.center, name=r["name"], code=r["code"],
                    birth_date=date.fromisoformat(r["birth_date"]) if r["birth_date"] else None, gender=r["gender"],
                    diagnosis=r["diagnosis"], school=r["school"], guardian_name=r["guardian_name"],
                    guardian_phone=r["guardian_phone"], branch_id=r["branch"], notes=r["notes"])
                if r["therapist"]:
                    th = User.objects.filter(pk=r["therapist"], center=request.center, is_active=True).first()
                    if th:
                        c.therapists.add(th)
                if left is not None:
                    left -= 1
                created.append(c)
                if portal and r["phone"]:
                    parent = find_parent(request.center, r["phone"], "")
                    if parent:
                        c.parents.add(parent)
                        linked += 1
                    else:
                        invites.append(ParentInvite.objects.create(
                            center=request.center, child=c, name=r["guardian_name"] or "ولي الأمر", phone=r["phone"],
                            relation=r["relation"], created_by=request.user))
        audit(request, "children_import", f"{len(created)} طفل", f"{len(invites)} دعوة ولي أمر")
        return render(request, "core/bulk_children_done.html", {"created": created, "skipped": skipped, "invites": invites,
                                                                "linked": linked, "nav": "children"})
    return render(request, "core/bulk_import.html", ctx)


@requires("children_manage")
def children_template(request):
    notes = ["الحقل المعلّم بنجمة إلزامي، والباقي اختياري.",
             "رقم الطفل يمنع تكرار الملف إذا رُفع الملف مرتين.",
             "إذا كتبت جوال ولي الأمر تُجهّز له دعوة لبوابة ولي الأمر، وترسلها من صفحة النتائج.",
             "الأخصائي: اكتب اسم المستخدم أو البريد أو الاسم الظاهر لأخصائي موجود في الفريق.",
             "بعد الرفع تظهر صفحة مراجعة، ولا يُضاف أي طفل قبل الضغط على «اعتماد وإضافة الأطفال»."]
    return _file(B.template_xlsx(B.CHILD_COLS, "الأطفال", notes), "abaad-children-template.xlsx")
