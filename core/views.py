import json
from datetime import date, datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import decisions as DEC
from . import services as S
from . import permissions as P
from . import referrals as REF
from . import views_referrals as VREF
from .access import active_children_count, audit, get_child, platform_required, require_perm, requires, staff_required, upgrade_page, visible_children
from .forms import (BehaviorPlanForm, CenterAdminForm, CenterSettingsForm, ChildForm, DomainForm, IEPForm, StaffForm)
from .models import (ASSIST_LEVELS, CHAINING, DIRECTIONS, DISCIPLINES, SPEECH_LEVELS, UNITS, FUNCTIONS, GOAL_KINDS, INTERVAL_MEASURES, IOA_KINDS, MEASURES, PHASES, Assessment,
                     AssessmentItem, AuditLog, BehaviorPlan, BehaviorRecord, Branch, Center, Child, ChildNote, Goal, IEP,
                     IOARecord, MonthlyReport, PreferenceAssessment, FamilyGoal, FamilyPractice, FamilyEngagement, Session, Skill, SkillDomain, Target, TrialRecord, User, CommEvent, PREF_METHODS, PREF_CATEGORIES, StaffInvite, ParentInvite, FamilyIntake, PlanEvent, GoalProbe, ReferralLead)

TABS = [("info", "تفاصيل الطفل"), ("history", "السجل النمائي والخدمات"), ("prefs", "تقييم التفضيلات"), ("assessment", "تقييم المهارات"),
        ("skills", "خطة اكتساب المهارات"), ("behavior", "تسجيل وتقييم المشاكل السلوكية"), ("bip", "خطة خفض المشاكل السلوكية"),
        ("family", "تدريب الأسرة"), ("reports", "التقارير"), ("ioa", "اتفاق المراقبين"), ("notes", "التوصيات"),
        ("attendance", "الحضور والباقات")]
# ميزة الباقة التي يحتاجها كل قسم
TAB_FEATURE = {"attendance": "attendance", "assessment": "assessment", "behavior": "behavior", "bip": "behavior", "reports": "reports", "ioa": "ioa", "prefs": "assessment", "family": "parent_portal"}


@login_required
def home(request):
    u = request.user
    if u.is_parent:
        return redirect("parent_home")
    if u.is_platform and not request.center:
        return redirect("platform_home")
    if request.center and P.has_feature(request.center, "center_dashboard") and P.can(request, "dashboard_view"):
        return redirect("dashboard")
    return redirect("children")


# ================================================================ لوحة المركز
@staff_required
def dashboard(request):
    if not (P.has_feature(request.center, "center_dashboard") and P.can(request, "dashboard_view")):
        return redirect("children")
    k = S.center_kpis(request.center)
    _probe_alerts(request)
    return render(request, "core/dashboard.html", {"k": k, "nav": "dashboard"})


def _probe_alerts(request):
    if request.center and P.has_feature(request.center, "maintenance"):
        try:
            S.probe_alerts(request.center)
        except Exception:  # التنبيهات لا تعطّل الصفحة أبداً
            pass


@staff_required
def children_list(request):
    _probe_alerts(request)
    q = request.GET.get("q", "").strip()
    qs = visible_children(request).select_related("center", "intake")
    if q:
        import re
        cond = Q(name__icontains=q) | Q(code__icontains=q)
        m = re.fullmatch(r"(?:[A-Za-z0-9]{2,6}-)?C-?0*(\d{1,7})", q.replace(" ", ""), re.I)
        if m:
            cond |= Q(seq=int(m.group(1)))
        qs = qs.filter(cond)
    if request.GET.get("all") != "1":
        qs = qs.filter(is_active=True)
    if request.GET.get("mine") == "1":
        qs = qs.filter(therapists=request.user)
    mine = set(request.user.assigned_children.values_list("pk", flat=True))
    branches = Branch.objects.filter(center=request.center) if P.has_feature(request.center, "multi_branch") else []
    br = request.GET.get("branch", "")
    if branches and br.isdigit():
        qs = qs.filter(branch_id=int(br))
    kids = list(qs.select_related("branch"))
    # الأهداف النشطة تُعدّ بالأهداف الفرعية: كل هدف فرعي نشط يُحسب هدفاً
    per = {}
    for g in Goal.objects.filter(child__in=[c.pk for c in kids], status="active").prefetch_related("targets"):
        per[g.child_id] = per.get(g.child_id, 0) + S.goal_units([g])["active"]
    for c in kids:
        c.n_goals = per.get(c.pk, 0)
        c.is_mine = c.pk in mine
    return render(request, "core/children.html", {"children": kids, "q": q, "nav": "children",
                                                   "branches": branches, "br": br})


@requires("children_manage")
def child_edit(request, pk=None):
    child = get_child(request, pk) if pk else None
    if child and child.center_id != request.center.id:
        raise PermissionDenied("الطفل مشترك معكم من مركز آخر: بياناته الأساسية يعدّلها مركزه الأصلي.")
    lim = P.limit_children(request.center)
    if not child and lim is not None and active_children_count(request.center) >= lim:
        messages.error(request, f"وصلت لحد باقتك ({lim} طفل نشط). رقِّ الباقة أو عطّل ملف طفل غير نشط.")
        return redirect("children")
    form = ChildForm(request.POST or None, instance=child, center=request.center)
    quick = child is None and request.GET.get("full") != "1" and request.POST.get("full") != "1"
    if quick:
        return _child_quick(request, form)
    if request.method == "POST" and form.is_valid():
        c = form.save(commit=False)
        c.center = request.center
        c.save()
        partner_th = list(c.therapists.exclude(center=request.center)) if child else []
        form.save_m2m()
        if partner_th:  # أخصائيو المراكز الشريكة يبقون مسندين
            c.therapists.add(*partner_th)
        audit(request, "child_save", c)
        messages.success(request, "تم حفظ بيانات الطفل")
        return redirect("child", pk=c.pk)
    return render(request, "core/form_page.html", {"form": form, "title": "تعديل بيانات الطفل" if child else "إضافة طفل", "nav": "children", "back": "children"})


def _child_quick(request, form):
    """إضافة طفل بثلاث خانات، مع إرسال دعوة الأسرة لتكمل بقية البيانات في استمارتها."""
    from . import invites as I
    from .views_parents import find_parent, issue
    portal = P.has_feature(request.center, "parent_portal") and P.can(request, "parents_invite")
    ctx = {"form": form, "nav": "children", "portal": portal, "smtp_on": bool(settings.EMAIL_HOST),
           "relations": ParentInvite.RELATIONS}
    if request.method != "POST":
        return render(request, "core/child_quick.html", ctx)
    name = request.POST.get("guardian_name", "").strip()[:150]
    raw_phone = request.POST.get("guardian_phone", "").strip()
    phone, email = I.normalize_phone(raw_phone), request.POST.get("email", "").strip()[:254]
    via = request.POST.get("via") if request.POST.get("via") in ("whatsapp", "email", "link") else ""
    errors = []
    if raw_phone and not phone:
        errors.append("رقم الجوال غير صحيح. اكتبه مثل 05XXXXXXXX")
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        errors.append("البريد الإلكتروني غير صحيح")
    if via and not (phone or email):
        errors.append("لإرسال الدعوة اكتب جوال ولي الأمر أو بريده")
    if via == "whatsapp" and not phone or via == "email" and not email:
        errors.append("لا يوجد رقم جوال أو بريد لطريقة الإرسال المختارة")
    if not form.is_valid() or errors:
        ctx["errors"] = errors
        return render(request, "core/child_quick.html", ctx, status=400)
    c = form.save(commit=False)
    c.center, c.is_active = request.center, True
    c.guardian_name, c.guardian_phone = name or c.guardian_name, raw_phone or c.guardian_phone
    c.save()
    form.save_m2m()
    audit(request, "child_save", c)
    if not (via and portal):
        messages.success(request, "تمت إضافة الطفل")
        return redirect("child", pk=c.pk)
    existing = find_parent(request.center, phone, email)
    if existing:
        c.parents.add(existing)
        messages.success(request, f"تمت إضافة الطفل. لولي الأمر {existing.name} حساب في المركز، فرُبط بالطفل مباشرة.")
        return redirect("child", pk=c.pk)
    inv = ParentInvite.objects.create(center=request.center, child=c, name=name or "ولي الأمر", phone=phone, email=email,
                                      relation=request.POST.get("relation") if request.POST.get("relation") in dict(ParentInvite.RELATIONS) else "guardian",
                                      created_by=request.user)
    audit(request, "parent_invite_create", c, inv.name)
    return render(request, "core/invite_send.html", issue(request, inv, via))


