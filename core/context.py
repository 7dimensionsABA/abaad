from . import permissions as P


def app_context(request):
    center = getattr(request, "center", None)
    u = getattr(request, "user", None)
    if not (u and u.is_authenticated):
        return {"center": center}
    return {
        "center": center,
        "can": P.Gate(lambda k: P.can(request, k)),
        "feat": P.Gate(lambda k: P.has_feature(center, k)),
        "can_approve": P.can_approve(request) if center else u.is_platform,
        "plan": P.plan_of(center) if center else None,
        "unread_notifs": u.notifications.filter(read_at__isnull=True).count(),
    }
