"""Phone and browser alerts: signing a device up, and telling it things (the encryption is in push.py)."""
import json
import re

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from . import push
from .models import PushSubscription
from .web import slow_down

MOST = 10       # devices per person
ALSO = ("plan:", "balance:")        # good-to-know alerts worth a buzz; everything marked "warn" is too


COOKIE = "kosha_device"         # which of our devices this browser is. It outlives the session, so the next person here can't get the last one's alerts


def here(request):
    """The alerts switched on in this browser, whoever by."""
    seal = request.get_signed_cookie(COOKIE, default="") if request else ""
    return PushSubscription.objects.filter(pk=seal).first() if seal.isdecimal() else None


def mine(request):
    row = here(request)
    return row if row and row.user_id == request.user.pk else None


@receiver(user_logged_out)
def _left(sender, request, user, **_):
    row = here(request)
    if row and user and row.user_id == user.pk:
        row.delete()


@receiver(user_logged_in)
def _someone_else(sender, request, user, **_):
    row = here(request)
    if row and row.user_id != user.pk:
        row.delete()


def _no_amounts(text):
    """A lock screen is no place for amounts."""
    from .templatetags.kosha import _AMOUNTS
    return _AMOUNTS.sub("•••", text)


def _send(row, message):
    result = push.send({"endpoint": row.endpoint, "p256dh": row.p256dh, "auth": row.auth}, message)
    if result == push.GONE:
        row.delete()
    return result is True


def tell(user):
    """Send what's new to every device of theirs, as one alert. Returns how many devices got it."""
    waiting = list(user.alerts.filter(pushed=False))
    if not waiting:
        return 0
    user.alerts.filter(id__in=[a.id for a in waiting]).update(pushed=True)
    worth = [a for a in waiting if not a.read and (a.tone == "warn" or a.key.startswith(ALSO))]
    if not worth or user.is_demo:
        return 0
    worth.sort(key=lambda a: a.tone != "warn")
    first, more = worth[0], len(worth) - 1
    message = {"title": _no_amounts(first.title), "body": _no_amounts(first.body)[:300] + (f" (And {more} more.)" if more else ""), "url": (first.link or "/") if not more else "/notices/", "tag": "kosha-morning"}
    return sum(_send(row, message) for row in user.devices.all())


@login_required
@require_POST
@slow_down("push", 20, 3600)
def subscribe(request):
    try:
        sub = json.loads(request.body[:5000])
        url, p256dh, auth = str(sub["endpoint"]), str(sub["keys"]["p256dh"]), str(sub["keys"]["auth"])
        good = len(url) <= 1000 and push.allowed(url) and re.fullmatch(r"[\w-]{80,100}=*", p256dh) and len(push.unb64u(p256dh)) == 65 and 16 <= len(push.unb64u(auth)) <= 64
    except (ValueError, KeyError, TypeError):
        good = False
    if not good or request.user.is_demo:
        return JsonResponse({"error": "This browser's alerts can't be used here. Try Chrome, Edge or Firefox."}, status=400)
    row, _ = PushSubscription.objects.update_or_create(endpoint=url, defaults={"user": request.user, "p256dh": p256dh, "auth": auth})
    for old in request.user.devices.order_by("-id")[MOST:]:
        old.delete()
    request.user.alerts.filter(pushed=False).update(pushed=True)        # only news from now on
    sent = _send(row, {"title": "Alerts are on", "body": "Kosha will tell you here when something needs attention. Amounts are never shown.", "url": "/you/#reminders", "tag": "kosha-hello"})
    answer = JsonResponse({"ok": True, "sent": sent})
    if row.pk:                          # None if the first alert said it's already gone
        answer.set_signed_cookie(COOKIE, str(row.pk), max_age=400 * 86400, httponly=True, samesite="Lax", secure=settings.HTTPS)
    return answer


@login_required
@require_POST
def unsubscribe(request):
    try:
        endpoint = str(json.loads(request.body[:5000])["endpoint"])
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "Which device?"}, status=400)
    request.user.devices.filter(endpoint=endpoint).delete()
    return JsonResponse({"ok": True})