@staff_required
def child_detail(request, pk):
    child = get_child(request, pk)
    # الأقسام المتاحة، وأقسام «المحترف» تظهر مقفلة في الباقة الأساسية (عنوانها وبدايتها فقط)
    tabs = []
    for k, l in TABS:
        f = TAB_FEATURE.get(k)
        if not f or P.has_feature(request.center, f):
            tabs.append((k, l, False))
        elif P.is_locked(request.center, f):
            tabs.append((k, l, True))
    tab = request.GET.get("tab", "skills")
    if tab not in {k for k, _, _ in tabs}:
        tab = "skills"
    lk = next((TAB_FEATURE[k] for k, _, locked in tabs if k == tab and locked), None)
    ctx = {"child": child, "tab": tab, "tabs": tabs, "nav": "children",
           "tab_locked": bool(lk), "lk_title": dict(TABS).get(tab) if lk else "",
           "lk_teaser": P.FEATURE_TEASERS.get(lk, "") if lk else "",
           "pref_due": S.preference_due(child) if P.has_feature(request.center, "assessment") else None,
           "others": visible_children(request).filter(is_active=True).only("id", "name"),
           "shares": child.shares.filter(is_active=True).select_related("center"),
           "partner": child.center_id != request.center.id,
           "intake": FamilyIntake.objects.filter(child=child).first()}
    if ctx["partner"]:
        ctx["my_staff"] = User.objects.filter(center=request.center, role__in=["therapist", "supervisor", "center_admin"], is_active=True)
        ctx["my_assigned"] = set(child.therapists.filter(center=request.center).values_list("pk", flat=True))
    if tab == "assessment":
        ctx.update(_assessment_ctx(child))
    elif tab == "skills":
        ctx.update(_skills_ctx(child))
    elif tab == "behavior":
        ctx.update(_behavior_ctx(request, child))
    elif tab == "bip":
        ctx["plans"] = child.behavior_plans.all()
    elif tab == "reports":
        ctx["reports"] = child.monthly_reports.all()
        ctx["initial_reports"] = child.initial_reports.select_related("approved_by")
        ctx["this_month"] = timezone.localdate().strftime("%Y-%m")
    elif tab == "ioa":
        ctx.update(_ioa_ctx(request, child))
    elif tab == "family":
        ctx["fam"] = S.family_metrics(child)
        ctx["fam_goals_all"] = child.family_goals.filter(is_active=False)[:20]
        ctx["plan_goals"] = child.goals.filter(status="active")
        ctx["today"] = timezone.localdate()
        from . import challenge as C
        cur = C.current(child)
        ctx["chal"] = C.state(cur) if cur else None
        ctx["chal_streak"] = C.streak(child)
        ctx["chal_hist"] = C.history(child)
        ctx["chal_suggest"] = [] if cur else C.suggest(child)
        ctx["chal_how"] = C.HOW_DEFAULT
        ctx["chal_goals"] = child.goals.exclude(status="paused")
    elif tab == "prefs":
        prefs = []
        from . import preferences as PF
        for a in child.preference_assessments.select_related("created_by")[:20]:
            prefs.append({"a": a, "r": PF.results(a)})
        ctx["prefs"] = prefs
        ctx["tools_key"] = f"abaad_tools_{child.pk}"
    elif tab == "history":
        from .views_history import history_ctx
        ctx.update(history_ctx(child))
    elif tab == "notes":
        ctx["notes"] = child.child_notes.select_related("author")
    elif tab == "attendance":
        from .views_attendance import tab_ctx
        ctx.update(tab_ctx(request, child))
    else:
        ctx["sessions"] = child.sessions.select_related("therapist")[:15]
        from .views_parents import parents_ctx
        ctx.update(parents_ctx(request, child))
    return render(request, "core/child.html", ctx)


# ---------------------------------------------------------------- التقييم
def _assessment_ctx(child):
    latest = child.assessments.first()
    unknown = []
    if latest:
        unknown = latest.items.filter(status="unknown").select_related("skill__domain")
    return {"assessments": child.assessments.all()[:10], "latest": latest, "unknown": unknown}


def _domains(center):
    return SkillDomain.objects.filter(Q(center=center) | Q(center__isnull=True)).prefetch_related("skills")


@requires("assessment_edit", feature="assessment")
def assessment_edit(request, pk, aid=None):
    child = get_child(request, pk)
    a = get_object_or_404(child.assessments, pk=aid) if aid else None
    disc = request.GET.get("d") if request.GET.get("d") in dict(DISCIPLINES) else (request.user.discipline or "aba")
    avail = set(_domains(request.center).values_list("discipline", flat=True))
    if disc not in avail:
        disc = "aba"
    domains = _domains(request.center).filter(discipline=disc)
    if request.method == "POST":
        with transaction.atomic():
            if not a:
                a = Assessment.objects.create(child=child, assessor=request.user,
                                              date=request.POST.get("date") or date.today())
            a.notes = request.POST.get("notes", "")
            a.save()
            for d in domains:
                for s in d.skills.all():
                    st = request.POST.get(f"s{s.id}")
                    if st in ("known", "unknown", "na"):
                        AssessmentItem.objects.update_or_create(assessment=a, skill=s, defaults={"status": st})
        audit(request, "assessment_save", child)
        messages.success(request, "تم حفظ التقييم. الفئات المكتملة تظهر في جدول «تقييم الطفل» والمهارات التي لا يعرفها جاهزة لتحويلها لأهداف.")
        return redirect(f"/children/{child.pk}/?tab=assessment")
    current = {i.skill_id: i.status for i in a.items.all()} if a else {}
    months = child.age_months
    rows = []
    for d in domains:
        # داخل كل مجال: من الفئة العمرية الأصغر للأكبر، والمهارات بلا عمر نمائي في الآخر
        ordered = sorted(d.skills.all(), key=lambda s: (s.age_min_months is None, s.age_min_months or 0, s.order, s.id))
        skills = [(s, current.get(s.id, "na"), s.below_age(months)) for s in ordered]
        done = sum(1 for _, st, _ in skills if st != "na")
        below = [x for x in skills if x[2]]
        below_todo = sum(1 for _, st, _ in below if st == "na")
        rows.append({"domain": d, "skills": skills, "done": done, "below": len(below), "below_todo": below_todo})
    return render(request, "core/assessment_form.html", {"child": child, "a": a, "rows": rows, "nav": "children",
                                                         "disc": disc, "discs": [(k, l) for k, l in DISCIPLINES if k in avail],
                                                         "months": months,
                                                         "below_todo": sum(r["below_todo"] for r in rows)})


# ---------------------------------------------------------------- المهارات
def _skills_ctx(child):
    goals = []
    for g in child.goals.prefetch_related("targets").select_related("skill"):
        goals.append({"g": g, "st": S.goal_status(g), "chart": S.goal_chart(g), "decs": DEC.goal_decisions(g),
                      "trows": S.target_rows(g), "pst": S.probe_status(g) if g.status == "mastered" and g.mastered_at else None})
    latest = child.assessments.first()
    unknown_skills = []
    if latest:
        have = set(child.goals.values_list("skill_id", flat=True))
        unknown_skills = [i.skill for i in latest.items.filter(status="unknown").select_related("skill__domain") if i.skill_id not in have]
        months = child.age_months
        for sk in unknown_skills:
            sk.below = sk.below_age(months)
        unknown_skills.sort(key=lambda sk: (sk.age_min_months is None, sk.age_min_months or 0))
    sessions = (child.sessions.select_related("therapist", "note_doc").annotate(n_blocks=Count("trials"))
                .filter(n_blocks__gt=0)[:15])
    bank = []
    for d in SkillDomain.objects.filter(Q(center=child.center) | Q(center__isnull=True)).prefetch_related("skills"):
        bank.append({"d": d, "skills": [{"id": s.pk, "name": s.name, "kind": s.kind, "unit": s.unit, "direction": s.direction,
                                         "targets": s.targets_hint} for s in d.skills.all()]})
    disc_used = sorted({x["g"].discipline for x in goals})
    gunits = S.goal_units([x["g"] for x in goals])
    return {"goals": goals, "iep": child.ieps.filter(is_active=True).first(), "iep_form": IEPForm(),
            "unknown_skills": unknown_skills, "phases": PHASES, "sessions": sessions, "goal_kinds": [k for k in GOAL_KINDS if k[0] != "assist"],
            "chaining": CHAINING, "disciplines": DISCIPLINES, "units": UNITS, "directions": DIRECTIONS,
            "assist_levels": ASSIST_LEVELS, "speech_levels": SPEECH_LEVELS, "bank": bank,
            "disc_used": [(k, l) for k, l in DISCIPLINES if k in disc_used], "gunits": gunits}


@require_POST
@requires("goals_manage")
def iep_create(request, pk):
    child = get_child(request, pk)
    form = IEPForm(request.POST)
    if form.is_valid():
        child.ieps.update(is_active=False)
        iep = form.save(commit=False)
        iep.child = child
        iep.save()
        child.goals.filter(iep__isnull=True).update(iep=iep)
        audit(request, "iep_create", child)
        messages.success(request, "تم إنشاء الخطة الفردية")
    else:
        messages.error(request, "تحقق من تواريخ الخطة: " + "; ".join(e for errs in form.errors.values() for e in errs))
    return redirect(f"/children/{child.pk}/?tab=skills")


@require_POST
@requires("goals_manage")
def goal_create(request, pk):
    child = get_child(request, pk)
    skill = Skill.objects.filter(Q(domain__center=request.center) | Q(domain__center__isnull=True),
                                 pk=request.POST.get("skill") or request.POST.get("bank_skill") or 0).first()
    title = request.POST.get("title", "").strip() or (skill.name if skill else "")
    if not title:
        messages.error(request, "اكتب نص الهدف")
        return redirect(f"/children/{child.pk}/?tab=skills")
    steps = [x.strip() for x in request.POST.get("targets", "").splitlines() if x.strip()]
    kind = request.POST.get("kind") if request.POST.get("kind") in dict(GOAL_KINDS) else "dtt"
    if kind == "assist":  # مستويات المساعدة أُوقفت: تُسجَّل الأهداف بالمحاولات المنفصلة (+ − P+ P−)
        kind = "dtt"
    if kind == "ta" and not P.has_feature(request.center, "task_analysis"):
        return upgrade_page(request, "task_analysis")
    if kind == "ta" and len(steps) < 2:
        messages.error(request, "تحليل المهمة يحتاج خطوتين على الأقل، كل خطوة في سطر")
        return redirect(f"/children/{child.pk}/?tab=skills")
    chaining = request.POST.get("chaining") if kind == "ta" and request.POST.get("chaining") in dict(CHAINING) else "total"
    try:
        mastery_pct = min(100, max(1, int(request.POST.get("mastery_pct") or 80)))
        mastery_sessions = min(20, max(1, int(request.POST.get("mastery_sessions") or 3)))
    except ValueError:
        mastery_pct, mastery_sessions = 80, 3
    tp = request.POST.get("trials_planned", "10")
    extra_tp = {"trials_planned": int(tp) if tp in ("5", "10") else None}
    disc = request.POST.get("discipline")
    if disc not in dict(DISCIPLINES):
        disc = (skill.domain.discipline if skill else "") or request.user.discipline or "aba"
    extra = {"discipline": disc, **extra_tp}
    if kind == "num":
        try:
            extra["target_value"] = float(request.POST.get("target_value") or "")
        except ValueError:
            messages.error(request, "القياس الرقمي يحتاج قيمة مستهدفة (مثلاً 30 ثانية أو 10 أمتار)")
            return redirect(f"/children/{child.pk}/?tab=skills")
        extra["unit"] = request.POST.get("unit") if request.POST.get("unit") in dict(UNITS) else ""
        extra["direction"] = "down" if request.POST.get("direction") == "down" else "up"
        mastery_pct = 100  # الإتقان = الوصول للقيمة المستهدفة
    elif kind == "assist":
        try:
            extra["assist_target"] = min(5, max(1, int(request.POST.get("assist_target") or 5)))
        except ValueError:
            extra["assist_target"] = 5
    if request.POST.get("speech_level") in dict(SPEECH_LEVELS):
        extra["speech_level"] = request.POST["speech_level"]
    g = Goal.objects.create(child=child, iep=child.ieps.filter(is_active=True).first(), skill=skill, title=title, kind=kind,
                            chaining=chaining, mastery_pct=mastery_pct, mastery_sessions=mastery_sessions, created_by=request.user,
                            **extra)
    for i, t in enumerate(steps):
        Target.objects.create(goal=g, title=t[:300], order=i)
    audit(request, "goal_create", g)
    messages.success(request, "تمت إضافة الهدف")
    return redirect(f"/children/{child.pk}/?tab=skills#g{g.pk}")


