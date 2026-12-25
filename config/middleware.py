import time
from urllib.parse import quote

from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect

# Kosha loads nothing from other websites, so the browser can be told to refuse everything else.
_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


class HealthCheck:
    """/healthz says "ok" before anything else runs, whatever address or protocol asked. (/health/ also reads the database.)"""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return HttpResponse("ok", content_type="text/plain") if request.path == "/healthz" else self.get_response(request)


class SafetyHeaders:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith("/admin/"):
            response.headers.setdefault("Content-Security-Policy", _POLICY)
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            response.headers.setdefault("Cache-Control", "private, no-store")   # money pages never sit in a cache
        return response


class AppLock:
    """For people who set a PIN: nothing with money in it is shown after a few quiet minutes until they type it."""
    OPEN = ("/unlock/", "/lock/", "/logout/", "/static/", "/health/", "/manifest.webmanifest", "/sw.js", "/offline/", "/privacy/", "/terms/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if not user.is_authenticated or not user.lock_pin or request.path.startswith(self.OPEN):
            return self.get_response(request)
        from people.doors import is_locked
        if is_locked(request):
            if request.path.startswith("/api/") or "application/json" in request.headers.get("Accept", ""):
                return JsonResponse({"locked": True}, status=423)
            here = request.get_full_path() if request.method == "GET" else "/"
            return redirect("/unlock/?next=" + quote(here, safe=""))
        # A widget refreshing by itself isn't a person. Written at most once a minute, to spare the database.
        if "X-By-Itself" not in request.headers and time.time() - request.session.get("seen", 0) > 60:
            request.session["seen"] = int(time.time())
        return self.get_response(request)


class FinishOnboarding:
    """New people meet the onboarding chat before anything else."""

    OPEN = ("/hello/", "/logout/", "/admin/", "/static/", "/you/delete/", "/password/", "/health/", "/healthz", "/privacy/", "/terms/", "/unlock/", "/lock/", "/api/awake/", "/manifest.webmanifest", "/sw.js", "/offline/", "/try/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and not user.onboarded_at and request.path != "/" and not request.path.startswith(self.OPEN):
            return redirect("hello")
        return self.get_response(request)
