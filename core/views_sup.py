"""أدوات المشرف: مراجعة ما ينتظر الاعتماد، اختبارات الاحتفاظ والتعميم، تقييم كفاءة الأخصائيين، والإشعارات."""
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import permissions as P
from . import services as S
from .access import audit, requires, visible_children
from .models import BehaviorPlan, CompetencyAssessment, Goal, GoalProbe, MonthlyReport, Notification, User


def _date(v, default=None):
    try:
        return datetime.strptime(v, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- مراجعة ما ينتظر الاعتماد
@requires("approve", feature="approvals")
def reviews(request):
    kids = visible_children(request)
    if request.method == "POST":
        kind, act = request.POST.get("kind"), request.POST.get("action")
        model = {"report": MonthlyReport, "bip": BehaviorPlan}.get(kind)
        if not model or act not in ("approve", "return"):
            return redirect("reviews")
        obj = get_object_or_404(model, pk=request.POST.get("id"), child__in=kids, status="draft")
        if kind == "report":
            label, url, author = f"التقرير الشهري {obj.month:%Y-%m} لـ{obj.child.name}", f"/children/{obj.child_id}/report/?month={obj.month:%Y-%m}", obj.created_by
        else:
            label, url, author = f"خطة السلوك «{obj.behavior}» لـ{obj.child.name}", f"/children/{obj.child_id}/bip/{obj.pk}/", obj.updated_by
        if act == "approve":
            obj.status, obj.approved_by, obj.approved_at = "approved", request.user, timezone.now()
            obj.save(update_fields=["status", "approved_by", "approved_at"])
            msg = f"✓ اعتمد {request.user.name} {label}"
        else:
            note = (request.POST.get("note") or "").strip()
            if not note:
                messages.error(request, "اكتب ملاحظة التعديل المطلوب قبل الإعادة")
                return redirect("reviews")
            msg = f"↩ أعاد {request.user.name} {label} للتعديل: {note}"
        if author and author != request.user:
            S.notify(author, msg, url)
        audit(request, f"review_{act}", obj.child, label)
        messages.success(request, "✓ اعتُمد" if act == "approve" else "✓ أُعيد للأخصائي مع ملاحظتك")
        return redirect("reviews")
    reports = MonthlyReport.objects.filter(child__in=kids, child__is_active=True, status="draft").select_related("child", "created_by").order_by("month")
    plans = BehaviorPlan.objects.filter(child__in=kids, child__is_active=True, status="draft").select_related("child", "updated_by").order_by("updated_at")
    from . import caseteam as CT
    due = CT.due_by_owner(request.center) if CT.enabled(request.center) else []
    return render(request, "core/sup_reviews.html", {"reports": reports, "plans": plans, "nav": "sup_reviews", "due_by_owner": due})


# ---------------------------------------------------------------- اختبارات الاحتفاظ والتعميم
@requires("sessions_record", feature="maintenance")
def maintenance(request):
    kids = visible_children(request).filter(is_active=True)
    return render(request, "core/sup_maintenance.html", {"d": S.probes_due(kids), "kinds": GoalProbe.KINDS, "dims": GoalProbe.GEN_DIMS[1:],
                                                         "today": timezone.localdate(), "nav": "sup_maint"})


@require_POST
@requires("sessions_record", feature="maintenance")
def probe_save(request, gid):
    goal = get_object_or_404(Goal, pk=gid, child__in=visible_children(request))
    kind = request.POST.get("kind")
    if kind not in dict(GoalProbe.KINDS):
        messages.error(request, "اختر نوع الاختبار")
        return redirect(request.POST.get("next") or "maintenance")
    try:
        correct, total = int(request.POST.get("correct") or 0), int(request.POST.get("total") or 0)
    except ValueError:
        correct = total = 0
    if total <= 0 or correct < 0 or correct > total:
        messages.error(request, "أدخل عدد المحاولات وعدد الاستجابات الصحيحة بشكل صحيح")
        return redirect(request.POST.get("next") or "maintenance")
    pct = round(correct * 100 / total, 1)
    dim = request.POST.get("dimension") if kind == "gen" and request.POST.get("dimension") in dict(GoalProbe.GEN_DIMS) else ""
    p = GoalProbe.objects.create(goal=goal, kind=kind, dimension=dim, date=_date(request.POST.get("date"), timezone.localdate()),
                                 correct=correct, total=total, pct=pct, passed=pct >= goal.mastery_pct,
                                 notes=(request.POST.get("notes") or "")[:500], recorded_by=request.user)
    if not p.passed:
        S.probe_failed_alert(goal, p)
    if not p.passed and request.POST.get("reopen"):
        goal.status, goal.mastered_at, goal.phase = "active", None, "training"
        goal.save(update_fields=["status", "mastered_at", "phase"])
    audit(request, "probe", goal.child, f"{goal.title} · {p.get_kind_display()} · {pct}%")
    if p.passed:
        messages.success(request, f"✓ {p.get_kind_display()}: {pct}% — ما زال محتفظاً بالمهارة")
    else:
        messages.warning(request, f"{p.get_kind_display()}: {pct}% أقل من معيار الإتقان {goal.mastery_pct}%"
                                  + (" — أُعيد الهدف لمرحلة التدريب" if request.POST.get("reopen") else ""))
    return redirect(request.POST.get("next") or "maintenance")


# ---------------------------------------------------------------- تقييم كفاءة الأخصائيين
def _staff_qs(request):
    return User.objects.filter(center=request.center, is_active=True, role__in=["therapist", "supervisor"])


@requires("competency_assess", feature="competency")
def competency_list(request):
    today = timezone.localdate()
    rows = []
    for u in _staff_qs(request).exclude(pk=request.user.pk).order_by("display_name", "username"):
        hist = list(u.competency_assessments.filter(center=request.center)[:6])
        last = hist[0] if hist else None
        due = (last.next_date if last and last.next_date else (last.date + timedelta(days=180) if last else None))
        rows.append({"user": u, "last": last, "prev": hist[1] if len(hist) > 1 else None,
                     "level": S.competency_level(last.pct, last.framework or None) if last else None,
                     "due": due, "overdue": (due is None) or due <= today, "history": hist})
    rows.sort(key=lambda r: (not r["overdue"], r["last"].pct if r["last"] else -1))
    chart = {"labels": [r["user"].name for r in rows if r["last"]], "now": [r["last"].pct for r in rows if r["last"]],
             "prev": [r["prev"].pct if r["prev"] else None for r in rows if r["last"]]}
    fw = S.center_framework(request.center)
    return render(request, "core/sup_competency.html", {"rows": rows, "chart": chart, "n_items": len(S.fw_items(fw)),
                                                        "n_domains": len(fw["domains"]), "fw": fw, "nav": "sup_comp"})


@requires("competency_assess", feature="competency")
def competency_settings(request):
    from .models import CompetencyFramework
    fw = S.center_framework(request.center)
    if request.method == "POST":
        if request.POST.get("action") == "reset":
            CompetencyFramework.objects.filter(center=request.center).delete()
            audit(request, "competency_framework_reset", "")
            messages.success(request, "✓ أُعيدت البنود والدرجات الافتراضية")
            return redirect("competency_settings")
        try:
            data = S.parse_framework(request.POST, fw)
        except ValueError as e:
            messages.error(request, str(e))
        else:
            CompetencyFramework.objects.update_or_create(center=request.center, defaults={"data": data, "updated_by": request.user})
            audit(request, "competency_framework", "", f"{len(S.fw_items(data))} بنداً")
            messages.success(request, "✓ حُفظت البنود والدرجات. التقييمات السابقة تبقى كما هي ببنودها وقت التقييم.")
            return redirect("competency_settings")
    levels = fw["levels"] + [{"v": "", "l": ""}] * max(0, 6 - len(fw["levels"]))
    domains = fw["domains"] + [{"name": "", "items": []}] * 2
    return render(request, "core/competency_settings.html", {"fw": fw, "levels": levels, "domains": domains, "nav": "sup_comp",
                                                             "custom": CompetencyFramework.objects.filter(center=request.center).exists()})


@requires("competency_assess", feature="competency")
def competency_new(request, uid):
    staff = get_object_or_404(_staff_qs(request).exclude(pk=request.user.pk), pk=uid)
    fw = S.center_framework(request.center)
    valid = {lv["v"] for lv in fw["levels"]}
    if request.method == "POST":
        scores = {k: int(request.POST.get(k)) for k in S.fw_items(fw) if (request.POST.get(k) or "").isdigit() and int(request.POST.get(k)) in valid}
        if not any(v > 0 for v in scores.values()):
            messages.error(request, "قيّم بنداً واحداً على الأقل")
        else:
            d = _date(request.POST.get("date"), timezone.localdate())
            a = CompetencyAssessment.objects.create(center=request.center, staff=staff, assessor=request.user, date=d, scores=scores, framework=fw,
                                                    pct=S.competency_score(scores, fw), strengths=(request.POST.get("strengths") or "")[:3000],
                                                    needs=(request.POST.get("needs") or "")[:3000],
                                                    next_date=_date(request.POST.get("next_date"), d + timedelta(days=180)))
            S.notify(staff, f"📋 أضاف {request.user.name} تقييم كفاءة جديداً لك ({a.pct}%). اطّلع عليه وأكّد الاطلاع.", f"/competency/{a.pk}/")
            audit(request, "competency", staff.name, f"{a.pct}%")
            messages.success(request, f"✓ حُفظ التقييم وأُرسل إشعار إلى {staff.name}")
            return redirect("competency_detail", aid=a.pk)
    last = staff.competency_assessments.filter(center=request.center).first()
    prev_by_text = {}
    if last:
        old = last.framework or S.default_framework()
        prev_by_text = {t: last.scores.get(k) for k, t in S.fw_items(old).items()}
    groups = [(d["name"], [(i["k"], i["t"], prev_by_text.get(i["t"])) for i in d["items"]]) for d in fw["domains"]]
    return render(request, "core/competency_form.html", {"staff": staff, "groups": groups, "levels": fw["levels"], "has_prev": bool(last),
                                                         "today": timezone.localdate(), "next": timezone.localdate() + timedelta(days=180),
                                                         "nav": "sup_comp"})


@login_required
def competency_detail(request, aid):
    a = get_object_or_404(CompetencyAssessment, pk=aid, center=request.center)
    is_staff = a.staff_id == request.user.pk
    if not is_staff and not (P.can(request, "competency_assess") and P.has_feature(request.center, "competency")):
        raise PermissionDenied
    if request.method == "POST" and is_staff and not a.acknowledged_at:
        a.acknowledged_at, a.staff_comment = timezone.now(), (request.POST.get("comment") or "")[:2000]
        a.save(update_fields=["acknowledged_at", "staff_comment"])
        S.notify(a.assessor, f"✓ اطّلع {request.user.name} على تقييم الكفاءة" + (f": {a.staff_comment}" if a.staff_comment else ""), f"/competency/{a.pk}/")
        messages.success(request, "✓ شكراً، أُبلغ المقيّم باطلاعك")
        return redirect("competency_detail", aid=a.pk)
    fw = a.framework or S.default_framework()
    labels = {lv["v"]: lv["l"] for lv in fw["levels"]}
    top = S.fw_max(fw)
    hist = list(a.staff.competency_assessments.filter(center=request.center, date__lte=a.date).order_by("date", "id"))
    prev = next((x for x in reversed(hist) if x.pk != a.pk and (x.date, x.pk) < (a.date, a.pk)), None)
    pfw = (prev.framework or S.default_framework()) if prev else None
    prev_by_text = {t: prev.scores.get(k) for k, t in S.fw_items(pfw).items()} if prev else {}
    groups = []
    for d in fw["domains"]:
        rows = []
        for i in d["items"]:
            v, pv = a.scores.get(i["k"]), prev_by_text.get(i["t"])
            tag = "" if not v else ("ok" if v == top else ("bad" if v == min(x for x in labels if x > 0) else "p"))
            rows.append({"t": i["t"], "v": v, "label": labels.get(v, "لم يُلاحظ") if v else "لم يُلاحظ", "tag": tag,
                         "trend": ("↑" if v > pv else "↓") if v and pv and v != pv else ""})
        groups.append((d["name"], rows))
    dom_now = S.domain_scores(a.scores, fw)
    dom_prev = {x["name"]: x["pct"] for x in S.domain_scores(prev.scores, pfw)} if prev else {}
    chart = {"domains": [x["name"] for x in dom_now], "now": [x["pct"] for x in dom_now], "prev": [dom_prev.get(x["name"]) for x in dom_now],
             "hist_labels": [x.date.strftime("%Y-%m-%d") for x in hist], "hist": [x.pct for x in hist],
             "high": fw.get("high", 90), "mid": fw.get("mid", 75)}
    return render(request, "core/competency_detail.html", {"a": a, "groups": groups, "prev": prev, "level": S.competency_level(a.pct, fw),
                                                           "fw": fw, "chart": chart, "is_staff": is_staff,
                                                           "nav": "my_comp" if is_staff else "sup_comp"})


@login_required
def my_competency(request):
    items = CompetencyAssessment.objects.filter(staff=request.user).select_related("assessor")
    return render(request, "core/my_competency.html", {"items": items, "nav": "my_comp",
                                                       "levels": {a.pk: S.competency_level(a.pct, a.framework or None) for a in items}})


# ---------------------------------------------------------------- الإشعارات
@login_required
def notifications(request):
    qs = request.user.notifications.all()
    items = list(qs[:100])
    unread = [n.pk for n in items if not n.read_at]
    if unread:
        Notification.objects.filter(pk__in=unread).update(read_at=timezone.now())
    return render(request, "core/notifications.html", {"items": items, "unread": set(unread), "nav": "notifs"})
