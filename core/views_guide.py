"""صفحات دليل الاستخدام: الفهرس حسب الدور، المقالة، ما الجديد، ونسخة للطباعة."""
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone

from core import guide as G


def _role(request):
    """الدور المعروض: دور المستخدم، أو دور آخر يسمح له بمعاينته (?role=parent)."""
    allowed = G.viewable_roles(request.user)
    asked = request.GET.get("role")
    role = asked if asked in allowed else G.guide_role(request.user)
    if role not in allowed:
        role = allowed[0]
    return role, allowed


def _ctx(request, role, allowed, **kw):
    return {"nav": "help", "role": role, "role_label": G.ROLE_LABEL[role],
            "role_tabs": [(k, G.ROLE_LABEL[k]) for k in allowed] if len(allowed) > 1 else [],
            "own_role": G.guide_role(request.user), **kw}


@login_required
def help_home(request):
    role, allowed = _role(request)
    center = getattr(request, "center", None)
    q = (request.GET.get("q") or "").strip()
    sections = G.grouped(role, center)
    results = None
    if q:
        words = [w for w in q.split() if w]
        results = [a for _, items in sections for a in items
                   if all(w in (a["title"] + " " + a["summary"] + " " + G.plain(a["body"], role)) for w in words)]
    recent = G.changes_for(role, center)[:3] if G.news_on() else []
    return render(request, "core/help.html", _ctx(request, role, allowed, sections=sections, q=q, results=results,
                                                    recent=recent, unseen_n=len(G.unseen(request.user, center))))


@login_required
def help_article(request, slug):
    role, allowed = _role(request)
    center = getattr(request, "center", None)
    a = G.articles().get(slug)
    if not a or not G._feature_ok(a["feature"], center):
        raise Http404
    if role not in a["roles"]:
        # المقالة لا تخص الدور المعروض: اعرضها بعين أول دور مسموح يخصها، وإلا فهي غير متاحة
        fit = [r for r in allowed if r in a["roles"]]
        if not fit:
            raise Http404
        role = fit[0]
    sections = G.grouped(role, center)
    flat = [x for _, items in sections for x in items]
    i = next((n for n, x in enumerate(flat) if x["slug"] == slug), None)
    nxt = flat[i + 1] if i is not None and i + 1 < len(flat) else None
    prev = flat[i - 1] if i else None
    related = [c for c in G.changes_for(role, center) if c["article"] == slug][:3] if G.news_on() else []
    return render(request, "core/help_article.html", _ctx(
        request, role, allowed, a=a, html=G.render(a["body"], role), sections=sections, nxt=nxt, prev=prev,
        related=related, other_roles=[(r, G.ROLE_LABEL[r]) for r in allowed if r in a["roles"] and r != role]))


@login_required
def help_new(request):
    if not G.news_on():
        return redirect("help")
    role, allowed = _role(request)
    center = getattr(request, "center", None)
    since = G.seen_since(request.user)
    items = [dict(c, html=G.render(c["body"], role), is_new=c["date"] > since,
                  article_ok=bool(c["article"]) and c["article"] in {a["slug"] for a in G.for_role(role, center)})
             for c in G.changes_for(role, center)]
    if role == G.guide_role(request.user):
        today = timezone.localdate()
        if request.user.guide_seen != today:
            get_user_model().objects.filter(pk=request.user.pk).update(guide_seen=today)
    return render(request, "core/help_new.html", _ctx(request, role, allowed, items=items))


@login_required
def help_print(request):
    role, allowed = _role(request)
    center = getattr(request, "center", None)
    sections = [(s, [dict(a, html=G.render(a["body"], role)) for a in items]) for s, items in G.grouped(role, center)]
    return render(request, "core/help_print.html", {"role": role, "role_label": G.ROLE_LABEL[role], "sections": sections,
                                                    "center": center, "today": timezone.localdate(),
                                                    "latest": (G.changes_for(role, center) or [None])[0] if G.news_on() else None})

