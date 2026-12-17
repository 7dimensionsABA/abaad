"""بطاقة الإنجاز الشهرية: للأسرة من البوابة، وللفريق من ملف الطفل."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render

from . import achievement as AC
from . import permissions as P
from .access import get_child, staff_required


def _wrap(text, n=26):
    """تقسيم نص عربي إلى أسطر قصيرة لعرضه في الصورة."""
    lines, cur = [], ""
    for w in (text or "").split():
        if cur and len(cur) + 1 + len(w) > n:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines[:3]


def _ctx(request, child, parent):
    m = AC.parse_month(request.GET.get("m")) or AC.default_month()
    card = AC.build(child, m)
    y = 600
    card["mastered_rows"] = []
    for t in card["mastered"]:
        card["mastered_rows"].append({"y": y, "t": t})
        y += 70
    card["best_y"] = y + 20 if card["mastered"] else 600
    card["best_lines"] = [{"t": t, "y": card["best_y"] + 60 + i * 46} for i, t in enumerate(_wrap(card["best"]["goal"], 36)[:2])] if card["best"] else []
    return {"card": card, "child": child, "parent": parent, "months": AC.months_available(child),
            "stars": [540 - (card["stars"] - 1) * 40 + i * 80 for i in range(card["stars"])], "logo": P.has_feature(child.center, "parent_portal")}


@login_required
def parent_achievement(request, pk):
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not P.has_feature(child.center, "parent_portal"):
        raise PermissionDenied
    return render(request, "core/achievement.html", _ctx(request, child, True))


@staff_required
def achievement(request, pk):
    child = get_child(request, pk)
    if not P.has_feature(child.center, "parent_portal"):
        raise PermissionDenied
    return render(request, "core/achievement.html", {**_ctx(request, child, False), "nav": "children"})
