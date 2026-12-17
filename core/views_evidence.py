"""صفحة «الدليل العلمي»: الأساس البحثي لأدوات أبعاد.
مختصرة في الباقة المجانية، ومفصّلة بالمبادئ والتطبيق والمعايير والمراجع في باقي الباقات (ميزة evidence_full)."""
from django.shortcuts import render
from django.utils.safestring import mark_safe

from . import evidence as E
from . import permissions as P
from .access import staff_required


@staff_required
def evidence(request):
    center = request.center
    full = P.has_feature(center, "evidence_full")
    topics = []
    for t in E.TOPICS:
        f = t["feature"]
        topics.append(dict(
            t,
            tool_on=not f or P.has_feature(center, f),
            tool_label=P.FEATURES.get(f, ""),
            tool_plan=P.required_plan_for(f) if f else None,
            key_ref_html=mark_safe(E.ref_html(t["key_ref"])),
            refs_html=[(mark_safe(E.ref_html(k)), E.scholar_url(E.REFS[k])) for k in t["refs"]],
        ))
    refs = [(mark_safe(E.ref_html(k)), E.scholar_url(E.REFS[k])) for k in E.all_ref_keys()] if full else []
    return render(request, "core/evidence.html", {
        "nav": "evidence", "full": full, "topics": topics, "refs": refs, "n_refs": len(E.all_ref_keys()),
        "disclaimer": E.DISCLAIMER, "plan_needed": P.required_plan_for("evidence_full"),
    })
