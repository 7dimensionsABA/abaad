"""تحدي البيت الأسبوعي: إطلاقه من ملف الطفل، وتسجيل الأسرة لأيامه من البوابة."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import challenge as C
from . import notify as N
from . import permissions as P
from . import scheduling as SC
from .access import audit, get_child, requires
from .models import HomeChallenge


@require_POST
@requires("goals_manage", feature="parent_portal")
def challenge_save(request, pk):
    child = get_child(request, pk)
    back = f"/children/{child.pk}/?tab=family#challenge"
    ws = C.week_start(timezone.localdate())
    act = request.POST.get("action", "add")
    if act == "delete":
        ch = child.challenges.filter(pk=request.POST.get("id") or 0).first()
        if ch:
            audit(request, "challenge_delete", child, ch.title)
            ch.delete()
        return redirect(back)
    goal = child.goals.filter(pk=request.POST.get("goal") or 0).first() if str(request.POST.get("goal") or "").isdigit() else None
    title = (request.POST.get("title") or "").strip()[:200] or (f"استخدام «{goal.title[:150]}» في البيت" if goal else "")
    if not title:
        messages.error(request, "اكتب التحدي أو اختر هدفاً.")
        return redirect(back)
    try:
        target = min(7, max(1, int(request.POST.get("target_days") or 5)))
    except ValueError:
        target = 5
    how = (request.POST.get("how_to") or "").strip()[:2000] or C.HOW_DEFAULT
    try:
        with transaction.atomic():
            ch = HomeChallenge.objects.create(child=child, goal=goal, title=title, how_to=how, week_start=ws,
                                              target_days=target, created_by=request.user)
    except IntegrityError:
        messages.error(request, "يوجد تحدٍّ لهذا الأسبوع. احذفه أولاً لإطلاق غيره.")
        return redirect(back)
    audit(request, "challenge_add", child, title)
    N.later(N.challenge_launched, ch)
    messages.success(request, "✓ أُطلق التحدي، ويظهر الآن للأسرة في البوابة")
    return redirect(back)


@require_POST
@login_required
def parent_challenge(request, pk):
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not P.has_feature(child.center, "parent_portal"):
        raise PermissionDenied
    ch = get_object_or_404(child.challenges, pk=request.POST.get("id") or 0)
    d = SC.parse_date(request.POST.get("date"))
    if d and C.mark(ch, d, request.user):
        N.later(N.challenge_done, ch)
        messages.success(request, f"🏆 أحسنتم! أكملتم تحدي هذا الأسبوع مع {N.first_name(child)}")
    return redirect(f"/parent/child/{child.pk}/#challenge")
