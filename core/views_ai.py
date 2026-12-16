"""نقاط المساعد الذكي. كل ما يرجعه مسودة تظهر في الحقل، ولا يُحفظ شيء إلا بضغط الأخصائي «حفظ»."""
import json

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from . import ai
from . import permissions as P
from .access import audit, get_child, staff_required
from .models import Goal

PERMS = {"session_note": "sessions_record", "monthly": "reports_edit", "initial": "reports_edit", "family": "sessions_record"}


def _body(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


def _guard(request):
    if not ai.enabled(request.center):
        return JsonResponse({"ok": False, "error": "المساعد الذكي غير مفعّل لهذا المركز"}, status=403)
    return None


@require_POST
@staff_required
def polish(request):
    if (r := _guard(request)):
        return r
    d = _body(request)
    kind = d.get("kind")
    if kind not in PERMS or not P.can(request, PERMS[kind]):
        return JsonResponse({"ok": False, "error": "لا تملك صلاحية هذه العملية"}, status=403)
    child = get_child(request, d.get("child") or 0)
    try:
        text = ai.polish(request.center, child, kind, str(d.get("text") or ""), str(d.get("label") or "")[:100])
    except ai.AIError as e:
        return JsonResponse({"ok": False, "error": str(e)})
    audit(request, "ai_" + kind, child)
    return JsonResponse({"ok": True, "text": text})


@require_POST
@staff_required
def goals(request):
    if (r := _guard(request)):
        return r
    if not P.can(request, "goals_manage"):
        return JsonResponse({"ok": False, "error": "لا تملك صلاحية هذه العملية"}, status=403)
    child = get_child(request, _body(request).get("child") or 0)
    latest = child.assessments.first()
    have = set(child.goals.values_list("skill_id", flat=True))
    skills = [i.skill for i in latest.items.filter(status="unknown").select_related("skill__domain")
              if i.skill_id not in have] if latest else []
    skills.sort(key=lambda sk: (sk.age_min_months is None, sk.age_min_months or 0))
    existing = list(Goal.objects.filter(child=child).exclude(status="mastered").values_list("title", flat=True))
    try:
        out = ai.suggest_goals(request.center, child, skills, existing, child.age_months)
    except ai.AIError as e:
        return JsonResponse({"ok": False, "error": str(e)})
    audit(request, "ai_goals", child, f"{len(out)} suggestions")
    return JsonResponse({"ok": True, "goals": out})