@require_POST
@requires("goals_manage")
def goal_update(request, gid):
    g = get_object_or_404(Goal, pk=gid, child__in=visible_children(request))
    act = request.POST.get("action")
    if act == "phase" and request.POST.get("phase") in dict(PHASES):
        g.phase = request.POST["phase"]
    elif act == "master":
        g.status, g.mastered_at, g.phase = "mastered", timezone.localdate(), "maintenance"
        g.targets.filter(status="active").update(status="mastered", mastered_at=g.mastered_at)
    elif act == "activate":
        g.status, g.mastered_at = "active", None
    elif act == "pause":
        g.status = "paused"
    elif act == "trials":
        tp = request.POST.get("trials_planned")
        g.trials_planned = int(tp) if tp in ("5", "10") else None
    elif act == "level" and request.POST.get("speech_level") in dict(SPEECH_LEVELS):
        g.speech_level = request.POST["speech_level"]
    elif act in ("target_master", "target_activate"):
        t = get_object_or_404(g.targets, pk=request.POST.get("target") or 0)
        t.status, t.mastered_at = ("mastered", timezone.localdate()) if act == "target_master" else ("active", None)
        t.save(update_fields=["status", "mastered_at"])
    elif act == "add_targets":
        have = set(g.targets.values_list("title", flat=True))
        n = g.targets.count()
        new = []
        for x in request.POST.get("targets", "").splitlines():
            x = x.strip()[:300]
            if x and x not in have and x not in new:
                new.append(x)
        for i, t in enumerate(new[:100]):
            Target.objects.create(goal=g, title=t, order=n + i)
        messages.success(request, f"أُضيف {len(new)} هدف فرعي" if new else "لا توجد أهداف فرعية جديدة")
    elif act == "delete" and P.can(request, "goals_delete"):
        audit(request, "goal_delete", g)
        cid = g.child_id
        g.delete()
        messages.success(request, "تم حذف الهدف")
        return redirect(f"/children/{cid}/?tab=skills")
    g.save()
    audit(request, "goal_" + (act or ""), g)
    nxt = request.POST.get("next") or ""
    if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt:
        return redirect(nxt)
    return redirect(f"/children/{g.child_id}/?tab=skills#g{g.pk}")


@requires("sessions_record", feature="live_session")
def live_session(request, pk):
    child = get_child(request, pk)
    sess, existing = None, []
    if request.GET.get("session"):
        if not str(request.GET["session"]).isdigit():
            return redirect(f"/children/{child.pk}/live/")
        sess = get_object_or_404(Session, pk=int(request.GET["session"]), child=child)
        if not _can_edit_session(request, sess):
            raise PermissionDenied
        for r in sess.trials.select_related("goal", "target"):
            seq = r.sequence.split() if r.sequence else (["+"] * r.correct + ["-"] * r.incorrect + ["P+"] * r.prompted_correct + ["P-"] * r.prompted_incorrect)
            existing.append({"goal": r.goal_id, "target": r.target_id, "phase": r.phase, "seq": seq,
                             "title": r.goal.title + (" — " + r.target.title if r.target else "")})
    goal_qs = child.goals.filter(status__in=["active", "mastered"])
    if existing:
        goal_qs = child.goals.filter(Q(status__in=["active", "mastered"]) | Q(pk__in=[e["goal"] for e in existing]))
    used_targets = {e["target"] for e in existing if e["target"]}
    maint = P.has_feature(request.center, "maintenance")
    goals = [{"id": g.id, "title": g.title, "phase": g.phase, "chart": S.goal_chart(g), "kind": g.kind,
              "chaining": g.get_chaining_display() if g.kind == "ta" else "",
              "discipline": g.get_discipline_display(), "unit": g.get_unit_display() if g.unit else "",
              "direction": g.direction, "target_value": g.target_value, "assist_target": g.assist_target,
              "level": g.get_speech_level_display() if g.speech_level else "",
              "trials": g.trials_planned if g.kind in ("dtt", "assist") else None,
              "probe": _live_probe(g) if maint else None,
              "targets": [{"id": t.id, "title": t.title} for t in g.targets.all()
                          if g.kind == "ta" or t.status == "active" or t.id in used_targets]}
             for g in goal_qs.prefetch_related("targets", "probes").distinct()]
    session_data = None
    if sess:
        session_data = {"id": sess.pk, "started_at": int(sess.started_at.timestamp() * 1000), "location": sess.location,
                        "notes": sess.notes, "blocks": existing,
                        "label": timezone.localtime(sess.started_at).strftime("%Y-%m-%d %H:%M")}
    return render(request, "core/live.html", {"child": child, "goals": goals, "phases": PHASES, "sess": sess,
                                              "assist_levels": [{"v": v, "l": l} for v, l in ASSIST_LEVELS],
                                              "session_data": session_data,
                                              "tools_key": f"abaad_tools_{child.pk}",
                                              "board_cards": _board_cards(request, child)})


def _board_cards(request, child):
    if not P.has_feature(request.center, "session_tools"):
        return []
    from .views_board import board_for, cards_json
    b = board_for(child)
    return {"cols": b.cols, "cards": cards_json(b)}


def _live_probe(g):
    """للهدف المتقن: الاختبار المستحق الآن وخيارات التعميم، لتسجيلها من الجلسة الحية."""
    if g.status != "mastered" or not g.mastered_at:
        return None
    st = S.probe_status(g)
    due = st["due"]
    return {"due": due["kind"] if due else "", "due_label": dict(GoalProbe.KINDS)[due["kind"]] if due else "",
            "dims": [{"k": d["k"], "label": d["label"], "state": d["state"]} for d in st["dims"]]}


def _save_probe(request, sess, g, rec, choice):
    """يحوّل كتلة الجلسة لهدف متقن إلى اختبار احتفاظ أو تعميم."""
    if g.status != "mastered" or not choice or not rec.total:
        return None
    kind, _, dim = str(choice).partition(":")
    if kind not in dict(GoalProbe.KINDS) or (kind == "gen") != bool(dim) or (dim and dim not in dict(GoalProbe.GEN_DIMS)):
        return None
    pct = round(rec.pct, 1)
    p = GoalProbe.objects.create(goal=g, session=sess, kind=kind, dimension=dim if kind == "gen" else "",
                                 date=timezone.localtime(sess.started_at).date(), correct=rec.correct, total=rec.total,
                                 pct=pct, passed=pct >= g.mastery_pct, recorded_by=request.user)
    if not p.passed:
        S.probe_failed_alert(g, p)
    return p


def _can_edit_session(request, sess):
    """صاحب الجلسة يعدّلها، ومن يملك صلاحية إدارة الأهداف (المشرف ومدير المركز) يعدّل أي جلسة."""
    return sess.therapist_id == request.user.pk or P.can(request, "goals_manage")


@require_POST
@requires("sessions_record", feature="live_session")
def live_save(request, pk):
    child = get_child(request, pk)
    try:
        data = json.loads(request.body)
    except ValueError:
        return JsonResponse({"ok": False, "error": "bad json"}, status=400)
    with transaction.atomic():
        recorded_at = None
        if data.get("session"):
            sid = str(data["session"])
            sess = Session.objects.select_for_update().filter(pk=int(sid), child=child).first() if sid.isdigit() else None
            if not sess:
                return JsonResponse({"ok": False, "error": "session not found"}, status=404)
            if not _can_edit_session(request, sess):
                return JsonResponse({"ok": False, "error": "forbidden"}, status=403)
            first = sess.trials.order_by("recorded_at").first()
            recorded_at = first.recorded_at if first else sess.started_at
            sess.trials.all().delete()
            sess.probes.all().delete()
            sess.location = data.get("location") or sess.location
            sess.notes = (data.get("notes") or "")[:5000]
            sess.ended_at = timezone.now()
            sess.save(update_fields=["location", "notes", "ended_at"])
            action = "session_edit"
        else:
            sess = Session.objects.create(child=child, therapist=request.user, location=data.get("location") or "center",
                                          notes=(data.get("notes") or "")[:5000], ended_at=timezone.now())
            action = "session_save"
        if data.get("started_at") and action == "session_save":
            try:
                sess.started_at = datetime.fromtimestamp(int(data["started_at"]) / 1000, tz=timezone.get_current_timezone())
                sess.save(update_fields=["started_at"])
            except (TypeError, ValueError):
                pass
        n = 0
        n_comm = 0
        for b in data.get("blocks", []):
            g = child.goals.filter(pk=b.get("goal")).first()
            if not g:
                continue
            raw = [str(s) for s in b.get("seq", []) if s]
            phase = b.get("phase") if b.get("phase") in dict(PHASES) else g.phase
            counts = S.score_sequence(g, raw, phase)
            if not counts:
                continue
            target = None if g.kind == "ta" else g.targets.filter(pk=b.get("target") or 0).first()
            rec = TrialRecord(session=sess, goal=g, target=target, phase=phase, recorded_by=request.user,
                              level=g.speech_level, **counts)
            if recorded_at:
                rec.recorded_at = recorded_at
            rec.save()
            n += 1
            if b.get("probe") and P.has_feature(request.center, "maintenance"):
                _save_probe(request, sess, g, rec, b.get("probe"))
        # ضغطات لوحة التواصل في هذه الجلسة
        comm = data.get("comm") if isinstance(data.get("comm"), list) else []
        board = getattr(child, "comm_board", None) if comm else None
        for e in comm[:2000]:
            if not isinstance(e, dict):
                continue
            card = board.cards.filter(pk=e.get("card") or 0).first() if board else None
            label = (str(e.get("label") or (card.label if card else ""))).strip()[:60]
            if not label:
                continue
            ev = CommEvent(child=child, session=sess, card=card, label=label, independent=bool(e.get("independent", True)),
                           recorded_by=request.user)
            try:
                ev.at = datetime.fromtimestamp(int(e["t"]) / 1000, tz=timezone.get_current_timezone())
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                pass
            ev.save()
            n_comm += 1
        fam = data.get("family") if isinstance(data.get("family"), dict) else None
        if fam and P.has_feature(request.center, "parent_portal") and fam.get("rated"):
            def score(k):
                try:
                    return min(5, max(1, int(fam.get(k))))
                except (TypeError, ValueError):
                    return 3
            FamilyEngagement.objects.update_or_create(session=sess, defaults={
                "child": child, "date": timezone.localtime(sess.started_at).date(), "attended": bool(fam.get("attended")),
                "participation": score("participation"), "homework": score("homework"),
                "notes": str(fam.get("notes") or "")[:500], "recorded_by": request.user})
    audit(request, action, child, f"{n} blocks, {n_comm} board taps")
    if n and action == "session_save":
        from . import notify as N
        N.later(N.send_session_summary, sess)
    if n and not data.get("session"):
        try:
            from .attendance import auto_attend
            if P.has_feature(request.center, "attendance"):
                auto_attend(sess)
        except Exception:
            pass
    return JsonResponse({"ok": True, "session": sess.pk, "blocks": n, "comm": n_comm,
                         "probes": [{"goal": p.goal.title, "kind": p.get_kind_display(), "pct": p.pct, "passed": p.passed}
                                    for p in sess.probes.select_related("goal")]})


