import csv
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import survey as SV
from .access import platform_required
from .models import SurveyResponse


def _rec(request):
    r, _ = SurveyResponse.objects.get_or_create(user=request.user, defaults={"center": request.center, "role": request.user.role})
    return r


def _next(request):
    n = request.POST.get("next") or request.GET.get("next") or "/"
    return n if url_has_allowed_host_and_scheme(n, allowed_hosts={request.get_host()}) else "/"


@login_required
def survey(request):
    u = request.user
    if u.is_platform:
        return redirect("platform_survey")
    r = SurveyResponse.objects.filter(user=u).first()
    if r and r.status == "submitted":
        return render(request, "core/survey.html", {"done": True, "next": _next(request)})
    sections = SV.questions_for(u.role)
    if request.method == "POST":
        allowed = {q["k"]: q for s in sections for q in s["items"]}
        ans = {}
        for k, q in allowed.items():
            v = (request.POST.get(k) or "").strip()
            if not v:
                continue
            if q["type"] == "rate" and v in {"1", "2", "3", "4", "5"}:
                ans[k] = int(v)
            elif q["type"] == "choice" and v in q["options"]:
                ans[k] = v
            elif q["type"] == "text":
                ans[k] = v[:1500]
        nps = request.POST.get("nps")
        r = _rec(request)
        r.answers, r.status, r.submitted_at = ans, "submitted", timezone.now()
        r.nps = int(nps) if nps and nps.isdigit() and 0 <= int(nps) <= 10 else None
        r.center, r.role = request.center, u.role
        r.save()
        return render(request, "core/survey.html", {"done": True, "thanks": True, "next": _next(request)})
    return render(request, "core/survey.html", {"sections": sections, "rate_labels": SV.RATE_LABELS,
                                                "nps_range": range(11), "next": _next(request)})


@require_POST
@login_required
def survey_action(request):
    r = _rec(request)
    if r.status == "submitted":
        return JsonResponse({"ok": True})
    if request.POST.get("action") == "never":
        r.status = "dismissed"
    else:
        r.snoozes += 1
        r.snooze_until = timezone.now() + timedelta(days=SV.SNOOZE_DAYS)
    r.save()
    return JsonResponse({"ok": True})


@platform_required
def platform_survey(request):
    qs = SurveyResponse.objects.filter(status="submitted").select_related("center")
    role = request.GET.get("role", "")
    if role:
        qs = qs.filter(role=role)
    if request.GET.get("csv"):
        keys = SV.all_keys()
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="abaad-survey.csv"'
        resp.write("﻿")
        w = csv.writer(resp)
        w.writerow(["التاريخ", "المركز", "الدور", "التوصية (0-10)"] + [v[0] for v in keys.values()])
        for r in qs:
            w.writerow([r.submitted_at.strftime("%Y-%m-%d") if r.submitted_at else "", r.center.name if r.center_id else "",
                        r.role, "" if r.nps is None else r.nps] + [r.answers.get(k, "") for k in keys])
        return resp
    counts = {s: SurveyResponse.objects.filter(status=s).count() for s, _ in SurveyResponse.STATUSES}
    return render(request, "core/platform_survey.html", {"s": SV.summary(list(qs)), "counts": counts, "role": role,
                                                         "nav": "platform", "n": qs.count()})
