"""Small helpers used by every view."""
from functools import wraps

from django.contrib import messages
from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from .snapshot import Snapshot


def snap(request):
    return Snapshot(request.user)


def say(request, text):
    messages.success(request, text)


def oops(request, text):
    messages.error(request, text)


def back(request, fallback="home"):
    """Return to the page they came from, as long as it's ours."""
    url = request.POST.get("next", "")
    if url and url_has_allowed_host_and_scheme(url, {request.get_host()}, request.is_secure()):
        return redirect(url)
    return redirect(fallback)


def slow_down(name, times, seconds):
    """Limit POSTs per person (or per address when signed out)."""
    def wrap(view):
        @wraps(view)
        def inner(request, *args, **kw):
            if request.method == "POST":
                who = f"u{request.user.pk}" if request.user.is_authenticated else request.META.get("REMOTE_ADDR", "?")
                key = f"slow:{name}:{who}"
                cache.add(key, 0, seconds)
                try:
                    count = cache.incr(key)
                except ValueError:
                    count = 1
                if count > times:
                    return HttpResponse("That's a lot of tries. Please wait a few minutes and try again.", status=429, content_type="text/plain")
            return view(request, *args, **kw)
        return inner
    return wrap
