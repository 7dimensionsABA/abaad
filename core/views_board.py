"""لوحة التواصل بالصور الناطقة: إعداد البطاقات لكل طفل وجلب الصوت."""
import json
import re

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from .access import audit, get_child, requires, visible_children
from .models import CommBoard, CommCard

MAX_CARDS = 100
MAX_IMAGE = 300_000   # ~220KB بعد ترميز base64 — الصور تُصغَّر في الجهاز إلى 256px
MAX_AUDIO = 600_000   # ~8 ثوانٍ
IMG_RE = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")
AUD_RE = re.compile(r"^data:audio/[a-z0-9.+-]+(;codecs=[a-z0-9.,]+)?;base64,[A-Za-z0-9+/=]+$")


def board_for(child):
    b, _ = CommBoard.objects.get_or_create(child=child)
    return b


def cards_json(board, include_hidden=False):
    qs = board.cards.all() if include_hidden else board.cards.filter(hidden=False)
    return [{"id": c.id, "label": c.label, "cat": c.category, "image": c.image, "audio": bool(c.audio), "hidden": c.hidden}
            for c in qs]


@requires("sessions_record", feature="session_tools")
def board_edit(request, pk):
    child = get_child(request, pk)
    b = board_for(child)
    return render(request, "core/board_edit.html", {"child": child, "board": b, "nav": "children",
                                                    "cards": cards_json(b, include_hidden=True),
                                                    "categories": CommCard.CATEGORIES})


def _bad(msg):
    return JsonResponse({"ok": False, "error": msg}, status=400)


@require_POST
@requires("sessions_record", feature="session_tools")
def board_card_save(request, pk):
    child = get_child(request, pk)
    b = board_for(child)
    try:
        d = json.loads(request.body)
    except ValueError:
        return _bad("bad json")
    if d.get("cols") is not None:  # إعدادات اللوحة
        try:
            b.cols = max(2, min(6, int(d["cols"])))
        except (TypeError, ValueError):
            return _bad("عدد أعمدة غير صحيح")
        b.save(update_fields=["cols", "updated_at"])
        return JsonResponse({"ok": True})
    if d.get("order") and isinstance(d["order"], list):  # إعادة الترتيب
        ids = [int(x) for x in d["order"] if str(x).isdigit()]
        for i, cid in enumerate(ids):
            b.cards.filter(pk=cid).update(order=i)
        return JsonResponse({"ok": True})
    card = get_object_or_404(b.cards, pk=d["id"]) if d.get("id") else None
    if not card and b.cards.count() >= MAX_CARDS:
        return _bad(f"الحد الأقصى {MAX_CARDS} بطاقة لكل طفل")
    label = (d.get("label") or "").strip()[:60]
    if not label:
        return _bad("اكتب كلمة البطاقة")
    cat = d.get("cat") if d.get("cat") in dict(CommCard.CATEGORIES) else "thing"
    card = card or CommCard(board=b, created_by=request.user, order=b.cards.count())
    card.label, card.category = label, cat
    card.hidden = bool(d.get("hidden"))
    if "image" in d:
        img = d.get("image") or ""
        if img and (len(img) > MAX_IMAGE or not IMG_RE.match(img)):
            return _bad("الصورة غير صالحة أو كبيرة")
        card.image = img
    if "audio" in d:
        aud = d.get("audio") or ""
        if aud and (len(aud) > MAX_AUDIO or not AUD_RE.match(aud)):
            return _bad("التسجيل غير صالح أو أطول من 8 ثوانٍ")
        card.audio = aud
    card.save()
    audit(request, "board_card_save", child, label)
    return JsonResponse({"ok": True, "card": {"id": card.id, "label": card.label, "cat": card.category, "image": card.image,
                                              "audio": bool(card.audio), "hidden": card.hidden}})


@require_POST
@requires("sessions_record", feature="session_tools")
def board_card_delete(request, cid):
    card = get_object_or_404(CommCard, pk=cid, board__child__in=visible_children(request))
    audit(request, "board_card_delete", card.board.child, card.label)
    card.delete()
    return JsonResponse({"ok": True})


@requires(feature="session_tools")
def board_card_audio(request, cid):
    card = get_object_or_404(CommCard, pk=cid, board__child__in=visible_children(request))
    return JsonResponse({"audio": card.audio})