# ---------------------------------------------------------------- السلوك
def _behavior_ctx(request, child):
    recs = child.behavior_records.select_related("recorded_by")
    names = sorted(set(recs.values_list("behavior", flat=True)) | set(child.behavior_plans.values_list("behavior", flat=True))
                   | set(child.behavior_plans.exclude(replacement_name="").values_list("replacement_name", flat=True)))
    sel = request.GET.get("b") or (names[0] if names else "")
    flt = request.GET.get("f", "")
    log = recs.filter(behavior=flt) if flt else recs
    charts = []
    for name in names:
        br = recs.filter(behavior=name)
        for m in sorted(set(br.values_list("measure", flat=True)) - {"abc"}):
            bd = S.behavior_daily(br.filter(phase="baseline"), m)
            idd = S.behavior_daily(br.filter(phase="intervention"), m)
            pts = sorted([(x, 0, v) for x, v in bd] + [(x, 1, v) for x, v in idd])
            charts.append({"name": name, "measure": m, "mlabel": dict(MEASURES)[m], "unit": S.UNIT[m],
                           "labels": [str(x) for x, _, _ in pts], "values": [v for _, _, v in pts],
                           "baseline": [v if ph == 0 else None for _, ph, v in pts],
                           "intervention": [v if ph == 1 else None for _, ph, v in pts]})
    fba, top = S.fba_text(recs.filter(behavior=sel, phase="baseline")) if sel else (None, [])
    targets = []
    for p in child.behavior_plans.all():
        pr = recs.filter(behavior=p.behavior)
        targets.append({"p": p, "phase": S.behavior_phase_for(child, p.behavior),
                        "n_base": pr.filter(phase="baseline").count(), "n_int": pr.filter(phase="intervention").count(),
                        "n_abc": pr.filter(measure="abc").count()})
    phase_map = {n: S.behavior_phase_for(child, n) for n in names}
    return {"names": names, "sel": sel, "log": log[:200], "flt": flt, "charts": charts, "fba": fba, "targets": targets,
            "phase_map": phase_map, "sel_phase": phase_map.get(sel, "baseline"),
            "measures": MEASURES, "antecedents": list(S.ANTECEDENTS), "consequences": list(S.CONSEQUENCES),
            "preset_measure": request.GET.get("m", "freq"),
            "severity_levels": [(1, "خفيفة"), (2, "بسيطة"), (3, "متوسطة"), (4, "شديدة"), (5, "شديدة جداً")]}


@require_POST
@requires("sessions_record", feature="behavior")
def behavior_save(request, pk):
    child = get_child(request, pk)
    try:
        d = json.loads(request.body)
    except ValueError:
        return JsonResponse({"ok": False}, status=400)
    name = (d.get("behavior") or "").strip()[:200]
    m = d.get("measure")
    if not name or m not in dict(MEASURES):
        return JsonResponse({"ok": False, "error": "حدد السلوك وطريقة التسجيل"}, status=400)

    def num(k):
        try:
            return float(d.get(k) or 0)
        except (TypeError, ValueError):
            return 0.0
    phase = d.get("phase") if d.get("phase") in ("baseline", "intervention") else S.behavior_phase_for(child, name)
    if m == "abc" and phase != "baseline":
        return JsonResponse({"ok": False, "error": "تسجيل ABC متاح قبل التدخل فقط"}, status=400)
    r = BehaviorRecord(child=child, behavior=name, measure=m, phase=phase, value=num("value"), observation_minutes=num("minutes"),
                       intervals_total=int(num("int_total")), intervals_yes=int(num("int_yes")),
                       antecedent=(d.get("antecedent") or "")[:300], consequence=(d.get("consequence") or "")[:300],
                       setting=(d.get("setting") or "")[:200], notes=(d.get("notes") or "")[:2000], recorded_by=request.user,
                       severity=int(num("severity")) if 1 <= num("severity") <= 5 else None, injury=bool(d.get("injury")))
    if m in INTERVAL_MEASURES:
        if not r.intervals_total or r.intervals_yes > r.intervals_total:
            return JsonResponse({"ok": False, "error": "حدد الفواصل"}, status=400)
        r.value = round(r.intervals_yes * 100 / r.intervals_total, 1)
    if m == "lat":
        lats = [x for x in (d.get("latencies") or []) if isinstance(x, (int, float)) and 0 <= x < 36000]
        if lats:
            r.value, r.intervals_total = round(sum(lats) / len(lats), 1), len(lats)
        elif r.value <= 0:
            return JsonResponse({"ok": False, "error": "سجّل محاولة كمون واحدة على الأقل"}, status=400)
    if m == "abc":
        r.value = 1
    r.save()
    # لكل سلوك مستهدف خطة خاصة به: أول تسجيل لسلوك جديد ينشئ مسودة خطته
    plan = child.behavior_plans.filter(behavior=name).first()
    parent = S.replacement_plan(child, name) if not plan else None
    if parent:  # سلوك بديل مقاس لخطة قائمة: لا يُنشئ خطة خفض خاصة به
        audit(request, "behavior_save", child, name)
        return JsonResponse({"ok": True, "id": r.pk, "plan": parent.pk, "phase": phase, "replacement": True})
    if not plan:
        plan = BehaviorPlan.objects.create(child=child, behavior=name, measure=m if m != "abc" else "freq", updated_by=request.user)
        audit(request, "bip_auto_create", name)
    if phase == "intervention" and not plan.intervention_start:
        plan.intervention_start = timezone.localdate()
        plan.save(update_fields=["intervention_start"])
    audit(request, "behavior_save", child, name)
    return JsonResponse({"ok": True, "id": r.pk, "plan": plan.pk, "phase": phase})


@require_POST
@staff_required
def behavior_delete(request, rid):
    r = get_object_or_404(BehaviorRecord, pk=rid, child__in=visible_children(request))
    if not (P.can(request, "records_delete_any") or r.recorded_by_id == request.user.id):
        raise PermissionDenied
    cid = r.child_id
    audit(request, "behavior_delete", r.behavior)
    r.delete()
    return redirect(f"/children/{cid}/?tab=behavior")


