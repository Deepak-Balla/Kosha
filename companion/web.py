"""Small helpers used by every view."""
from functools import wraps

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from people.security import client_ip, limited

from .snapshot import Snapshot


def snap(request):
    return Snapshot(request.user)


def say(request, text):
    messages.success(request, text)


def figures(user):
    """What each account shows, what's saved in each jar and what's owed on each debt, right now."""
    s = Snapshot(user)
    return {**{("account", a.id): (a.name, a.net) for a in s.accounts}, **{("jar", j.id): (j.name, j.saved) for j in s.jars},
            **{("debt", d.id): (d.name, d.balance) for d in user.debts.all()}}


def pop(request, text, was=None):
    """Good news about money, in the middle of the screen. `was` is figures() from before: each one that changed is shown, old and new.

    A message can only carry text, so each change is a line of its own: name, before and after, with tabs between.
    """
    lines, money = [text], request.user.money
    if was is not None:
        for key, (name, now) in figures(request.user).items():
            before = was.get(key, (name, 0))[1]
            if before != now:
                lines.append("\t".join((name, money(before, True), money(now, True))))
    messages.success(request, "\n".join(lines), extra_tags="pop")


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
                who = f"u{request.user.pk}" if request.user.is_authenticated else client_ip(request)
                if limited(f"slow:{name}:{who}", times, seconds):
                    return HttpResponse("That's a lot of tries. Please wait a few minutes and try again.", status=429, content_type="text/plain")
            return view(request, *args, **kw)
        return inner
    return wrap
