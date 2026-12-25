"""Small safety helpers: limits, mobile numbers and one-time sign-in codes."""
import ipaddress
import json
import logging
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from base64 import b64encode
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .models import Code

log = logging.getLogger("kosha")
MINUTES, TRIES = 10, 5
CHANNELS = {"whatsapp": "WhatsApp", "sms": "SMS"}


class Problem(Exception):
    """Something to tell the person, in plain words."""


# ---------------------------------------------------------------- limits
def limited(key, most, seconds):
    """Counts this use of `key`. True once it has been used more than `most` times in the window."""
    key = f"limit:{salted_hmac('limit', key).hexdigest()}"      # keys can hold emails and numbers, which a cache shouldn't
    cache.add(key, 0, seconds)
    try:
        return cache.incr(key) > most
    except ValueError:                                           # it ran out between the two lines above
        return False


def clear_limit(key):
    cache.delete(f"limit:{salted_hmac('limit', key).hexdigest()}")


def client_ip(request):
    """Where a request came from, for limits. One home has a whole IPv6 /64, so that counts as one address."""
    for raw in (settings.CLIENT_IP_HEADER and request.headers.get(settings.CLIENT_IP_HEADER), request.META.get("REMOTE_ADDR")):
        try:
            ip = ipaddress.ip_address((raw or "").strip())
        except ValueError:
            continue
        ip = getattr(ip, "ipv4_mapped", None) or ip
        return str(ip if ip.version == 4 else ipaddress.ip_network((int(ip), 64), strict=False))
    return "?"


# ---------------------------------------------------------------- mobile numbers
def clean_phone(raw):
    """'98765 43210' -> '+919876543210', or None."""
    s = re.sub(r"[\s().-]", "", str(raw or ""))
    if re.fullmatch(r"0?[6-9]\d{9}", s, re.ASCII):
        return "+91" + s[-10:]
    s = "+" + s[2:] if s.startswith("00") else s
    return s if re.fullmatch(r"\+[1-9]\d{7,14}", s, re.ASCII) else None


def masked(phone):
    """+91 ••••• ••210: enough to recognise your own number, not enough to learn someone else's."""
    return f"{phone[:3]}\u00a0•••••\u00a0••{phone[-3:]}"


def _ready(channel):
    s = settings
    return bool(s.WHATSAPP_TOKEN and s.WHATSAPP_PHONE_ID) if channel == "whatsapp" else bool(s.TWILIO_SID and s.TWILIO_TOKEN and s.TWILIO_FROM)


def real_channels():
    """The ways a code can really reach a phone."""
    return [c for c in CHANNELS if _ready(c)]


def channels():
    """The ways to offer. In test mode (your own computer, nothing set up) codes are shown on screen."""
    return real_channels() or (["test"] if settings.OTP_DEV_MODE else [])


# ---------------------------------------------------------------- codes
# Each code belongs to one `box`: what it's for and the browser that asked. It works nowhere else, and wrong guesses made
# in another browser can't use it up.
def _place(target, box):
    return salted_hmac("kosha.place", f"{box}|{target}", algorithm="sha256").hexdigest()


def _fingerprint(target, code):
    return salted_hmac("kosha.code", f"{target}|{code}", algorithm="sha256").hexdigest()


def _new_code(target, box):
    target, code = _place(target, box), f"{secrets.randbelow(900_000) + 100_000}"
    Code.objects.update_or_create(target=target, defaults={
        "fingerprint": _fingerprint(target, code), "expires_at": timezone.now() + timedelta(minutes=MINUTES), "tries": 0})
    if secrets.randbelow(50) == 0:
        Code.objects.filter(expires_at__lt=timezone.now() - timedelta(days=1)).delete()
    return code


def slow(target, ip, known=False):
    """known: this browser has signed in to that account before. It gets an allowance of its own, so a stranger asking for codes
    again and again can't keep the owner out."""
    if limited("codeip:" + ip, 20, 3600) or limited(("code:mine:" if known else "code:") + target, 5, 3600):
        raise Problem("That's a lot of codes. Please try again in an hour.")


