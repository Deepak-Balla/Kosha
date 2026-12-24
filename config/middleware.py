from django.shortcuts import redirect

# Kosha loads nothing from other websites, so the browser can be told to refuse everything else.
_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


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


class FinishOnboarding:
    """New people meet the onboarding chat before anything else."""

    OPEN = ("/hello/", "/logout/", "/admin/", "/static/", "/you/delete/", "/password/", "/health/", "/manifest.webmanifest", "/sw.js", "/offline/", "/try/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and not user.onboarded_at and request.path != "/" and not request.path.startswith(self.OPEN):
            return redirect("hello")
        return self.get_response(request)
