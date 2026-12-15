"""ملاحظة الجلسة التلقائية، وصفحة قواعد القرار المبنية على البيانات."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import decisions as D
from . import permissions as P
from . import session_notes as N
from .access import audit, get_child, requires, visible_children
from .models import Session, SessionNote


def _can_edit(request, sess):
    """صاحب الجلسة يعدّل ملاحظتها، ومن يملك إدارة الأهداف يعدّل أي ملاحظة."""
    return sess.therapist_id == request.user.pk or P.can(request, "goals_manage")


@requires(feature="session_notes")
def session_note(request, pk, sid):
    child = get_child(request, pk)
    sess = get_object_or_404(Session.objects.select_related("therapist"), pk=sid, child=child)
    note = SessionNote.objects.filter(session=sess).first()
    can_edit = _can_edit(request, sess) and P.can(request, "sessions_record")
    can_reopen = bool(note and note.status == "final" and (P.can(request, "approve") or note.finalized_by_id == request.user.pk))
    if request.method == "POST":
        act = request.POST.get("action")
        if act == "reopen":
            if not can_reopen:
                raise PermissionDenied
            note.status, note.finalized_at, note.finalized_by, note.updated_by = "draft", None, None, request.user
            note.save()
            audit(request, "session_note_reopen", child, str(sess.pk))
            messages.success(request, "أُعيدت الملاحظة مسودة ويمكن تعديلها")
            return redirect(request.path)
        if not can_edit or (note and note.status == "final"):
            raise PermissionDenied
        text = (request.POST.get("text") or "").strip()[:20000]
        if act == "regen":
            text = N.draft_note(sess, with_decisions=P.has_feature(request.center, "decision_rules"))
        if not text:
            messages.error(request, "نص الملاحظة فارغ")
            return redirect(request.path)
        note = note or SessionNote(session=sess, created_by=request.user)
        note.text, note.updated_by = text, request.user
        if act == "final":
            note.status, note.finalized_at, note.finalized_by = "final", timezone.now(), request.user
        note.save()
        audit(request, "session_note_" + (act or "save"), child, str(sess.pk))
        messages.success(request, {"final": "✓ اعتُمدت ملاحظة الجلسة", "regen": "أُعيد توليد الملاحظة من بيانات الجلسة الحالية"}
                         .get(act, "حُفظت المسودة"))
        return redirect(request.path)
    text = note.text if note else N.draft_note(sess, with_decisions=P.has_feature(request.center, "decision_rules"))
    stale = bool(note and note.status == "draft" and sess.ended_at and sess.ended_at > note.updated_at)
    return render(request, "core/session_note.html", {"child": child, "sess": sess, "note": note, "text": text,
                                                      "can_edit": can_edit and not (note and note.status == "final"),
                                                      "can_reopen": can_reopen, "stale": stale, "nav": "children"})


@requires(feature="session_notes")
def session_note_print(request, pk, sid):
    child = get_child(request, pk)
    sess = get_object_or_404(Session.objects.select_related("therapist"), pk=sid, child=child)
    note = SessionNote.objects.filter(session=sess).select_related("finalized_by").first()
    text = note.text if note else N.draft_note(sess, with_decisions=P.has_feature(request.center, "decision_rules"))
    return render(request, "core/session_note_print.html", {"child": child, "sess": sess, "note": note, "text": text,
                                                            "today": timezone.localdate()})


@requires(feature="decision_rules")
def decisions(request):
    kids = visible_children(request).filter(is_active=True)
    groups = D.overview(kids)
    return render(request, "core/decisions.html", {
        "groups": [("bad", "تحتاج قراراً", "لا تقدّم، أو تراجع، أو تراجع في المحافظة.", groups["bad"]),
                   ("warn", "تحتاج انتباهاً", "اعتماد على التلقين، تلقين غير كافٍ، تذبذب، أو انقطاع عن التدريب.", groups["warn"]),
                   ("ok", "جاهزة للانتقال", "خط أساس مستقر لبدء التدريب، أو تحقيق معيار الإتقان.", groups["ok"])],
        "rules": RULES_HELP, "nav": "decisions"})


RULES_HELP = [
    ("خط الأساس", f"{D.BASELINE_MIN} جلسات على الأقل. إذا كان مستقراً (الفرق بين أعلى وأقل جلسة {D.BASELINE_STABLE_RANGE} نقطة أو أقل) "
                  "يُقترح بدء التدريب، وإذا وصل معيار الإتقان قبل التدريب يُقترح اعتباره متقناً."),
    ("الإتقان", "تحقيق نسبة الإتقان في عدد الجلسات المتتالية المحدد للهدف يعني نقله للمحافظة."),
    ("الاعتماد على التلقين", f"نجاح مع التلقين {D.ASSISTED_OK}% فأكثر واستقلالية أقل من المعيار و{D.PROMPT_SHARE}% أو أكثر من المحاولات ملقّنة في آخر 3 جلسات."),
    ("التلقين غير الكافي", "40% أو أكثر من المحاولات الملقّنة خاطئة في آخر 3 جلسات."),
    ("عدم التقدّم", f"{D.NO_PROGRESS_SESSIONS} جلسات تدريب باتجاه أقل من {D.MIN_SLOPE} نقطة لكل جلسة ومتوسط أقل من المعيار."),
    ("التراجع", f"متوسط آخر 3 جلسات أقل من الثلاث التي قبلها بـ{D.DROP_POINTS} نقطة أو أكثر."),
    ("التذبذب", f"انحراف معياري {D.VARIABILITY_SD} نقطة أو أكثر في آخر 5 جلسات."),
    ("الانقطاع", f"هدف نشط بلا تسجيل منذ {D.STALE_DAYS} يوماً."),
]
