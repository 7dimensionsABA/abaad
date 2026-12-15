"""استمارة الأسرة: تنظيف ما تعبئه الأسرة، ومن يُبلَّغ عند الإرسال، واعتماده في ملف الطفل بعد مراجعة المركز."""
from datetime import date

from django.utils import timezone

from . import permissions as P
from .models import ChildNote, Diagnosis, ParentInvite, ServiceRecord, User

LIVES_WITH = [("both", "الوالدين"), ("mother", "الأم"), ("father", "الأب"), ("other", "أخرى")]
MAX_SERVICES = 10
TEXT_FIELDS = [("strengths", "ما الذي يجيده طفلك ويحبه؟"),
               ("concerns", "ما أكثر ما يقلقكم الآن؟"),
               ("priorities", "ما أهم ما تتمنون أن يتعلمه أولاً؟")]


def _date(v):
    try:
        d = date.fromisoformat((v or "").strip())
        return d.isoformat() if date(1990, 1, 1) <= d <= date.today() else ""
    except ValueError:
        return ""


def _int(v, lo, hi):
    try:
        n = int(v)
        return n if lo <= n <= hi else None
    except (TypeError, ValueError):
        return None


def clean(post):
    """من نموذج الأسرة إلى بيانات منظمة، مع تجاهل أي قيمة خارج الاختيارات."""
    dx_names = dict(Diagnosis.NAMES)
    kinds = dict(ServiceRecord.TYPES)
    d = {
        "gender": post.get("gender") if post.get("gender") in ("m", "f") else "",
        "school": post.get("school", "").strip()[:200],
        "lives_with": post.get("lives_with") if post.get("lives_with") in dict(LIVES_WITH) else "",
        "lives_with_other": post.get("lives_with_other", "").strip()[:100],
        "diagnoses": [], "services": [],
    }
    for code in post.getlist("dx"):
        if code in dx_names:
            d["diagnoses"].append({"name": code, "other": post.get(f"dx_other_{code}", "").strip()[:150] if code == "other" else "",
                                   "date": _date(post.get(f"dx_date_{code}"))})
    kinds_in = post.getlist("sv_kind")
    for i, k in enumerate(kinds_in[:MAX_SERVICES]):
        if k not in kinds:
            continue
        g = lambda f: (post.getlist(f) + [""] * (i + 1))[i]  # noqa: E731
        current = g("sv_current") == "1"
        d["services"].append({
            "kind": k, "provider": g("sv_provider").strip()[:150], "start": _date(g("sv_start")),
            "end": "" if current else _date(g("sv_end")), "current": current,
            "sessions": _int(g("sv_sessions"), 1, 21), "minutes": _int(g("sv_minutes"), 10, 480),
            "end_reason": "" if current else g("sv_end_reason").strip()[:150]})
    for k, _ in TEXT_FIELDS:
        d[k] = post.get(k, "").strip()[:1500]
    return d


def progress(d):
    """كم قسماً عُبّئ من 4 (البيانات، التشخيص، الخدمات، الملاحظات)."""
    parts = [bool(d.get("gender") or d.get("school") or d.get("lives_with")), bool(d.get("diagnoses")),
             bool(d.get("services")), any(d.get(k) for k, _ in TEXT_FIELDS)]
    return sum(parts)


def recipients(child):
    """من أضاف الطفل وأرسل الدعوة + الأخصائيون المسندون؛ وإن لم يُسند أحد: مدير المركز ومن يعتمد."""
    users = {i.created_by for i in ParentInvite.objects.filter(child=child).select_related("created_by") if i.created_by}
    ths = set(child.therapists.filter(is_active=True))
    users |= ths
    if not ths:
        for u in User.objects.filter(center=child.center, is_active=True, role__in=["center_admin", "supervisor"]):
            if "approve" in P.user_perms(u, child.center):
                users.add(u)
    return [u for u in users if u.is_active and u.role != "parent"]


def notify_submitted(intake):
    from .services import notify
    first = intake.child.name.split()[0]
    for u in recipients(intake.child):
        notify(u, f"عبّأت أسرة {first} استمارة الطفل، وهي بانتظار مراجعتك", f"/children/{intake.child_id}/intake/")


def can_review(request, child):
    return P.can(request, "children_manage") or child.therapists.filter(pk=request.user.pk).exists()


def apply(request, intake, post):
    """يعتمد ما اختاره المراجع في ملف الطفل. كل ما يأتي من الأسرة يُعلَّم بمصدره."""
    child, d = intake.child, intake.data or {}
    changed = []
    if post.get("use_gender") and d.get("gender"):
        child.gender = d["gender"]
        changed.append("gender")
    if post.get("use_school") and d.get("school"):
        child.school = d["school"]
        changed.append("school")
    if changed:
        child.save(update_fields=changed)
    n_dx = n_sv = 0
    for i, x in enumerate(d.get("diagnoses", [])):
        if post.get(f"use_dx_{i}"):
            Diagnosis.objects.create(child=child, name=x["name"], other_name=x.get("other", ""),
                                     date=x["date"] or None, source="family")
            n_dx += 1
    for i, x in enumerate(d.get("services", [])):
        if post.get(f"use_sv_{i}"):
            ServiceRecord.objects.create(child=child, kind=x["kind"], provider=x.get("provider", ""), start_date=x["start"] or None,
                                         end_date=x["end"] or None, sessions_per_week=x.get("sessions"), session_minutes=x.get("minutes"),
                                         end_reason=x.get("end_reason", ""), source="family", created_by=request.user)
            n_sv += 1
    lw = dict(LIVES_WITH).get(d.get("lives_with"), "")
    if d.get("lives_with") == "other" and d.get("lives_with_other"):
        lw = d["lives_with_other"]
    if post.get("use_notes"):
        lines = [f"يعيش مع: {lw}"] if lw else []
        lines += [f"{label} {d[k]}" for k, label in TEXT_FIELDS if d.get(k)]
        if lines:
            ChildNote.objects.create(child=child, author=request.user, visible_to_parent=False,
                                     text="من استمارة الأسرة:\n" + "\n".join(lines))
    intake.status, intake.reviewed_by, intake.reviewed_at = "reviewed", request.user, timezone.now()
    intake.save(update_fields=["status", "reviewed_by", "reviewed_at"])
    return n_dx, n_sv


def duplicates(child, d):
    """ما هو موجود في الملف أصلاً، حتى لا يُكرر."""
    have_dx = set(child.diagnoses.values_list("name", flat=True))
    have_sv = {(s.kind, s.start_date.isoformat() if s.start_date else "") for s in child.services.all()}
    return ([x["name"] in have_dx and x["name"] != "other" for x in d.get("diagnoses", [])],
            [(x["kind"], x["start"]) in have_sv for x in d.get("services", [])])
