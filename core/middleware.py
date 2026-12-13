"""يحدد المركز الحالي لكل طلب حتى تبقى بيانات كل مركز معزولة."""
from django.shortcuts import render

from .models import Center

OPEN_PATHS = ("/login", "/logout", "/static/", "/admin/", "/platform", "/no-center")


class CenterMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.center = None
        u = getattr(request, "user", None)
        if u and u.is_authenticated:
            if u.is_platform:
                cid = request.session.get("center_id")
                if cid:
                    request.center = Center.objects.filter(pk=cid).first()
            else:
                request.center = u.center
                if request.center and not request.center.subscription_ok and not request.path.startswith(OPEN_PATHS):
                    return render(request, "core/suspended.html", {"center": request.center}, status=403)
        return self.get_response(request)
