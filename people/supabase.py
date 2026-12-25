"""Sign-in with Supabase Auth (optional): passwords, email codes and Google, the same service Ballava uses.

Kosha's server talks to Supabase; the browser never does. Supabase checks the password, the emailed code or Google and
answers with a short-lived token, we ask it who the token belongs to, and then start Kosha's own session.
Switched on by SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY. SUPABASE_SECRET_KEY is optional: with it, deleting a Kosha
account also deletes its sign-in at Supabase.
"""
import json
import logging
import secrets
import urllib.error
import urllib.request
import uuid
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache

from .security import Problem

log = logging.getLogger("kosha")
UNREACHABLE = "The sign-in service couldn't be reached. Please try again in a minute."
WORDS = {
    "invalid_credentials": "That email and password don't match. Try again?",      # the same words as in doors.py, so they give nothing away
    "email_not_confirmed": "Please confirm your email first.",
    "user_already_exists": "There's already an account with this email. Try signing in.",
    "email_exists": "There's already an account with this email. Try signing in.",
    "otp_expired": "That code isn't right, or it has expired. Check it, or ask for a new one.",
    "weak_password": "Please choose a stronger password.",
    "same_password": "That's already your password. Please choose a different one.",
    "over_email_send_rate_limit": "Too many emails were sent just now. Please wait a few minutes.",
    "over_request_rate_limit": "That's a lot of tries. Please wait a few minutes.",
    "signup_disabled": "New accounts are closed right now.",
    "email_address_invalid": "Please check that email address.",
    "user_banned": "This account can't sign in.",
}


class Refused(Problem):
    def __init__(self, message, code=""):
        super().__init__(message)
        self.code = code


def enabled():
    return bool(settings.SUPABASE_URL and settings.SUPABASE_PUBLISHABLE_KEY)


def _call(path, body=None, method="POST", token=None, secret=False, timeout=12):
    """(status, JSON) from Supabase Auth."""
    key = settings.SUPABASE_SECRET_KEY if secret else settings.SUPABASE_PUBLISHABLE_KEY
    headers = {"apikey": key, "Content-Type": "application/json", "User-Agent": "kosha-server"}
    if token or key.startswith("eyJ"):              # the older kind of key is also a token
        headers["Authorization"] = "Bearer " + (token or key)
    req = urllib.request.Request(settings.SUPABASE_URL + "/auth/v1" + path, headers=headers, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            data = json.loads(err.read() or b"{}")
        except ValueError:
            data = {}
        return err.code, data if isinstance(data, dict) else {}
    except (OSError, ValueError) as err:
        log.warning("Supabase could not be reached: %s", err)
        raise Problem(UNREACHABLE) from err


def _ask(path, body=None, method="POST", token=None):
    """Like _call, but anything except success becomes words for the person."""
    status, data = _call(path, body, method, token)
    if 200 <= status < 300:
        return data
    code = str(data.get("error_code") or data.get("error") or "")
    if status >= 500:
        log.warning("Supabase answered %s on %s: %s", status, path, str(data.get("msg") or "")[:200])
    raise Refused(WORDS.get(code) or (WORDS["over_request_rate_limit"] if status == 429 else "Signing in didn't work. Please try again."), code)


def project():
    """What's switched on in the Supabase project. Remembered for five minutes."""
    data = cache.get("supabase-settings")
    if data is None:
        try:
            status, data = _call("/settings", method="GET", timeout=5)
        except Problem:
            status, data = 0, {}
        data = data if status == 200 else {}
        cache.set("supabase-settings", data, 300 if data else 20)
    return data


def has_google():
    return enabled() and bool((project().get("external") or {}).get("google"))


# ---------------------------------------------------------------- email and password
def sign_in(email, password):
    return _ask("/token?grant_type=password", {"email": email, "password": password})["access_token"]


def send(kind, email, back):
    """An email with a code. kind: 'recovery', or 'email' to sign in (a new address makes an account)."""
    at = "?" + urlencode({"redirect_to": back})
    if kind == "recovery":
        _ask("/recover" + at, {"email": email})
    else:
        _ask("/otp" + at, {"email": email, "create_user": True})


def check(kind, email, code):
    return _ask("/verify", {"email": email, "token": code.strip(), "type": kind})["access_token"]


def set_password(token, password):
    try:
        _ask("/user", {"password": password}, "PUT", token)
    except Refused as p:
        if p.code != "same_password":           # already what they want
            raise


def forget_password(token):
    """Someone could have signed up at Supabase with this address before its owner did. Whatever password they chose stops working."""
    set_password(token, secrets.token_urlsafe(32) + "aA1!")


def finish(token):
    """Kosha's own session has started, so this one isn't needed any more."""
    try:
        _call("/logout?scope=local", method="POST", token=token, timeout=4)
    except Problem:
        pass


# ---------------------------------------------------------------- Google, through Supabase
def google_url(challenge, back):
    return settings.SUPABASE_URL + "/auth/v1/authorize?" + urlencode(
        {"provider": "google", "redirect_to": back, "code_challenge": challenge, "code_challenge_method": "s256"})


def google_token(code, verifier):
    return _ask("/token?grant_type=pkce", {"auth_code": code, "code_verifier": verifier})["access_token"]


# ---------------------------------------------------------------- who is it?
def person(token):
    """{'supabase_id', 'email', 'name', 'proven'} for a token. Asks Supabase, so a made-up or expired one fails."""
    token = str(token or "")
    if not 20 < len(token) < 5000 or any(c.isspace() or ord(c) > 126 for c in token):
        raise Problem("Please sign in again.")
    status, u = _call("/user", method="GET", token=token)
    if status != 200:
        raise Problem("That sign-in has expired. Please sign in again.")
    email = str(u.get("email") or "").strip().lower()
    if u.get("is_anonymous") or not email:
        raise Problem("Please sign in with an email address.")
    if not (u.get("email_confirmed_at") or u.get("confirmed_at")):
        raise Refused(WORDS["email_not_confirmed"], "email_not_confirmed")
    try:
        uid = uuid.UUID(str(u.get("id")))
    except ValueError:
        raise Problem(UNREACHABLE) from None
    meta = u.get("user_metadata") if isinstance(u.get("user_metadata"), dict) else {}
    # With "Confirm email" switched off in Supabase, addresses count as confirmed without anyone checking. Then only
    # Google's word is good enough to open an account that already exists here.
    by_google = False
    for i in u.get("identities") or []:
        facts = (i or {}).get("identity_data") or {}
        by_google |= i.get("provider") == "google" and str(facts.get("email") or "").lower() == email and facts.get("email_verified") is True
    return {"supabase_id": str(uid), "email": email, "name": str(meta.get("name") or meta.get("full_name") or "").strip()[:60],
            "proven": by_google or project().get("mailer_autoconfirm") is False}


def delete_person(supabase_id):
    """Removes someone's sign-in at Supabase when their Kosha account goes. Never stops the deletion here."""
    if not (supabase_id and enabled() and settings.SUPABASE_SECRET_KEY):
        return
    try:
        status, _ = _call(f"/admin/users/{supabase_id}", method="DELETE", secret=True)
    except Problem:
        status = 0
    if status not in (200, 204, 404):
        log.warning("Could not delete a sign-in at Supabase (status %s). Remove it in the Supabase dashboard.", status)