# ---------------------------------------------------------------- خطة خفض السلوك
@requires(feature="behavior")
def bip_edit(request, pk, plan_id=None):
    child = get_child(request, pk)
    plan = get_object_or_404(child.behavior_plans, pk=plan_id) if plan_id else None
    if not plan:
        want = (request.POST.get("behavior") or request.GET.get("b") or "").strip()
        existing = child.behavior_plans.filter(behavior=want).first() if want else None
        if existing:
            if request.method == "POST":
                messages.error(request, f"للسلوك «{want}» خطة خاصة به بالفعل. هذه خطته.")
            return redirect("bip_edit", pk=child.pk, plan_id=existing.pk)
    approver = P.can_approve(request)
    if request.method == "POST" or not plan:
        require_perm(request, "bip_edit")
    locked = bool(plan and plan.status == "approved" and not approver) or not P.can(request, "bip_edit")
    if request.method == "POST":
        act = request.POST.get("action", "save")
        if act == "delete":
            if plan and (approver or plan.status == "draft"):
                audit(request, "bip_delete", plan.behavior)
                plan.delete()
                messages.success(request, "تم حذف الخطة")
            return redirect(f"/children/{child.pk}/?tab=bip")
        if locked:
            messages.error(request, "الخطة معتمدة، لا يعدّلها إلا المشرف")
            return redirect("bip_edit", pk=child.pk, plan_id=plan.pk)
        old_name = plan.behavior if plan else None
        form = BehaviorPlanForm(request.POST, instance=plan, child=child)
        if form.is_valid():
            p = form.save(commit=False)
            if old_name and p.behavior != old_name:
                child.behavior_records.filter(behavior=old_name).update(behavior=p.behavior)
            p.child = child
            p.functions = ",".join(form.cleaned_data.get("fn") or [])
            p.updated_by = request.user
            if act == "pull_baseline":
                s = S.baseline_summary(child, p.behavior, p.measure)
                if s:
                    p.baseline_summary = s
                    messages.success(request, "✓ سُحب خط الأساس من بيانات التسجيل")
                else:
                    messages.error(request, "لا توجد تسجيلات «قبل التدخل» لهذا السلوك بنفس طريقة القياس")
            elif act == "start_intervention":
                if p.intervention_start:
                    messages.info(request, f"بدأ التدخل بالفعل في {p.intervention_start}")
                else:
                    p.intervention_start = timezone.localdate()
                    messages.success(request, "✓ بدأ التدخل اليوم. كل تسجيلات هذا السلوك من الآن تُحسب «بعد التدخل».")
            elif act == "suggest_fba":
                from . import bip_tools as T
                txt, top = S.fba_text(child.behavior_records.filter(behavior=p.behavior, phase="baseline"))
                hyp = T.function_hypothesis(p) if p.pk else None
                if hyp:
                    p.fba_summary = ((txt + "\n") if txt else "") + hyp["text"]
                    p.functions = ",".join(hyp["top"])
                    messages.success(request, f"✓ اقتُرحت الوظيفة ({hyp['label']})")
                elif txt:
                    p.fba_summary, p.functions = txt, ",".join(top)
                    messages.success(request, "✓ اقتُرحت الوظيفة من سجلات ABC")
                else:
                    messages.error(request, "لا توجد سجلات ABC ولا استبيان وظيفي لهذا السلوك")
            if act == "approve" and approver:
                p.status, p.approved_by, p.approved_at = "approved", request.user, timezone.now()
                messages.success(request, "✓ اعتُمدت الخطة")
            elif act == "approve":
                messages.error(request, "الاعتماد للمشرف أو مدير المركز. حُفظت الخطة كمسودة.")
                if p.status == "approved":
                    p.status, p.approved_by, p.approved_at = "draft", None, None
            else:
                if p.status == "approved":
                    p.status, p.approved_by, p.approved_at = "draft", None, None
                if act == "save":
                    messages.success(request, "✓ حُفظت الخطة")
            p.save()
            audit(request, "bip_" + act, p.behavior)
            return redirect("bip_edit", pk=child.pk, plan_id=p.pk)
    else:
        form = BehaviorPlanForm(instance=plan, child=child, initial={"behavior": request.GET.get("b", "")} if not plan else None)
    if locked:
        for f in form.fields.values():
            f.disabled = True
    names = sorted(set(child.behavior_records.values_list("behavior", flat=True)))
    fns = plan.function_list if plan else []
    from . import bip_library as LIB
    sugg = LIB.for_plan(fns)
    from . import bip_tools as T
    extra = {}
    if plan:
        extra = {"hyp": T.function_hypothesis(plan), "scatter": T.scatterplot(plan), "fid": T.fidelity_summary(plan),
                 "events": plan.events.select_related("created_by"), "questionnaires": plan.questionnaires.all()[:10],
                 "fid_items": T.fidelity_items(plan), "event_kinds": PlanEvent.KINDS,
                 "phase_labels": ["تعديل التدخل", "تخفيف جدول التعزيز", "المحافظة", "التعميم", "المتابعة"],
                 "event_labels": ["تغيير دواء", "مرض", "إجازة أو غياب", "تغيير الأخصائي", "تغيير في البيت"]}
    return render(request, "core/bip.html", {"child": child, "plan": plan, "form": form, "names": names, "locked": locked,
                                             "chart": S.plan_chart(plan) if plan else None, "sugg": sugg, "nav": "children", **extra})


@requires(feature="behavior")
def bip_print(request, pk, plan_id):
    child = get_child(request, pk)
    plan = get_object_or_404(child.behavior_plans, pk=plan_id)
    fn = dict(FUNCTIONS)
    return render(request, "core/bip_print.html", {"child": child, "p": plan, "chart": S.plan_chart(plan),
                                                   "fns": "، ".join(fn[f] for f in plan.function_list), "today": timezone.localdate()})


# ---------------------------------------------------------------- التقارير
@requires("reports_edit", feature="reports")
def report_edit(request, pk):
    child = get_child(request, pk)
    try:
        month = datetime.strptime(request.GET.get("month") or request.POST.get("month"), "%Y-%m").date()
    except (TypeError, ValueError):
        month = timezone.localdate().replace(day=1)
    rep = child.monthly_reports.filter(month=month).first()
    if request.method == "POST":
        act = request.POST.get("action")
        approver = P.can_approve(request)
        if rep and rep.status == "approved" and not approver:
            messages.error(request, "التقرير معتمد، لا يعدّله إلا المشرف")
        elif act == "regenerate":
            content = S.draft_monthly_report(child, month)
            rep, _ = MonthlyReport.objects.update_or_create(child=child, month=month, defaults={"content": content, "created_by": request.user, "status": "draft"})
            messages.success(request, "تم توليد مسودة جديدة من البيانات")
        else:
            rep, _ = MonthlyReport.objects.get_or_create(child=child, month=month, defaults={"content": "", "created_by": request.user})
            rep.content = request.POST.get("content", "")
            if act == "approve" and approver:
                rep.status, rep.approved_by, rep.approved_at = "approved", request.user, timezone.now()
                messages.success(request, "✓ اعتُمد التقرير")
            else:
                rep.status, rep.approved_by, rep.approved_at = "draft", None, None
                messages.success(request, "✓ حُفظت المسودة")
            rep.save()
        audit(request, "report_" + (act or "save"), child, month.strftime("%Y-%m"))
        return redirect(f"/children/{child.pk}/report/?month={month.strftime('%Y-%m')}")
    content = rep.content if rep else S.draft_monthly_report(child, month)
    return render(request, "core/report.html", {"child": child, "rep": rep, "content": content, "month": month, "nav": "children"})


@requires(feature="reports")
def report_print(request, pk):
    child = get_child(request, pk)
    month = datetime.strptime(request.GET.get("month"), "%Y-%m").date()
    rep = get_object_or_404(child.monthly_reports, month=month)
    return render(request, "core/report_print.html", {"child": child, "rep": rep, "today": timezone.localdate()})


@staff_required
def progress_print(request, pk):
    if not P.has_feature(request.center, "progress_report"):
        return upgrade_page(request, "progress_report")
    child = get_child(request, pk)
    goals = [{"g": g, "st": S.goal_status(g), "chart": S.goal_chart(g)} for g in child.goals.all()]
    return render(request, "core/progress_print.html", {"child": child, "goals": goals, "iep": child.ieps.filter(is_active=True).first(),
                                                        "today": timezone.localdate()})


@requires(feature="family_report")
def family_report(request, pk):
    child = get_child(request, pk)
    days = 90 if request.GET.get("days") == "90" else 30
    return render(request, "core/family_report.html", {"child": child, "f": S.family_summary(child, days), "today": timezone.localdate()})


# ---------------------------------------------------------------- اتفاق المراقبين
def _ioa_ctx(request, child):
    recs = list(child.ioa_records.select_related("goal", "primary_observer", "secondary_observer")[:100])
    staff = User.objects.filter(center=request.center, is_active=True).exclude(role="parent")
    names = sorted(set(child.behavior_records.values_list("behavior", flat=True)) | set(child.behavior_plans.values_list("behavior", flat=True)))
    return {"ioa": recs, "ioa_sum": S.ioa_summary(recs), "ioa_kinds": IOA_KINDS, "ioa_goals": child.goals.exclude(status="paused"),
            "ioa_staff": staff, "names": names}