def send_phone_code(phone, channel, ip, host="", box="", known=False):
    """Sends a new code. Returns it only in test mode, to be shown on screen; otherwise None."""
    ways = channels()
    if channel not in ways:
        channel = ways[0] if ways else None
    if not channel:
        raise Problem("Mobile sign-in isn't set up here yet. Please use your email.")
    if not any(phone.startswith("+" + cc) for cc in settings.PHONE_COUNTRY_CODES):
        raise Problem("We can't send codes to numbers in that country yet.")
    slow(phone, ip, known)
    code = _new_code(phone, box)
    if channel == "test":
        return code
    _whatsapp(phone, code) if channel == "whatsapp" else _sms(phone, code, host)
    return None


def send_email_code(email, ip, box="", known=False):
    slow(email, ip, known)
    code = _new_code(email, box)
    try:
        send_mail(f"{code} is your Kosha code", f"Your Kosha code is {code}. It works for {MINUTES} minutes.\n\n"
                  "Never share it. Nobody from Kosha will ask you for it.\nDidn't ask for a code? You can ignore this email.", None, [email])
    except OSError as err:              # includes every kind of mail server trouble
        log.warning("Email code failed: %s", err)
        raise Problem("We couldn't send the email just now. Please try again in a few minutes.") from err


@transaction.atomic
def _check(target, typed):
    row = Code.objects.select_for_update().filter(pk=target).first()
    if not row or row.expires_at < timezone.now():
        return "That code has expired. Please ask for a new one."
    if row.tries >= TRIES:
        row.delete()
        return "Too many wrong tries. Please ask for a new code."
    if not constant_time_compare(_fingerprint(target, re.sub(r"\D", "", str(typed or ""))[:12]), row.fingerprint):
        row.tries += 1
        row.save(update_fields=["tries"])
        return "That code isn't right. Please check it and try again."
    row.delete()                        # a code works once
    return ""


def check_code(target, typed, box=""):
    problem = _check(_place(target, box), typed)     # finished before we complain, so a wrong try is always counted
    if problem:
        raise Problem(problem)


# ---------------------------------------------------------------- senders
def _post(url, data, headers, way):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method="POST"), timeout=15):
            return
    except urllib.error.HTTPError as err:
        log.warning("%s code failed: %s %s", way, err.code, err.read()[:300].decode("utf-8", "replace"))
    except OSError as err:
        log.warning("%s code failed: %s", way, err)
    raise Problem(f"We couldn't send the code by {way}. Please try again.")


def _whatsapp(phone, code):
    """An authentication template ("123456 is your verification code.", with a button that copies it)."""
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone.lstrip("+"), "type": "template",
            "template": {"name": settings.WHATSAPP_TEMPLATE, "language": {"code": settings.WHATSAPP_LANGUAGE}, "components": [
                {"type": "body", "parameters": [{"type": "text", "text": code}]},
                {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]}]}}
    _post(f"{settings.WHATSAPP_API}/{settings.WHATSAPP_PHONE_ID}/messages", json.dumps(body).encode(),
          {"Authorization": "Bearer " + settings.WHATSAPP_TOKEN, "Content-Type": "application/json"}, "WhatsApp")


def _sms(phone, code, host):
    """The last line lets Android fill the code in by itself, on this site only."""
    text = f"Your Kosha code is {code}. It works for {MINUTES} minutes. Never share it with anyone." + (f"\n\n@{host} #{code}" if host else "")
    sender = settings.TWILIO_FROM
    fields = {"To": phone, "Body": text, ("MessagingServiceSid" if sender.startswith("MG") else "From"): sender}
    auth = b64encode(f"{settings.TWILIO_SID}:{settings.TWILIO_TOKEN}".encode()).decode()
    _post(f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_SID}/Messages.json", urllib.parse.urlencode(fields).encode(),
          {"Authorization": "Basic " + auth}, "SMS")
