"""صفحات إدارة الأداء (OBM): سلامة التطبيق، الإشراف، التدريب BST، بطاقة الأداء وأهدافه والتغذية الراجعة،
تشخيص أسباب الأداء، الشكر والتقدير، ونظام الأداء في المركز."""
from datetime import datetime, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import obm as O
from . import permissions as P
from .access import audit, requires, staff_required, upgrade_page, visible_children
from .models import (IntegrityCheck, IntegrityProcedure, PerformanceDiagnosis, PerformanceFeedback, PerformanceGoal, Recognition,
                     SupervisionLog, TrainingAssignment, TrainingAttempt, TrainingModule, User)
from .services import notify


def _date(v, default=None):
    try:
        return datetime.strptime(v, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return default


def _int(v, default=0, lo=None, hi=None):
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return default
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def _staff(request, uid):
    return get_object_or_404(O.staff_qs(request.center), pk=uid)


def _feat(request, *keys):
    return any(P.has_feature(request.center, k) for k in keys)


def _lines(text, limit=40):
    return [x.strip(" -•\t") for x in (text or "").splitlines() if x.strip(" -•\t")][:limit]


def _feedback(request, staff, kind, text, source, url="", metric=""):
    """كل تغذية راجعة (يدوية أو من ملاحظة أو تدريب) تُجمع في سجل واحد للموظف."""
    if not text.strip():
        return None
    return PerformanceFeedback.objects.create(center=request.center, staff=staff, given_by=request.user, kind=kind, text=text[:3000],
                                              source=source, url=url[:200], metric=metric)


# ================================================================== أدائي / ملف أداء موظف
def _performance_context(request, staff, is_self):
    c = request.center
    feats = P.center_features(c)
    today = timezone.localdate()
    month = O.parse_month(request.GET.get("month"))
    start, end = O.month_bounds(month)
    end = min(end, today)
    ctx = {"staff": staff, "is_self": is_self, "month": start, "feats": feats}
    if "scorecard" in feats:
        cfg = O.metric_config(c)
        ctx["card"] = O.scorecard(c, staff, start, end, cfg)
        ctx["trend"] = O.trend(c, staff, 6, cfg)
        ctx["metric_choices"] = [(k, m["label"]) for k, m in cfg.items() if m["on"] and m["available"]]
    if "perf_goals" in feats:
        goals = list(PerformanceGoal.objects.filter(center=c, staff=staff).exclude(status="cancelled")[:30])
        for g in goals:
            g.progress = O.goal_progress(g)
            g.metric_label = O.METRICS.get(g.metric, {}).get("label", "")
        ctx["goals"] = goals
    if feats & {"integrity", "scorecard", "bst"}:
        ctx["feedback"] = PerformanceFeedback.objects.filter(center=c, staff=staff).select_related("given_by")[:30]
    if "integrity" in feats:
        checks = IntegrityCheck.objects.filter(center=c, staff=staff).select_related("observer", "child")[:12]
        ctx["checks"] = checks
        ctx["integrity_chart"] = {"labels": [x.date.strftime("%m-%d") for x in reversed(checks)],
                                  "data": [x.pct for x in reversed(checks)], "goal": O.settings_for(c).integrity_goal}
    if "supervision" in feats:
        ctx["sup"] = O.supervision_summary(c, staff, start, end)
        ctx["sup_logs"] = SupervisionLog.objects.filter(center=c, supervisee=staff).select_related("supervisor", "child")[:15]
    if "bst" in feats:
        ctx["trainings"] = TrainingAssignment.objects.filter(staff=staff, module__center=c).select_related("module")
    if "recognition" in feats:
        ctx["recognitions"] = Recognition.objects.filter(center=c, to_user=staff).select_related("from_user")[:12]
    if "pdc" in feats and not is_self:
        ctx["diagnoses"] = PerformanceDiagnosis.objects.filter(center=c, staff=staff)[:10]
    ctx["kinds"] = PerformanceFeedback.KINDS
    return ctx


@staff_required
def my_performance(request):
    c, u = request.center, request.user
    if request.method == "POST":
        act, oid = request.POST.get("action"), request.POST.get("id")
        now = timezone.now()
        if act == "ack_feedback":
            fb = get_object_or_404(PerformanceFeedback, pk=oid, center=c, staff=u)
            if not fb.acknowledged_at:
                fb.acknowledged_at = now
                fb.save(update_fields=["acknowledged_at"])
                if fb.given_by:
                    notify(fb.given_by, f"✓ اطّلع {u.name} على التغذية الراجعة", f"/performance/{u.pk}/")
        elif act == "sign_supervision":
            log = get_object_or_404(SupervisionLog, pk=oid, center=c, supervisee=u)
            if not log.signed_at:
                log.signed_at = now
                log.save(update_fields=["signed_at"])
                audit(request, "supervision_sign", u.name, f"{log.date} · {log.minutes} دقيقة")
        elif act == "agree_goal":
            g = get_object_or_404(PerformanceGoal, pk=oid, center=c, staff=u)
            if not g.agreed_at:
                g.agreed_at = now
                g.save(update_fields=["agreed_at"])
                if g.set_by:
                    notify(g.set_by, f"✓ وافق {u.name} على هدف الأداء: {g.title}", f"/performance/{u.pk}/")
        messages.success(request, "✓ تم")
        return redirect("my_performance")
    if not _feat(request, "scorecard", "integrity", "supervision", "bst", "recognition", "perf_goals"):
        return upgrade_page(request, "integrity")
    ctx = _performance_context(request, u, True)
    ctx["nav"] = "my_perf"
    return render(request, "core/obm_performance.html", ctx)


@requires("performance_manage")
def performance_staff(request, uid):
    staff = _staff(request, uid)
    if not _feat(request, "scorecard", "integrity", "supervision", "bst", "perf_goals"):
        return upgrade_page(request, "scorecard")
    ctx = _performance_context(request, staff, False)
    ctx["nav"] = "perf_team"
    return render(request, "core/obm_performance.html", ctx)


@requires("performance_manage", feature="scorecard")
def performance_team(request):
    c = request.center
    month = O.parse_month(request.GET.get("month"))
    start, end = O.month_bounds(month)
    end = min(end, timezone.localdate())
    cfg = O.metric_config(c)
    rows = [{"user": u, "card": O.scorecard(c, u, start, end, cfg)} for u in O.staff_qs(c)]
    cols = [m for m in cfg.values() if m["on"] and m["available"]]
    if request.GET.get("export") == "xlsx":
        if not (P.has_feature(c, "export") and P.can(request, "export")):
            raise PermissionDenied
        return _export_team(request, rows, cols, start)
    months = []
    d = timezone.localdate().replace(day=1)
    for _ in range(12):
        months.append(d)
        d = (d - timedelta(days=1)).replace(day=1)
    return render(request, "core/obm_team.html", {"rows": rows, "cols": cols, "month": start, "months": months, "nav": "perf_team"})


def _export_team(request, rows, cols, start):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = f"الأداء {start:%Y-%m}"
    ws.sheet_view.rightToLeft = True
    head = ["الموظف", "الدور"] + [f"{c['label']} (القيمة)" for c in cols] + [f"{c['label']} (النقاط)" for c in cols] + ["النتيجة العامة", "المستوى"]
    ws.append(head)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for r in rows:
        by = {x["key"]: x for x in r["card"]["rows"]}
        ws.append([r["user"].name, r["user"].get_role_display()]
                  + [by.get(c["key"], {}).get("value") for c in cols] + [by.get(c["key"], {}).get("score") for c in cols]
                  + [r["card"]["overall"], r["card"]["level"][0]])
    ws.append([])
    ws.append(["المؤشرات تقيس سلوك الموظف (التطبيق والتوثيق والالتزام) لا تقدّم الأطفال. تُستخدم لدعم قرار الإدارة، والقرار النهائي لها."])
    audit(request, "export_performance", f"{start:%Y-%m}")
    resp = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="performance-{start:%Y-%m}.xlsx"'
    wb.save(resp)
    return resp


@requires("performance_manage")
def performance_settings(request):
    c = request.center
    if not _feat(request, "scorecard", "integrity", "supervision"):
        return upgrade_page(request, "scorecard")
    st = O.settings_for(c)
    if request.method == "POST":
        metrics = {}
        for k in O.METRICS:
            lo, goal = _int(request.POST.get(f"{k}_min"), O.METRICS[k]["min"], 0, 1000), _int(request.POST.get(f"{k}_goal"), O.METRICS[k]["goal"], 0, 1000)
            if goal <= lo:
                messages.error(request, f"«{O.METRICS[k]['label']}»: الهدف يجب أن يكون أعلى من الحد الأدنى")
                return redirect("performance_settings")
            metrics[k] = {"on": bool(request.POST.get(f"{k}_on")), "w": _int(request.POST.get(f"{k}_w"), 1, 0, 10), "min": lo, "goal": goal}
        st.metrics = metrics
        st.integrity_goal = _int(request.POST.get("std_integrity_goal"), 90, 50, 100)
        st.ioa_goal = _int(request.POST.get("std_ioa_goal"), 80, 50, 100)
        try:
            st.supervision_pct = max(0.0, min(50.0, float(request.POST.get("std_supervision_pct") or 5)))
        except ValueError:
            st.supervision_pct = 5
        st.note_hours = _int(request.POST.get("std_note_hours"), 24, 1, 168)
        st.updated_by = request.user
        st.save()
        audit(request, "performance_settings", "", "تحديث مؤشرات الأداء ومعاييره")
        messages.success(request, "✓ حُفظت إعدادات الأداء")
        return redirect("performance_settings")
    return render(request, "core/obm_settings.html", {"st": st, "cfg": O.metric_config(c), "nav": "perf_team"})


@require_POST
@requires()
def feedback_add(request, uid):
    staff = _staff(request, uid)
    if not (_feat(request, "integrity", "scorecard") and (P.can(request, "integrity_observe") or P.can(request, "performance_manage"))):
        raise PermissionDenied
    text = (request.POST.get("text") or "").strip()
    kind = request.POST.get("kind") if request.POST.get("kind") in dict(PerformanceFeedback.KINDS) else "praise"
    metric = request.POST.get("metric") if request.POST.get("metric") in O.METRICS else ""
    if not text:
        messages.error(request, "اكتب التغذية الراجعة")
    else:
        _feedback(request, staff, kind, text, "manual", f"/my/performance/", metric)
        notify(staff, f"💬 تغذية راجعة جديدة من {request.user.name}", "/my/performance/")
        audit(request, "feedback", staff.name, dict(PerformanceFeedback.KINDS)[kind])
        messages.success(request, f"✓ أُرسلت التغذية الراجعة إلى {staff.name}")
    return redirect("performance_staff", uid=staff.pk)


@require_POST
@requires("performance_manage", feature="perf_goals")
def perf_goal_save(request, uid):
    staff = _staff(request, uid)
    metric = request.POST.get("metric") if request.POST.get("metric") in O.METRICS else ""
    title = (request.POST.get("title") or "").strip() or (O.METRICS[metric]["label"] if metric else "")
    try:
        target = float(request.POST.get("target"))
    except (TypeError, ValueError):
        target = None
    end = _date(request.POST.get("end_date"))
    if not title or target is None or not end:
        messages.error(request, "أكمل نص الهدف والقيمة المستهدفة وتاريخ النهاية")
        return redirect("performance_staff", uid=staff.pk)
    start = _date(request.POST.get("start_date"), timezone.localdate())
    base = None
    if metric:
        base = O.metric_value(request.center, staff, metric, start - timedelta(days=30), start - timedelta(days=1))
    diag = PerformanceDiagnosis.objects.filter(pk=request.POST.get("diagnosis") or 0, center=request.center, staff=staff).first()
    g = PerformanceGoal.objects.create(center=request.center, staff=staff, set_by=request.user, metric=metric, title=title[:300],
                                       baseline=base, target=target, start_date=start, end_date=end, diagnosis=diag)
    notify(staff, f"🎯 هدف أداء جديد: {g.title}. راجعه ووافق عليه.", "/my/performance/")
    audit(request, "perf_goal", staff.name, g.title)
    messages.success(request, "✓ أُضيف هدف الأداء وأُرسل للموظف للموافقة")
    return redirect(request.POST.get("next") or f"/performance/{staff.pk}/")


@require_POST
@requires("performance_manage", feature="perf_goals")
def perf_goal_update(request, gid):
    g = get_object_or_404(PerformanceGoal, pk=gid, center=request.center)
    st = request.POST.get("status")
    if request.POST.get("current") not in (None, ""):
        try:
            g.current = float(request.POST.get("current"))
        except ValueError:
            pass
    if st in dict(PerformanceGoal.STATUSES):
        g.status = st
    g.save()
    if st == "met":
        notify(g.staff, f"🎉 تحقق هدف الأداء: {g.title}", "/my/performance/")
        if P.has_feature(request.center, "recognition"):
            Recognition.objects.create(center=request.center, from_user=request.user, to_user=g.staff, value="growth",
                                       message=f"تحقيق هدف الأداء: {g.title}")
    audit(request, "perf_goal_update", g.staff.name, f"{g.title} · {g.get_status_display()}")
    messages.success(request, "✓ حُدّث الهدف")
    return redirect("performance_staff", uid=g.staff_id)


# ================================================================== سلامة التطبيق
@requires("integrity_observe", feature="integrity")
def integrity_list(request):
    c = request.center
    O.ensure_procedures(c)
    today = timezone.localdate()
    st = O.settings_for(c)
    rows = []
    for u in O.staff_qs(c):
        qs = IntegrityCheck.objects.filter(center=c, staff=u)
        last = qs.first()
        recent = [x.pct for x in qs.filter(date__gte=today - timedelta(days=90))]
        avg = round(sum(recent) / len(recent), 1) if recent else None
        days = (today - last.date).days if last else None
        rows.append({"user": u, "last": last, "avg": avg, "n": len(recent), "days": days,
                     "tag": "" if avg is None else ("ok" if avg >= st.integrity_goal else "bad"), "due": days is None or days > 30})
    rows.sort(key=lambda r: (not r["due"], r["avg"] if r["avg"] is not None else -1))
    recent = IntegrityCheck.objects.filter(center=c).select_related("staff", "observer", "child")[:20]
    return render(request, "core/obm_integrity_list.html", {"rows": rows, "recent": recent, "st": st, "nav": "integrity",
                                                            "procedures": IntegrityProcedure.objects.filter(center=c, is_active=True)})


@requires("integrity_observe", feature="integrity")
def integrity_new(request):
    c = request.center
    procs = O.ensure_procedures(c).filter(is_active=True)
    proc = procs.filter(pk=request.POST.get("procedure") or request.GET.get("procedure") or 0).first() or procs.first()
    staff_list = O.staff_qs(c).exclude(pk=request.user.pk) if request.user.role != "center_admin" else O.staff_qs(c)
    kids = visible_children(request).filter(is_active=True).order_by("name")
    if request.method == "POST" and proc:
        staff = get_object_or_404(staff_list, pk=request.POST.get("staff"))
        items, pct = O.checklist_from_post(request.POST, proc.items)
        if pct is None:
            messages.error(request, "قيّم بنداً واحداً على الأقل")
        else:
            child = kids.filter(pk=request.POST.get("child") or 0).first()
            praise, corr = (request.POST.get("praise") or "").strip(), (request.POST.get("corrective") or "").strip()
            chk = IntegrityCheck.objects.create(center=c, staff=staff, observer=request.user, child=child, procedure=proc,
                                                procedure_title=proc.title, date=_date(request.POST.get("date"), timezone.localdate()),
                                                items=items, pct=pct, praise=praise[:3000], corrective=corr[:3000])
            url = f"/integrity/{chk.pk}/"
            text = "\n".join(x for x in [f"✓ {praise}" if praise else "", f"↻ {corr}" if corr else ""] if x)
            _feedback(request, staff, "both" if praise and corr else ("corrective" if corr else "praise"),
                      f"ملاحظة سلامة تطبيق «{proc.title}» ({pct}%)\n{text}" if text else f"ملاحظة سلامة تطبيق «{proc.title}»: {pct}%",
                      "integrity", url, "integrity")
            notify(staff, f"👁 ملاحظة سلامة تطبيق «{proc.title}»: {pct}%. اطّلع على التغذية الراجعة.", url)
            audit(request, "integrity_check", staff.name, f"{proc.title} · {pct}%")
            goal = O.settings_for(c).integrity_goal
            (messages.success if pct >= goal else messages.warning)(
                request, f"✓ حُفظت الملاحظة: {pct}%" + ("" if pct >= goal else f" — أقل من معيار المركز {goal}%. يُنصح بإعادة التدريب على البنود الخاطئة."))
            return redirect("integrity_detail", cid=chk.pk)
    return render(request, "core/obm_integrity_form.html", {
        "procs": procs, "proc": proc, "staff_list": staff_list, "kids": kids, "today": timezone.localdate(),
        "sel_staff": _int(request.GET.get("staff")), "nav": "integrity"})


@staff_required
def integrity_detail(request, cid):
    chk = get_object_or_404(IntegrityCheck, pk=cid, center=request.center)
    is_staff = chk.staff_id == request.user.pk
    if not is_staff and not (P.can(request, "integrity_observe") and P.has_feature(request.center, "integrity")):
        raise PermissionDenied
    if request.method == "POST" and is_staff and not chk.acknowledged_at:
        chk.acknowledged_at = timezone.now()
        chk.save(update_fields=["acknowledged_at"])
        PerformanceFeedback.objects.filter(center=request.center, staff=request.user, url=f"/integrity/{chk.pk}/",
                                           acknowledged_at__isnull=True).update(acknowledged_at=chk.acknowledged_at)
        if chk.observer:
            notify(chk.observer, f"✓ اطّلع {request.user.name} على ملاحظة سلامة التطبيق", f"/integrity/{chk.pk}/")
        messages.success(request, "✓ شكراً، أُبلغ الملاحِظ باطلاعك")
        return redirect("integrity_detail", cid=chk.pk)
    hist = list(IntegrityCheck.objects.filter(center=request.center, staff=chk.staff, procedure_title=chk.procedure_title)
                .order_by("date", "id")[:20])
    return render(request, "core/obm_integrity_detail.html", {
        "c": chk, "is_staff": is_staff, "goal": O.settings_for(request.center).integrity_goal,
        "chart": {"labels": [x.date.strftime("%Y-%m-%d") for x in hist], "data": [x.pct for x in hist]},
        "modules": TrainingModule.objects.filter(center=request.center, procedure=chk.procedure_id, is_active=True) if chk.procedure_id else [],
        "nav": "my_perf" if is_staff else "integrity"})


@requires("integrity_observe", feature="integrity")
def integrity_procedures(request):
    c = request.center
    O.ensure_procedures(c)
    if request.method == "POST":
        pid = request.POST.get("id")
        title = (request.POST.get("title") or "").strip()[:150]
        items = _lines(request.POST.get("items"))
        if request.POST.get("action") == "toggle" and pid:
            p = get_object_or_404(IntegrityProcedure, pk=pid, center=c)
            p.is_active = not p.is_active
            p.save(update_fields=["is_active"])
        elif not title or not items:
            messages.error(request, "اكتب اسم الإجراء وبنداً واحداً على الأقل (كل بند في سطر)")
            return redirect("integrity_procedures")
        elif pid:
            p = get_object_or_404(IntegrityProcedure, pk=pid, center=c)
            p.title, p.items, p.description = title, items, (request.POST.get("description") or "")[:300]
            p.save()
        else:
            IntegrityProcedure.objects.create(center=c, title=title, items=items, description=(request.POST.get("description") or "")[:300],
                                              order=IntegrityProcedure.objects.filter(center=c).count())
        audit(request, "integrity_procedure", title or pid)
        messages.success(request, "✓ حُفظ")
        return redirect("integrity_procedures")
    procs = IntegrityProcedure.objects.filter(center=c)
    for p in procs:
        p.items_text = "\n".join(p.items)
    return render(request, "core/obm_procedures.html", {"procs": procs, "nav": "integrity"})


# ================================================================== الإشراف
@requires("supervision_log", feature="supervision")
def supervision_list(request):
    c = request.center
    month = O.parse_month(request.GET.get("month"))
    start, end = O.month_bounds(month)
    end = min(end, timezone.localdate())
    staff = list(O.staff_qs(c))
    rows = []
    for u in staff:
        s = O.supervision_summary(c, u, start, end)
        if u.role == "therapist" or s["count"]:
            rows.append({"user": u, "s": s, "tag": "" if not s["service"] else ("ok" if s["minutes"] >= s["required"] else "bad")})
    rows.sort(key=lambda r: (r["tag"] != "bad", -r["s"]["short"]))
    logs = SupervisionLog.objects.filter(center=c, date__range=(start, end)).select_related("supervisee", "supervisor", "child")
    months, d = [], timezone.localdate().replace(day=1)
    for _ in range(12):
        months.append(d)
        d = (d - timedelta(days=1)).replace(day=1)
    return render(request, "core/obm_supervision.html", {
        "rows": rows, "logs": logs, "month": start, "months": months, "staff": staff, "st": O.settings_for(c),
        "kids": visible_children(request).filter(is_active=True).order_by("name"), "today": timezone.localdate(),
        "modes": SupervisionLog.MODES, "kinds": SupervisionLog.KINDS, "delivery": SupervisionLog.DELIVERY,
        "sel": _int(request.GET.get("staff")), "nav": "supervision"})


@require_POST
@requires("supervision_log", feature="supervision")
def supervision_new(request):
    c = request.center
    sv = get_object_or_404(O.staff_qs(c).exclude(pk=request.user.pk), pk=request.POST.get("supervisee"))
    minutes = _int(request.POST.get("minutes"), 0, 0, 600)
    if minutes <= 0:
        messages.error(request, "أدخل مدة الإشراف بالدقائق")
        return redirect("supervision_list")
    pick = lambda k, ch, d: request.POST.get(k) if request.POST.get(k) in dict(ch) else d
    kids = visible_children(request)
    log = SupervisionLog.objects.create(
        center=c, supervisee=sv, supervisor=request.user, date=_date(request.POST.get("date"), timezone.localdate()), minutes=minutes,
        mode=pick("mode", SupervisionLog.MODES, "individual"), kind=pick("kind", SupervisionLog.KINDS, "direct"),
        delivery=pick("delivery", SupervisionLog.DELIVERY, "in_person"), child=kids.filter(pk=request.POST.get("child") or 0).first(),
        topics=(request.POST.get("topics") or "")[:3000], actions=(request.POST.get("actions") or "")[:3000])
    notify(sv, f"📝 سجّل {request.user.name} جلسة إشراف لك ({minutes} دقيقة). راجعها ووقّع عليها.", "/my/performance/")
    audit(request, "supervision", sv.name, f"{log.date} · {minutes} دقيقة · {log.get_kind_display()}")
    messages.success(request, f"✓ سُجّل الإشراف وأُرسل لـ{sv.name} للتوقيع")
    return redirect(f"/supervision/?month={log.date:%Y-%m}")


@require_POST
@requires("supervision_log", feature="supervision")
def supervision_delete(request, lid):
    log = get_object_or_404(SupervisionLog, pk=lid, center=request.center, signed_at__isnull=True)
    if log.supervisor_id != request.user.pk and request.user.role != "center_admin":
        raise PermissionDenied
    audit(request, "supervision_delete", log.supervisee.name, f"{log.date} · {log.minutes} دقيقة")
    log.delete()
    messages.success(request, "✓ حُذف السجل")
    return redirect("supervision_list")


# ================================================================== التدريب BST
@requires("training_manage", feature="bst")
def training_list(request):
    c = request.center
    mods = list(TrainingModule.objects.filter(center=c).select_related("procedure"))
    for m in mods:
        a = list(m.assignments.all())
        m.n, m.passed = len(a), sum(1 for x in a if x.status == "passed")
    assigns = TrainingAssignment.objects.filter(module__center=c).exclude(status="passed").select_related("module", "staff")
    return render(request, "core/obm_training_list.html", {"mods": mods, "assigns": assigns, "today": timezone.localdate(),
                                                           "staff": O.staff_qs(c), "nav": "training"})


@requires("training_manage", feature="bst")
def training_module_edit(request, mid=None):
    c = request.center
    m = get_object_or_404(TrainingModule, pk=mid, center=c) if mid else None
    procs = O.ensure_procedures(c).filter(is_active=True)
    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()[:200]
        proc = procs.filter(pk=request.POST.get("procedure") or 0).first()
        items = _lines(request.POST.get("items"))
        if not title or not (proc or items):
            messages.error(request, "اكتب عنوان الوحدة، واختر قائمة إجراء أو اكتب بنود التقييم")
        else:
            m = m or TrainingModule(center=c, created_by=request.user)
            m.title, m.procedure, m.items = title, proc, items
            m.instructions = (request.POST.get("instructions") or "")[:10000]
            m.resource_url = (request.POST.get("resource_url") or "").strip()[:200]
            m.mastery_pct = _int(request.POST.get("mastery_pct"), 90, 50, 100)
            m.mastery_runs = _int(request.POST.get("mastery_runs"), 2, 1, 5)
            m.required = bool(request.POST.get("required"))
            m.is_active = not request.POST.get("inactive")
            try:
                m.full_clean(exclude=["center", "created_by", "procedure"])
            except Exception:
                messages.error(request, "تحقق من رابط مادة التدريب")
                return redirect(request.path)
            m.save()
            n = 0
            if m.required and request.POST.get("assign_all"):
                for u in O.staff_qs(c).filter(role="therapist"):
                    n += O.assign_required(c, u, request.user)
            audit(request, "training_module", m.title)
            messages.success(request, "✓ حُفظت الوحدة" + (f" وأُسندت لـ{n} أخصائياً" if n else ""))
            return redirect("training_list")
    return render(request, "core/obm_training_module.html", {"m": m, "procs": procs, "nav": "training",
                                                             "items_text": "\n".join(m.items) if m and m.items else ""})


@require_POST
@requires("training_manage", feature="bst")
def training_assign(request, mid):
    c = request.center
    m = get_object_or_404(TrainingModule, pk=mid, center=c)
    due = _date(request.POST.get("due_date"), timezone.localdate() + timedelta(days=30))
    n = 0
    for u in O.staff_qs(c).filter(pk__in=request.POST.getlist("staff")):
        a, created = TrainingAssignment.objects.get_or_create(module=m, staff=u, defaults={"assigned_by": request.user, "due_date": due})
        if created:
            n += 1
            notify(u, f"🎓 أُسندت لك وحدة تدريب «{m.title}» حتى {due:%Y-%m-%d}", f"/training/a/{a.pk}/")
    audit(request, "training_assign", m.title, f"{n} موظف")
    messages.success(request, f"✓ أُسندت الوحدة لـ{n} موظف" if n else "لم يُختر أحد أو كانت مسندة لهم من قبل")
    return redirect("training_list")


@staff_required
def training_assignment(request, aid):
    a = get_object_or_404(TrainingAssignment.objects.select_related("module", "staff"), pk=aid, module__center=request.center)
    is_staff = a.staff_id == request.user.pk
    trainer = P.can(request, "training_manage") and P.has_feature(request.center, "bst") and not is_staff
    if not (is_staff or trainer):
        raise PermissionDenied
    m = a.module
    checklist = m.checklist()
    if request.method == "POST":
        act = request.POST.get("action")
        if act == "read" and is_staff and not a.instructions_read_at:
            a.instructions_read_at = timezone.now()
            a.save(update_fields=["instructions_read_at"])
            O.evaluate_assignment(a)
            messages.success(request, "✓ سُجّل اطلاعك على التعليمات. الخطوة التالية: النمذجة مع المدرب.")
        elif act == "modeled" and trainer:
            a.modeled_at = timezone.now()
            a.save(update_fields=["modeled_at"])
            O.evaluate_assignment(a)
            messages.success(request, "✓ سُجّلت النمذجة. سجّل محاولات التمرين حتى معيار الإتقان.")
        elif act == "attempt" and trainer:
            items, pct = O.checklist_from_post(request.POST, checklist)
            if pct is None:
                messages.error(request, "قيّم بنداً واحداً على الأقل")
                return redirect("training_assignment", aid=a.pk)
            kind = request.POST.get("kind") if request.POST.get("kind") in dict(TrainingAttempt.KINDS) else "rehearsal"
            fb = (request.POST.get("feedback") or "").strip()
            TrainingAttempt.objects.create(assignment=a, kind=kind, date=_date(request.POST.get("date"), timezone.localdate()),
                                           items=items, pct=pct, feedback=fb[:3000], assessor=request.user)
            was = a.status == "passed"
            passed = O.evaluate_assignment(a)
            url = f"/training/a/{a.pk}/"
            _feedback(request, a.staff, "praise" if pct >= m.mastery_pct else "both",
                      f"تدريب «{m.title}» ({pct}%)" + (f"\n{fb}" if fb else ""), "training", url)
            if passed and not was:
                notify(a.staff, f"🎉 أتقنت وحدة التدريب «{m.title}»", url)
                if P.has_feature(request.center, "recognition"):
                    Recognition.objects.create(center=request.center, from_user=request.user, to_user=a.staff, value="growth",
                                               message=f"إتقان وحدة التدريب «{m.title}»")
                messages.success(request, f"🎉 {pct}% — حقق {a.staff.name} معيار الإتقان")
            else:
                notify(a.staff, f"🎓 محاولة تدريب «{m.title}»: {pct}%", url)
                messages.success(request, f"✓ سُجّلت المحاولة: {pct}%")
            audit(request, "training_attempt", a.staff.name, f"{m.title} · {pct}%")
        return redirect("training_assignment", aid=a.pk)
    attempts = list(a.attempts.select_related("assessor"))
    return render(request, "core/obm_training_assignment.html", {
        "a": a, "m": m, "checklist": checklist, "attempts": attempts, "is_staff": is_staff, "trainer": trainer,
        "today": timezone.localdate(), "kinds": TrainingAttempt.KINDS,
        "chart": {"labels": [x.date.strftime("%m-%d") for x in attempts], "data": [x.pct for x in attempts], "goal": m.mastery_pct},
        "nav": "my_perf" if is_staff else "training"})


# ================================================================== تشخيص أسباب الأداء (PDC-HS)
@requires("performance_manage", feature="pdc")
def pdc_list(request):
    items = PerformanceDiagnosis.objects.filter(center=request.center).select_related("staff", "created_by")
    return render(request, "core/obm_pdc_list.html", {"items": items, "staff": O.staff_qs(request.center), "nav": "pdc"})


@requires("performance_manage", feature="pdc")
def pdc_new(request):
    c = request.center
    staff_list = O.staff_qs(c)
    if request.method == "POST":
        staff = get_object_or_404(staff_list, pk=request.POST.get("staff"))
        pin = (request.POST.get("pinpoint") or "").strip()
        answers = {q: request.POST.get(q) for d in O.PDC_DOMAINS.values() for q, _ in d["questions"]
                   if request.POST.get(q) in ("yes", "no", "na")}
        if not pin or not any(v in ("yes", "no") for v in answers.values()):
            messages.error(request, "حدد الأداء المستهدف وأجب عن الأسئلة")
        else:
            metric = request.POST.get("metric") if request.POST.get("metric") in O.METRICS else ""
            d = PerformanceDiagnosis.objects.create(
                center=c, staff=staff, created_by=request.user, pinpoint=pin[:300], metric=metric,
                current_level=(request.POST.get("current_level") or "")[:100], desired_level=(request.POST.get("desired_level") or "")[:100],
                answers=answers, scores=O.pdc_score(answers), follow_up=timezone.localdate() + timedelta(days=30))
            audit(request, "pdc", staff.name, pin[:150])
            messages.success(request, "✓ اكتمل التشخيص. اختر التدخلات المناسبة للأسباب الظاهرة.")
            return redirect("pdc_detail", did=d.pk)
    return render(request, "core/obm_pdc_form.html", {"staff_list": staff_list, "domains": O.PDC_DOMAINS, "sel": _int(request.GET.get("staff")),
                                                      "metrics": O.METRICS, "pin": request.GET.get("pinpoint", ""), "nav": "pdc"})


@requires("performance_manage", feature="pdc")
def pdc_detail(request, did):
    d = get_object_or_404(PerformanceDiagnosis.objects.select_related("staff"), pk=did, center=request.center)
    recs = O.pdc_recommendations(d.scores or O.pdc_score(d.answers))
    if request.method == "POST":
        act = request.POST.get("action")
        if act == "plan":
            allowed = {i for r in recs for i in r["interventions"]}
            d.interventions = [x for x in request.POST.getlist("interventions") if x in allowed]
            d.plan = (request.POST.get("plan") or "")[:5000]
            d.follow_up = _date(request.POST.get("follow_up"), d.follow_up)
            d.save(update_fields=["interventions", "plan", "follow_up"])
            if request.POST.get("share"):
                text = "خطة دعم الأداء في «" + d.pinpoint + "»:\n" + "\n".join(f"• {x}" for x in d.interventions) + (f"\n{d.plan}" if d.plan else "")
                _feedback(request, d.staff, "corrective", text, "pdc", "/my/performance/", d.metric)
                notify(d.staff, f"🧭 أعدّ {request.user.name} خطة دعم لأدائك. اطّلع عليها.", "/my/performance/")
            messages.success(request, "✓ حُفظت خطة التدخل")
        elif act in ("resolved", "closed"):
            d.status, d.outcome, d.resolved_at = act, (request.POST.get("outcome") or "")[:3000], timezone.localdate()
            d.save(update_fields=["status", "outcome", "resolved_at"])
            if act == "resolved" and P.has_feature(request.center, "recognition"):
                Recognition.objects.create(center=request.center, from_user=request.user, to_user=d.staff, value="growth",
                                           message=f"تحسّن الأداء في: {d.pinpoint}")
            messages.success(request, "✓ أُغلق التشخيص")
        audit(request, f"pdc_{act}", d.staff.name, d.pinpoint[:150])
        return redirect("pdc_detail", did=d.pk)
    answers = [(dom["name"], [(t, d.answers.get(q)) for q, t in dom["questions"]]) for dom in O.PDC_DOMAINS.values()]
    current = O.metric_value(request.center, d.staff, d.metric, timezone.localdate() - timedelta(days=30), timezone.localdate()) if d.metric else None
    return render(request, "core/obm_pdc_detail.html", {
        "d": d, "recs": recs, "answers": answers, "scores": (d.scores or {}).values(), "current": current,
        "metric_label": O.METRICS.get(d.metric, {}).get("label"), "goals": d.goals.all(),
        "can_goals": P.has_feature(request.center, "perf_goals"), "today": timezone.localdate(), "nav": "pdc"})


# ================================================================== الشكر والتقدير
@requires(feature="recognition")
def recognition_wall(request):
    c, u = request.center, request.user
    team = User.objects.filter(center=c, is_active=True, role__in=["therapist", "supervisor", "center_admin"]).exclude(pk=u.pk).order_by("display_name")
    if request.method == "POST":
        to = get_object_or_404(team, pk=request.POST.get("to"))
        msg = (request.POST.get("message") or "").strip()
        val = request.POST.get("value") if request.POST.get("value") in dict(Recognition.VALUES) else "quality"
        if not msg:
            messages.error(request, "اكتب رسالة الشكر")
        else:
            Recognition.objects.create(center=c, from_user=u, to_user=to, value=val, message=msg[:500], public=not request.POST.get("private"))
            notify(to, f"🌟 شكر وتقدير من {u.name}: {msg[:120]}", "/recognition/")
            messages.success(request, f"✓ وصل شكرك إلى {to.name}")
        return redirect("recognition_wall")
    from django.db.models import Q
    items = Recognition.objects.filter(center=c).filter(Q(public=True) | Q(to_user=u) | Q(from_user=u)).select_related("from_user", "to_user")[:60]
    return render(request, "core/obm_recognition.html", {"items": items, "team": team, "values": Recognition.VALUES,
                                                         "mine": Recognition.objects.filter(center=c, to_user=u).count(), "nav": "recognition"})


# ================================================================== نظام الأداء في المركز
@requires("performance_manage", feature="obm_dashboard")
def obm_system(request):
    return render(request, "core/obm_system.html", {"o": O.system_overview(request.center), "nav": "obm_system"})