@require_POST
@requires("sessions_record", feature="ioa")
def ioa_save(request, pk):
    child = get_child(request, pk)
    kind = request.POST.get("kind")
    if kind not in dict(IOA_KINDS):
        messages.error(request, "اختر طريقة الحساب")
        return redirect(f"/children/{child.pk}/?tab=ioa")

    def fnum(k):
        try:
            return float(request.POST.get(k)) if request.POST.get(k) not in (None, "") else None
        except ValueError:
            return None
    goal = child.goals.filter(pk=request.POST.get("goal") or 0).first()
    behavior = (request.POST.get("behavior") or "").strip()[:200]
    if not goal and not behavior:
        messages.error(request, "حدد الهدف أو السلوك")
        return redirect(f"/children/{child.pk}/?tab=ioa")
    rec = IOARecord(child=child, kind=kind, goal=goal, behavior="" if goal else behavior, primary_observer=request.user,
                    secondary_observer=User.objects.filter(center=request.center, pk=request.POST.get("secondary") or 0).exclude(role="parent").first(),
                    secondary_name=(request.POST.get("secondary_name") or "").strip()[:150],
                    primary_data=(request.POST.get("primary_data") or "")[:1000], secondary_data=(request.POST.get("secondary_data") or "")[:1000],
                    primary_value=fnum("primary_value"), secondary_value=fnum("secondary_value"),
                    notes=(request.POST.get("notes") or "")[:2000])
    try:
        rec.date = datetime.strptime(request.POST.get("date"), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        rec.date = timezone.localdate()
    try:
        rec.agreement = S.compute_ioa(kind, rec.primary_data, rec.secondary_data, rec.primary_value, rec.secondary_value)
    except ValueError as e:
        messages.error(request, str(e))
        return redirect(f"/children/{child.pk}/?tab=ioa")
    if not rec.secondary_observer and not rec.secondary_name:
        messages.error(request, "حدد المراقب الثاني")
        return redirect(f"/children/{child.pk}/?tab=ioa")
    rec.save()
    audit(request, "ioa_save", child, f"{rec.agreement}%")
    messages.success(request, f"✓ نسبة الاتفاق {rec.agreement}%" + ("" if rec.agreement >= 80 else " — أقل من 80%، راجع تعريف السلوك أو طريقة التسجيل مع الفريق"))
    return redirect(f"/children/{child.pk}/?tab=ioa")


# ---------------------------------------------------------------- تدريب الأسرة
@require_POST
@requires("goals_manage", feature="parent_portal")
def family_goal_save(request, pk):
    child = get_child(request, pk)
    act = request.POST.get("action", "add")
    if act == "add":
        title = (request.POST.get("title") or "").strip()[:300]
        if not title:
            messages.error(request, "اكتب الهدف المنزلي")
            return redirect(f"/children/{child.pk}/?tab=family")
        try:
            target = min(21, max(1, int(request.POST.get("target_per_week") or 5)))
        except ValueError:
            target = 5
        fg = FamilyGoal.objects.create(child=child, title=title, how_to=(request.POST.get("how_to") or "")[:3000], target_per_week=target,
                                       goal=child.goals.filter(pk=request.POST.get("goal") or 0).first(), created_by=request.user)
        audit(request, "family_goal_add", child, fg.title)
        messages.success(request, "✓ أُسند الهدف للأسرة، ويظهر الآن في بوابة ولي الأمر")
    else:
        fg = get_object_or_404(child.family_goals, pk=request.POST.get("fg"))
        if act == "toggle":
            fg.is_active = not fg.is_active
            fg.save(update_fields=["is_active"])
        elif act == "delete":
            fg.delete()
        audit(request, "family_goal_" + act, child, fg.title)
    return redirect(f"/children/{child.pk}/?tab=family")


@require_POST
@requires("sessions_record", feature="parent_portal")
def family_engagement_save(request, pk):
    child = get_child(request, pk)

    def score(k):
        try:
            return min(5, max(1, int(request.POST.get(k))))
        except (TypeError, ValueError):
            return 3
    try:
        d = datetime.strptime(request.POST.get("date"), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        d = timezone.localdate()
    FamilyEngagement.objects.create(child=child, date=d, attended=bool(request.POST.get("attended")), participation=score("participation"),
                                    homework=score("homework"), notes=(request.POST.get("notes") or "")[:500], recorded_by=request.user)
    audit(request, "family_engagement", child)
    messages.success(request, "✓ حُفظ تقييم تفاعل الأسرة")
    return redirect(f"/children/{child.pk}/?tab=family")


@requires("sessions_record", feature="assessment")
def pref_new(request, pk):
    from . import preferences as PF
    child = get_child(request, pk)
    method = request.GET.get("method")
    if method not in dict(PREF_METHODS):
        methods = [(k, dict(PREF_METHODS)[k], PF.METHOD_INFO[k][0], PF.METHOD_INFO[k][1]) for k in PF.METHOD_ORDER]
        return render(request, "core/pref_choose.html", {"child": child, "nav": "children", "methods": methods})
    if method == "raisd":
        return pref_raisd(request, child)
    # العناصر المبدئية: من مقابلة ولي الأمر المختارة، وإلا من آخر تقييم مباشر
    src = child.preference_assessments.filter(pk=request.GET.get("from") or 0).first() if str(request.GET.get("from", "")).isdigit() else None
    if src and src.method == "raisd":
        last_items = [{"type": "name", "name": t, "img": ""} for t in (src.data or {}).get("top", [])]
    else:
        last = child.preference_assessments.exclude(method="raisd").first()
        last_items = last.items if last else []
    ctx = {"child": child, "nav": "children", "last_items": last_items, "method": method,
           "method_label": dict(PREF_METHODS)[method], "method_desc": PF.METHOD_INFO[method][1],
           "categories": PREF_CATEGORIES, "tools_key": f"abaad_tools_{child.pk}"}
    return render(request, "core/pref_run.html" if method == "paired" else "core/pref_method.html", ctx)


def pref_raisd(request, child, parent_mode=False):
    from . import preferences as PF
    error = None
    if request.method == "POST":
        data, error = PF.clean_raisd(request.POST)
        if data:
            data["by_parent"] = parent_mode
            PreferenceAssessment.objects.create(child=child, method="raisd", data=data, created_by=request.user,
                                                notes=("بواسطة ولي الأمر" if parent_mode else ""))
            if not parent_mode:
                audit(request, "preference_raisd", child)
                messages.success(request, "✓ حُفظت المقابلة. استخدم العناصر المرشحة في تقييم مباشر.")
                return redirect(f"/children/{child.pk}/?tab=prefs")
            AuditLog.objects.create(center=child.center, user=request.user, action="preference_raisd_parent", target=child.name[:200])
            messages.success(request, "✓ شكراً لك، وصلت إجاباتك للأخصائي")
            return redirect("parent_child", pk=child.pk)
    back = f"/parent/child/{child.pk}/" if parent_mode else f"/children/{child.pk}/?tab=prefs"
    return render(request, "core/pref_raisd.html", {"child": child, "questions": PF.RAISD_QUESTIONS, "error": error,
                                                    "post": request.POST if request.method == "POST" else {},
                                                    "parent_mode": parent_mode, "back_url": back,
                                                    "nav": "children"})


@require_POST
@requires("sessions_record", feature="assessment")
def pref_save(request, pk):
    child = get_child(request, pk)
    try:
        d = json.loads(request.body)
    except ValueError:
        return JsonResponse({"ok": False}, status=400)
    from . import preferences as PF
    method = d.get("method") or "paired"
    if method not in dict(PREF_METHODS) or method == "raisd":
        return JsonResponse({"ok": False, "error": "طريقة غير معروفة"}, status=400)
    category = d.get("category") if d.get("category") in dict(PREF_CATEGORIES) else ""
    items = PF.clean_items(d.get("items"))
    lo = 1 if method in ("single", "pr") else 2
    if not lo <= len(items) <= 12:
        return JsonResponse({"ok": False, "error": f"من {lo} إلى 12 عنصراً"}, status=400)
    n = len(items)
    if method != "paired":
        data, err = PF.clean_data(method, d.get("data") or {}, n)
        if err:
            return JsonResponse({"ok": False, "error": err}, status=400)
        a = PreferenceAssessment.objects.create(child=child, method=method, category=category, items=items, data=data,
                                                notes=(d.get("notes") or "")[:2000], created_by=request.user)
        audit(request, "preference_save", child, f"{method} {n} items")
        rows = PF.results(a)["rows"]
        return JsonResponse({"ok": True, "id": a.pk, "top": rows[0]["name"] if rows else ""})
    trials = []
    for t in d.get("trials") or []:
        if (isinstance(t, list) and len(t) == 3 and all(isinstance(x, int) for x in t[:2]) and 0 <= t[0] < n and 0 <= t[1] < n
                and t[0] != t[1] and (t[2] is None or t[2] in (t[0], t[1]))):
            trials.append([t[0], t[1], t[2]])
    if not trials:
        return JsonResponse({"ok": False, "error": "لا توجد محاولات"}, status=400)
    a = PreferenceAssessment.objects.create(child=child, items=items, trials=trials[:500], notes=(d.get("notes") or "")[:2000],
                                            category=category, created_by=request.user)
    audit(request, "preference_save", child, f"{n} items")
    r = S.preference_results(items, trials)
    return JsonResponse({"ok": True, "id": a.pk, "top": r["rows"][0]["name"] if r["rows"] else ""})


@require_POST
@requires("sessions_record", feature="assessment")
def pref_delete(request, aid):
    a = get_object_or_404(PreferenceAssessment, pk=aid, child__in=visible_children(request))
    if not (P.can(request, "records_delete_any") or a.created_by_id == request.user.id):
        raise PermissionDenied
    cid = a.child_id
    audit(request, "preference_delete", a.child)
    a.delete()
    return redirect(f"/children/{cid}/?tab=prefs")


@require_POST
@requires("sessions_record", feature="ioa")
def ioa_delete(request, rid):
    r = get_object_or_404(IOARecord, pk=rid, child__in=visible_children(request))
    if not (P.can(request, "records_delete_any") or r.primary_observer_id == request.user.id):
        raise PermissionDenied
    cid = r.child_id
    audit(request, "ioa_delete", r.child)
    r.delete()
    return redirect(f"/children/{cid}/?tab=ioa")


@requires(feature="charts")
def progress_watch(request):
    days = 14
    w = S.progress_watch(visible_children(request).filter(is_active=True), days)
    return render(request, "core/progress_watch.html", {"w": w, "days": days, "nav": "watch"})


@requires("children_view_all", feature="ioa")
def supervision_ioa(request):
    try:
        days = int(request.GET.get("days", 30))
    except ValueError:
        days = 30
    days = days if days in (30, 90, 180) else 30
    o = S.ioa_overview(visible_children(request).filter(is_active=True), days)
    return render(request, "core/supervision_ioa.html", {"o": o, "days": days, "nav": "sup_ioa"})


@requires("export", feature="export")
def export_xlsx(request, pk):
    from openpyxl import Workbook
    child = get_child(request, pk)
    wb = Workbook()
    ws = wb.active
    ws.title = "المهارات"
    ws.sheet_view.rightToLeft = True
    ws.append(["التاريخ", "الهدف", "الهدف الفرعي", "التخصص", "المرحلة", "صحيح", "خطأ", "تلقين صحيح", "تلقين خاطئ", "النسبة %", "القيمة", "بواسطة"])
    for r in TrialRecord.objects.filter(goal__child=child).select_related("goal", "target", "recorded_by").order_by("recorded_at"):
        ws.append([timezone.localtime(r.recorded_at).strftime("%Y-%m-%d %H:%M"), r.goal.title, r.target.title if r.target else "",
                   r.goal.get_discipline_display(), r.get_phase_display(), r.correct, r.incorrect,
                   r.prompted_correct, r.prompted_incorrect, r.pct, r.value, r.recorded_by.name if r.recorded_by else ""])
    ws2 = wb.create_sheet("السلوك")
    ws2.sheet_view.rightToLeft = True
    ws2.append(["التاريخ", "السلوك", "المرحلة", "النوع", "القيمة", "زمن الملاحظة", "قبل", "بعد", "ملاحظات", "بواسطة"])
    for r in child.behavior_records.select_related("recorded_by").order_by("recorded_at"):
        ws2.append([timezone.localtime(r.recorded_at).strftime("%Y-%m-%d %H:%M"), r.behavior, r.get_phase_display(), r.get_measure_display(), r.value,
                    r.observation_minutes, r.antecedent, r.consequence, r.notes, r.recorded_by.name if r.recorded_by else ""])
    resp = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="child-{child.pk}.xlsx"'
    wb.save(resp)
    audit(request, "export", child)
    return resp


@require_POST
@requires("notes_add")
def note_add(request, pk):
    child = get_child(request, pk)
    t = request.POST.get("text", "").strip()
    if t:
        ChildNote.objects.create(child=child, author=request.user, text=t, visible_to_parent=bool(request.POST.get("visible")))
        messages.success(request, "تمت إضافة التوصية")
    return redirect(f"/children/{child.pk}/?tab=notes")


# ================================================================ إعدادات المركز
@requires("settings_manage")
def center_settings(request):
    branches_on = P.has_feature(request.center, "multi_branch")
    act = request.POST.get("action") if request.method == "POST" else None
    if act in ("branch_add", "branch_delete"):
        if not branches_on:
            return upgrade_page(request, "multi_branch")
        if act == "branch_add" and (request.POST.get("branch_name") or "").strip():
            b = Branch.objects.create(center=request.center, name=request.POST["branch_name"].strip()[:150],
                                      city=(request.POST.get("branch_city") or "").strip()[:100])
            audit(request, "branch_add", b.name)
            messages.success(request, "تمت إضافة الفرع")
        elif act == "branch_delete":
            b = get_object_or_404(Branch, pk=request.POST.get("branch"), center=request.center)
            audit(request, "branch_delete", b.name)
            b.delete()
            messages.success(request, "حُذف الفرع. الأطفال والحسابات التابعة له صارت بلا فرع.")
        return redirect("settings")
    form = CenterSettingsForm(request.POST or None, request.FILES or None, instance=request.center)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request, "settings_save")
        messages.success(request, "تم حفظ الإعدادات")
        return redirect("settings")
    branches = Branch.objects.filter(center=request.center).annotate(
        n_children=Count("children", distinct=True), n_users=Count("users", distinct=True)) if branches_on else []
    from .geo import js_data
    return render(request, "core/settings.html", {"form": form, "nav": "settings", "branches_on": branches_on, "branches": branches,
                                                  "geo_json": js_data(), "ref": VREF.center_card(request, request.center)})


def _staff_count(center):
    return User.objects.filter(center=center, is_active=True, is_demo=False).exclude(role="parent").count()


@requires("staff_manage")
def staff_list(request):
    from .views_team import seats_left
    users = User.objects.filter(center=request.center).exclude(role="parent").order_by("role", "display_name")
    invites = [i for i in request.center.staff_invites.select_related("branch", "created_by")
               if i.status == "pending" or (i.accepted_at and i.accepted_at >= timezone.now() - timezone.timedelta(days=14))]
    return render(request, "core/staff.html", {
        "users": users, "nav": "staff", "staff_count": _staff_count(request.center), "staff_limit": P.limit_staff(request.center),
        "invites": invites, "can_invite": P.has_feature(request.center, "team"), "seats_left": seats_left(request.center),
        "branches": Branch.objects.filter(center=request.center) if P.has_feature(request.center, "multi_branch") else [],
        "smtp_on": bool(settings.EMAIL_HOST), "invite_roles": StaffInvite.ROLES, "is_admin": P.can(request, "settings_manage"),
        "invite_children": Child.objects.filter(center=request.center, is_active=True).only("id", "name", "code").order_by("name")})


@requires("staff_manage")
def staff_edit(request, uid=None):
    u = get_object_or_404(User.objects.exclude(role="parent"), pk=uid, center=request.center) if uid else None
    is_admin = P.can(request, "settings_manage")
    if u and u.role == "center_admin" and not is_admin:
        raise PermissionDenied("تعديل مدير المركز لمدير المركز فقط")
    form = StaffForm(request.POST or None, instance=u, center=request.center)
    if not is_admin:  # صلاحية الاعتماد بيد مدير المركز فقط
        form.fields.pop("approver", None)
    # أولياء الأمور لا يُضافون من الفريق: يُدعون ويُدارون من ملف كل طفل ← أولياء الأمور
    form.fields["role"].choices = [c for c in form.fields["role"].choices if c[0] not in ("parent", "platform")]
    if not is_admin:
        form.fields["role"].choices = [c for c in form.fields["role"].choices if c[0] in ("therapist", "supervisor")]
    if not P.has_feature(request.center, "team"):
        form.fields["role"].choices = [c for c in form.fields["role"].choices if u and c[0] == u.role]
        form.fields["role"].help_text = "باقتك فيها حساب واحد. أولياء الأمور يُدعون من ملف كل طفل."
    if request.method == "POST" and form.is_valid():
        lim = P.limit_staff(request.center)
        becomes_staff = form.cleaned_data.get("role") != "parent" and form.cleaned_data.get("is_active")
        was_staff = u is not None and u.role != "parent" and u.is_active
        if becomes_staff and not was_staff and lim is not None and _staff_count(request.center) >= lim:
            messages.error(request, f"وصلت لحد الحسابات في باقتك ({lim}). أولياء الأمور لا يُحسبون.")
            return redirect("staff")
        nu = form.save(commit=False)
        nu.center = request.center
        nu.save()
        if "children" in form.cleaned_data:  # الإسناد ضمن أطفال هذا المركز فقط
            chosen = set(form.cleaned_data["children"])
            for ch in Child.objects.filter(center=request.center, is_active=True):
                (ch.therapists.add if ch in chosen else ch.therapists.remove)(nu)
        audit(request, "staff_save", nu.username)
        messages.success(request, "تم حفظ المستخدم")
        return redirect("staff")
    return render(request, "core/form_page.html", {"form": form, "title": "تعديل مستخدم" if u else "إضافة مستخدم", "nav": "staff", "back": "staff"})


@requires("skills_manage", feature="assessment")
def skills_bank(request):
    form = DomainForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.save(commit=False)
        d.center = request.center
        d.save()
        for i, s in enumerate([x.strip() for x in form.cleaned_data["skills_text"].splitlines() if x.strip()]):
            Skill.objects.create(domain=d, name=s, order=i)
        messages.success(request, "تمت إضافة المجال")
        return redirect("skills_bank")
    if request.method == "POST" and request.POST.get("add_skill"):
        d = get_object_or_404(SkillDomain, pk=request.POST.get("domain"), center=request.center)
        Skill.objects.create(domain=d, name=request.POST["add_skill"].strip()[:300], order=d.skills.count())
        return redirect("skills_bank")
    return render(request, "core/skills_bank.html", {"domains": _domains(request.center), "form": DomainForm(), "nav": "skills"})


@requires("audit_view", feature="audit")
def audit_log(request):
    logs = AuditLog.objects.filter(center=request.center).select_related("user")[:300]
    return render(request, "core/audit.html", {"logs": logs, "nav": "audit"})


# ================================================================ ولي الأمر
@login_required
def parent_home(request):
    if not request.user.is_parent:
        return redirect("home")
    kids = request.user.parent_children.filter(is_active=True)
    return render(request, "core/parent.html", {"kids": kids})


@login_required
def parent_prefs(request, pk):
    """ولي الأمر يعبئ استبيان ما يحبه طفله (مقابلة التفضيلات) من بوابته."""
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not P.has_feature(child.center, "parent_portal"):
        return render(request, "core/upgrade.html", {"feature": P.FEATURES["parent_portal"], "parent": True}, status=402)
    return pref_raisd(request, child, parent_mode=True)


@login_required
def parent_child(request, pk):
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not P.has_feature(child.center, "parent_portal"):
        return render(request, "core/upgrade.html", {"feature": P.FEATURES["parent_portal"], "parent": True}, status=402)
    first = (child.name or "").split()[0] if child.name else ""
    goals = []
    for g in child.goals.exclude(status="paused"):
        st, ch = S.goal_status(g), S.goal_chart(g)
        goals.append({"g": g, "st": st, "chart": ch, "explain": S.family_explain(g, st, ch, first)})
    reports = child.monthly_reports.filter(status="approved")
    initial_reports = child.initial_reports.filter(status="approved")
    notes = child.child_notes.filter(visible_to_parent=True)
    week = timezone.localdate() - timedelta(days=6)
    fam_goals = [{"fg": fg, "week": fg.practices.filter(date__gte=week).count(), "recent": list(fg.practices.all()[:3])}
                 for fg in child.family_goals.filter(is_active=True)] if P.has_feature(child.center, "parent_portal") else []
    from .views_attendance import parent_ctx as att_ctx
    from . import notify as N
    last_sess = child.sessions.filter(trials__isnull=False).select_related("therapist").distinct().first()
    last_summary = None
    if last_sess:
        last_summary = {**N.session_summary(last_sess), "sess": last_sess, "home": N.home_activity(child)}
    return render(request, "core/parent_child.html", {**att_ctx(child, request.user, request.get_host()), "child": child,
                                                      "last_summary": last_summary, "goals": goals, "reports": reports, "notes": notes,
                                                      "initial_reports": initial_reports,
                                                      "intake": FamilyIntake.objects.filter(child=child).first(),
                                                      "fam_goals": fam_goals,
                                                      **_parent_challenge(child),
                                                      "charts_on": P.has_feature(child.center, "charts"),
                                                      "family_on": P.has_feature(child.center, "family_report")})


def _parent_challenge(child):
    from . import challenge as C
    if not P.has_feature(child.center, "parent_portal"):
        return {}
    cur = C.current(child)
    from . import achievement as AC
    m = AC.default_month()
    ach = AC.build(child, m)
    return {"chal": C.state(cur) if cur else None, "chal_streak": C.streak(child) if cur else 0,
            "ach_ok": not ach["empty"], "ach_label": ach["month_label"]}


@require_POST
@login_required
def parent_practice(request, pk):
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not P.has_feature(child.center, "parent_portal"):
        raise PermissionDenied
    fg = get_object_or_404(child.family_goals, pk=request.POST.get("fg"), is_active=True)
    result = request.POST.get("result") if request.POST.get("result") in dict(FamilyPractice.RESULTS) else "ind"
    FamilyPractice.objects.create(family_goal=fg, result=result, notes=(request.POST.get("notes") or "")[:500], recorded_by=request.user)
    messages.success(request, "✓ سُجّلت الممارسة، شكراً لكم")
    return redirect(f"/parent/child/{child.pk}/#fam")


@login_required
def parent_family_report(request, pk):
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not (P.has_feature(child.center, "parent_portal") and P.has_feature(child.center, "family_report")):
        raise PermissionDenied
    return render(request, "core/family_report.html", {"child": child, "f": S.family_summary(child, 30), "today": timezone.localdate(),
                                                       "parent": True})


@login_required
def parent_report(request, pk, rid):
    child = get_object_or_404(request.user.parent_children, pk=pk)
    if not P.has_feature(child.center, "parent_portal"):
        raise PermissionDenied
    rep = get_object_or_404(child.monthly_reports, pk=rid, status="approved")
    return render(request, "core/report_print.html", {"child": child, "rep": rep, "today": timezone.localdate()})


# ================================================================ مدير المنصة
@platform_required
def platform_home(request):
    centers = Center.objects.annotate(
        n_children=Count("children", filter=Q(children__is_active=True), distinct=True),
        n_users=Count("users", distinct=True)).order_by("name")
    month_start = timezone.localdate().replace(day=1)
    stats = {
        "centers": centers.count(), "active": centers.filter(is_active=True).count(),
        "children": Child.objects.filter(is_active=True, is_demo=False).count(),
        "sessions_month": Session.objects.filter(started_at__date__gte=month_start).count(),
        "expiring": [c for c in centers if c.subscription_ends and (c.subscription_ends - timezone.localdate()).days <= 14],
        "new_leads": ReferralLead.objects.filter(converted_center=None).count(),
    }
    usage = {c["child__center"]: c["n"] for c in Session.objects.filter(started_at__date__gte=month_start).values("child__center").annotate(n=Count("id"))}
    for c in centers:
        c.sessions_month = usage.get(c.pk, 0)
        c.lim_children = P.limit_children(c)
        c.plan_name = P.plan_of(c)["name"]
    return render(request, "core/platform.html", {"centers": centers, "s": stats, "nav": "platform"})


@platform_required
def platform_center(request, cid=None):
    c = get_object_or_404(Center, pk=cid) if cid else None
    lead = None
    if not c and (request.GET.get("lead") or request.POST.get("lead", "")).isdigit():
        lead = ReferralLead.objects.filter(pk=request.GET.get("lead") or request.POST.get("lead"), converted_center=None).first()
    initial = {"name": lead.center_name, "city": lead.city, "phones": lead.phone, "referred_by": lead.referrer_id} if lead else None
    form = CenterAdminForm(request.POST or None, instance=c, initial=initial)
    admin_form = StaffForm(request.POST or None, prefix="adm", country=request.POST.get("country")) if not c else None
    if admin_form:
        admin_form.fields.pop("role")
    if request.method == "POST" and form.is_valid() and (admin_form is None or admin_form.is_valid()):
        center = form.save(commit=False)
        if not center.name:  # أخصائي مستقل أو مشترك إشراف: الاسم هو اسم الشخص
            center.name = (admin_form.cleaned_data.get("display_name") if admin_form else "") or \
                (admin_form.cleaned_data.get("username") if admin_form else "") or "أخصائي مستقل"
        ov = {}
        for k in P.FEATURES:
            v = request.POST.get(f"feat_{k}")
            if v in ("on", "off"):
                ov[k] = v == "on"
        center.features_override = ov
        if not cid and center.plan == "trial" and not center.subscription_ends:
            center.subscription_ends = timezone.localdate() + timezone.timedelta(days=P.PLANS["trial"]["days"])
        center.save()
        if admin_form:
            u = admin_form.save(commit=False)
            u.center, u.role = center, "center_admin"
            u.save()
        audit(request, "center_save", center, json.dumps({"plan": center.plan, "override": ov}, ensure_ascii=False))
        if lead:
            lead.converted_center = center
            lead.save(update_fields=["converted_center"])
        for note in REF.apply_rewards(center, request.user):
            messages.info(request, note)
        messages.success(request, "تم حفظ مقدم الخدمة")
        return redirect("platform_home")
    plan_feats = P.plan_of(c)["features"] if c else set()
    ov = (c.features_override or {}) if c else {}
    feats = [{"key": k, "label": l, "in_plan": k in plan_feats, "val": ("on" if ov.get(k) else "off") if k in ov else ""} for k, l in P.FEATURES.items()]
    plans = [dict(v, key=k, price=P.price_label(v)) for k, v in P.PLANS.items()]
    n_kids = Child.objects.filter(center=c, is_active=True, is_demo=False).count() if c else 0
    quote = {k: P.yearly_total(k, n_kids, c.account_type) for k in ("pro", "center")} if c else None
    if quote:
        quote["center_launch"] = P.launch_price(quote["center"])
        quote["pro_launch"] = P.launch_price(quote["pro"]) if c.account_type == "center" else None
    from .geo import js_data
    plans_by_type = {k: P.plans_for_type(k) for k, _ in P.ACCOUNT_TYPES}
    return render(request, "core/platform_center.html", {"form": form, "admin_form": admin_form, "c": c, "feats": feats, "plans": plans, "geo_json": js_data(), "lead": lead,
                                                         "plans_by_type": json.dumps(plans_by_type),
                                                         "n_kids": n_kids, "quote": quote, "nav": "platform"})


@platform_required
def platform_enter(request, cid):
    request.session["center_id"] = get_object_or_404(Center, pk=cid).pk
    return redirect("dashboard")


@platform_required
def platform_exit(request):
    request.session.pop("center_id", None)
    return redirect("platform_home")


# ================================================================ الصلاحيات والباقة
@require_POST
@requires("settings_manage")
def start_trial(request):
    """«ابدأ تجربة المحترف 14 يوماً» من «انطلاقة»: تفعيل فوري، مرة واحدة لكل حساب لم يجرّب من قبل."""
    c = request.center
    if not P.can_start_trial(c):
        messages.error(request, "التجربة المجانية متاحة مرة واحدة لكل حساب، وقد استُخدمت. للترقية تواصل مع إدارة المنصة.")
        return redirect("/permissions/#plans")
    days = P.PLANS["trial"]["days"]
    c.plan, c.subscription_ends = "trial", timezone.localdate() + timezone.timedelta(days=days)
    c.save(update_fields=["plan", "subscription_ends", "trial_used"])
    audit(request, "trial_started", c.name[:200], f"تجربة المحترف {days} يوماً حتى {c.subscription_ends}")
    for admin in User.objects.filter(Q(role="platform") | Q(is_superuser=True), is_active=True):
        S.notify(admin, f"بدأ «{c.name}» تجربة المحترف من «انطلاقة»", f"/platform/centers/{c.pk}/")
    messages.success(request, f"بدأت تجربة «المحترف» {days} يوماً حتى {c.subscription_ends:%Y-%m-%d}. كل ميزاتها مفتوحة الآن، "
                              "وعند انتهائها يعود حسابك إلى «انطلاقة» وتبقى بياناتك كما هي.")
    return redirect("home")


@require_POST
@staff_required
def plan_preview(request):
    """معاينة المنصة كما تظهر في باقة أخرى (للعرض فقط)."""
    u = request.user
    if not (u.is_platform or u.role == "center_admin"):
        raise PermissionDenied
    plan = request.POST.get("plan") or ""
    if plan in P.PLANS:
        request.session["preview_plan"] = plan
        messages.info(request, f"بدأت معاينة باقة «{P.PLANS[plan]['name']}». القوائم والميزات تظهر كما يراها مشترك هذه الباقة.")
        return redirect("home")
    request.session.pop("preview_plan", None)
    messages.success(request, "انتهت المعاينة وعادت باقتك الفعلية.")
    return redirect("permissions" if P.can(request, "settings_manage") else "home")


@require_POST
@requires("settings_manage")
def demo_data(request):
    """إضافة البيانات التجريبية (خلال التجربة) أو حذفها، لمدير المركز."""
    from . import demo
    c = request.center
    if request.POST.get("action") == "remove":
        kids, users = demo.remove(c)
        audit(request, "demo_removed", c.name[:200], f"{kids} أطفال و{users} موظفين")
        messages.success(request, "حُذفت البيانات التجريبية كاملة. بياناتك الحقيقية لم تتأثر.")
    elif c.plan in P.TRIAL_PLANS:
        if demo.seed(c, request.user):
            messages.success(request, "أُضيفت البيانات التجريبية: 5 أطفال (مستفيد تجريبي) و5 موظفين (موظف تجريبي). "
                                      "افتح ملف أي طفل لرؤية الأهداف والرسوم البيانية.")
        else:
            messages.info(request, "البيانات التجريبية موجودة مسبقاً.")
    else:
        messages.error(request, "البيانات التجريبية متاحة خلال فترة التجربة فقط.")
    return redirect("children")


@requires("settings_manage")
def permissions_page(request):
    c = request.center
    editable = P.has_feature(c, "custom_roles")
    if request.method == "POST":
        if not editable:
            return upgrade_page(request, "custom_roles")
        if request.POST.get("action") == "reset":
            c.role_perms = {}
            messages.success(request, "أُعيدت الصلاحيات للوضع الافتراضي")
        else:
            c.role_perms = {r: [p for p in P.PERMS if p not in P.ADMIN_ONLY and request.POST.get(f"{r}:{p}")] for r in P.EDITABLE_ROLES}
            messages.success(request, "تم حفظ الصلاحيات")
        c.save(update_fields=["role_perms"])
        audit(request, "permissions_save", c, json.dumps(c.role_perms, ensure_ascii=False))
        return redirect("permissions")
    roles = [("center_admin", "مدير المركز"), ("supervisor", "مشرف"), ("therapist", "أخصائي")]
    eff = {r: P.role_perms(c, r) for r, _ in roles}
    rows = []
    for key, (label, group) in P.PERMS.items():
        rows.append({"key": key, "label": label, "group": group,
                     "cells": [{"role": r, "on": key in eff[r],
                                "locked": r == "center_admin" or key in P.ADMIN_ONLY or not editable} for r, _ in roles]})
    feats = P.center_features(c)
    features = [{"label": l, "on": k in feats, "plan": P.required_plan_for(k)} for k, l in P.FEATURES.items()]
    staff_n = User.objects.filter(center=c, is_active=True, is_demo=False).exclude(role="parent").count()
    kids_n = Child.objects.filter(center=c, is_active=True, is_demo=False).count()
    return render(request, "core/permissions.html", {
        "roles": roles, "rows": rows, "editable": editable, "features": features, "nav": "permissions",
        "lim_children": P.limit_children(c), "lim_staff": P.limit_staff(c), "staff_n": staff_n, "kids_n": kids_n,
        "plans": [dict(v, key=k, price=P.price_label(v), feats=[P.FEATURES[f] for f in P.FEATURES if f in v["features"]])
                  for k, v in P.PLANS.items() if k not in P.TRIAL_PLANS and c.account_type in v.get("for", ())],
    })
