from django.conf import settings

from . import permissions as P


def _ai_on(center):
    from . import ai
    return ai.enabled(center)


def _survey(request):
    from . import survey
    try:
        return survey.should_show(request)
    except Exception:
        return False


def _guide(request, center):
    """شارة «جديد» وزر «شرح هذه الصفحة»."""
    from . import guide
    try:
        u = request.user
        new = guide.unseen(u, center) if guide.news_on() else []
        m = getattr(request, "resolver_match", None)
        page = None
        if m and m.url_name and not m.url_name.startswith("help"):
            page = guide.article_for_page(m.url_name, request.GET.get("tab") or ("skills" if m.url_name == "child" else ""),
                                          guide.guide_role(u), center)
        return {"guide_new": new, "page_help": page, "show_news": guide.news_on()}
    except Exception:  # الدليل لا يُسقط أي صفحة
        return {"guide_new": [], "page_help": None, "show_news": False}


def _trial_notices(request, center):
    """شريط البيانات التجريبية لمدير المركز، وتنبيه التحقق الثنائي المؤجّل خلال التجربة."""
    out = {"demo_bar": False, "twofa_bar": False}
    try:
        u = request.user
        from .middleware import two_factor_deferred
        if two_factor_deferred(u):
            from django_otp import user_has_device
            out["twofa_bar"] = not user_has_device(u, confirmed=True)
        if center and P.can(request, "settings_manage"):
            from . import demo
            out["demo_bar"] = demo.has_demo(center)
            m = getattr(request, "resolver_match", None)
            out["demo_can_add"] = (not out["demo_bar"] and center.plan in P.TRIAL_PLANS
                                   and bool(m) and m.url_name == "children")
    except Exception:
        pass
    return out


def app_context(request):
    center = getattr(request, "center", None)
    u = getattr(request, "user", None)
    brand = {"app_url": settings.APP_URL, "app_host": settings.APP_URL.split("://")[-1],
             "tagline": "منصة متابعة التقدم السلوكي والتأهيلي"}
    if not (u and u.is_authenticated):
        return {"center": center, **brand}
    return {
        **brand,
        "center": center,
        "can": P.Gate(lambda k: P.can(request, k)),
        "feat": P.Gate(lambda k: P.has_feature(center, k)),
        # lock.X: الميزة من «المحترف» ومقفلة في باقتك. show.X: متاحة أو تظهر مقفلة
        "lock": P.Gate(lambda k: P.is_locked(center, k)),
        "show": P.Gate(lambda k: P.has_feature(center, k) or P.is_locked(center, k)),
        "chart_teaser": P.FEATURE_TEASERS["charts"],
        "preview_plan": P.PLANS[center.preview_plan]["name"] if getattr(center, "preview_plan", None) in P.PLANS else "",
        "can_approve": P.can_approve(request) if center else u.is_platform,
        "plan": P.plan_of(center) if center else None,
        "unread_notifs": u.notifications.filter(read_at__isnull=True).count(),
        "ai_on": _ai_on(center),
        "show_survey": _survey(request),
        **_guide(request, center),
        **_trial_notices(request, center),
        "can_start_trial": bool(center) and P.can_start_trial(center) and P.can(request, "settings_manage"),
        "trial_days": P.PLANS["trial"]["days"],
    }
