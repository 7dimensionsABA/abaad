"""إضافات خطة خفض المشاكل السلوكية: المراحل والأحداث، التحقق من تطبيق الخطة، والاستبيان الوظيفي."""
from datetime import date

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import bip_tools as T
from . import permissions as P
from .access import audit, get_child, require_perm, requires
from .models import FidelityCheck, FunctionQuestionnaire, PlanEvent, User


def _plan(request, pk, plan_id):
    child = get_child(request, pk)
    return child, get_object_or_404(child.behavior_plans, pk=plan_id)


def _back(child, plan, anchor):
    return redirect(f"/children/{child.pk}/bip/{plan.pk}/#{anchor}")


def _date(v):
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        return None


@require_POST
@requires("bip_edit", feature="behavior")
def event_add(request, pk, plan_id):
    child, plan = _plan(request, pk, plan_id)
    d, label = _date(request.POST.get("date")), (request.POST.get("label") or "").strip()[:120]
    kind = request.POST.get("kind") if request.POST.get("kind") in dict(PlanEvent.KINDS) else "phase"
    if not d or not label:
        messages.error(request, "حدد التاريخ والعنوان")
    else:
        PlanEvent.objects.create(plan=plan, date=d, kind=kind, label=label, notes=(request.POST.get("notes") or "")[:300],
                                 created_by=request.user)
        audit(request, "bip_event_add", plan.behavior, f"{d}: {label}")
        messages.success(request, "✓ أُضيف إلى الرسم البياني")
    return _back(child, plan, "events")


@require_POST
@requires("bip_edit", feature="behavior")
def event_delete(request, pk, plan_id, eid):
    child, plan = _plan(request, pk, plan_id)
    e = get_object_or_404(plan.events, pk=eid)
    audit(request, "bip_event_delete", plan.behavior, f"{e.date}: {e.label}")
    e.delete()
    return _back(child, plan, "events")


@requires("sessions_record", feature="behavior")
def fidelity_new(request, pk, plan_id):
    child, plan = _plan(request, pk, plan_id)
    items = T.fidelity_items(plan)
    staff = User.objects.filter(center=request.center, role__in=["therapist", "supervisor", "center_admin"], is_active=True)
    if request.method == "POST":
        rows = []
        for i, label in enumerate(items):
            v = request.POST.get(f"i{i}", "")
            rows.append({"label": label, "v": 1 if v == "1" else (0 if v == "0" else None)})
        pct = T.fidelity_pct(rows)
        if pct is None:
            messages.error(request, "حدد «طُبّق» أو «لم يُطبَّق» لبند واحد على الأقل")
        else:
            obs = staff.filter(pk=request.POST.get("observed") or 0).first()
            FidelityCheck.objects.create(plan=plan, date=_date(request.POST.get("date")) or timezone.localdate(), observed=obs,
                                         items=rows, pct=pct, notes=(request.POST.get("notes") or "")[:500], created_by=request.user)
            audit(request, "bip_fidelity", plan.behavior, f"{pct}%")
            messages.success(request, f"✓ حُفظ التحقق: {pct}% من الإجراءات طُبّقت")
            return _back(child, plan, "fidelity")
    return render(request, "core/bip_fidelity.html", {"child": child, "plan": plan, "items": items, "staff": staff,
                                                      "today": timezone.localdate(), "nav": "children", "min": T.FIDELITY_MIN})


@require_POST
@requires("sessions_record", feature="behavior")
def fidelity_delete(request, pk, plan_id, fid):
    child, plan = _plan(request, pk, plan_id)
    c = get_object_or_404(plan.fidelity_checks, pk=fid)
    if not (P.can(request, "bip_edit") or c.created_by_id == request.user.id):
        require_perm(request, "bip_edit")
    c.delete()
    return _back(child, plan, "fidelity")


@requires("bip_edit", feature="behavior")
def questionnaire_new(request, pk, plan_id):
    child, plan = _plan(request, pk, plan_id)
    if request.method == "POST":
        who = (request.POST.get("respondent") or "").strip()[:120]
        answers = {qid: request.POST.get(qid) for qid, _, _ in T.QUESTIONS if request.POST.get(qid) in ("0", "1", "2", "3")}
        if not who or len(answers) < len(T.QUESTIONS):
            messages.error(request, "اكتب من أجاب، وأجب عن كل الأسئلة")
        else:
            answers = {k: int(v) for k, v in answers.items()}
            FunctionQuestionnaire.objects.create(plan=plan, respondent=who, answers=answers,
                                                 scores=T.score_questionnaire(answers), created_by=request.user)
            audit(request, "bip_questionnaire", plan.behavior, who)
            messages.success(request, "✓ حُفظ الاستبيان. راجع الوظيفة المرجّحة في قسم التقييم الوظيفي.")
            return _back(child, plan, "fba")
    return render(request, "core/bip_questionnaire.html", {"child": child, "plan": plan, "questions": T.QUESTIONS,
                                                           "answers": T.ANSWERS, "post": request.POST, "nav": "children"})


@require_POST
@requires("bip_edit", feature="behavior")
def questionnaire_delete(request, pk, plan_id, qid):
    child, plan = _plan(request, pk, plan_id)
    get_object_or_404(plan.questionnaires, pk=qid).delete()
    return _back(child, plan, "fba")
