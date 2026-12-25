"""Continue with Google: straight to Google with our own client, or through Supabase if that's what is set up."""
import base64
import hashlib
import json
import logging
import secrets
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

from django.conf import settings

from . import supabase
from .security import Problem

log = logging.getLogger("kosha")
AUTH, TOKEN = "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token"


def direct():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def ready():
    return direct() or supabase.has_google()


def start(session, back):
    """Where to send the browser. What's needed to finish stays in the session, so only this browser can."""
    state, nonce, verifier = (secrets.token_urlsafe(n) for n in (24, 24, 48))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    session["google"] = {"state": state, "nonce": nonce, "verifier": verifier, "back": back, "direct": direct(), "at": int(time.time())}
    if not direct():
        return supabase.google_url(challenge, back)
    return AUTH + "?" + urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID, "redirect_uri": back, "response_type": "code", "scope": "openid email profile",
        "state": state, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account"})


def finish(session, params):
    """Who came back from Google: a dict for people.doors, plus the Supabase token if there is one."""
    kept = session.pop("google", None)
    if params.get("error"):
        raise Problem("Google sign-in was cancelled.")
    if not kept or not params.get("code") or time.time() - kept["at"] > 900:
        raise Problem("That took too long, or started in another browser. Please try Google again.")
    if not kept["direct"]:
        token = supabase.google_token(params["code"], kept["verifier"])
        return supabase.person(token), token
    if not secrets.compare_digest(params.get("state", ""), kept["state"]):
        raise Problem("Please try Google again.")
    return _person(_exchange(params["code"], kept), kept["nonce"]), None


def _exchange(code, kept):
    body = urlencode({"code": code, "client_id": settings.GOOGLE_CLIENT_ID, "client_secret": settings.GOOGLE_CLIENT_SECRET,
                      "redirect_uri": kept["back"], "grant_type": "authorization_code", "code_verifier": kept["verifier"]}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN, data=body, method="POST"), timeout=12) as res:
            return json.loads(res.read())["id_token"]
    except urllib.error.HTTPError as err:
        log.warning("Google refused a sign-in: %s", err.read()[:300].decode("utf-8", "replace"))
    except (OSError, ValueError, KeyError) as err:
        log.warning("Google could not be reached: %s", err)
    raise Problem("Google sign-in didn't work just now. Please try again.")


def _person(id_token, nonce):
    """Reads the ID token. It came to us straight from Google over https, so its signature needn't be checked again (OpenID
    Connect 3.1.3.7), but who it was made for does."""
    try:
        part = id_token.split(".")[1]
        c = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (ValueError, IndexError, AttributeError):
        raise Problem("Google sign-in didn't work just now. Please try again.") from None
    good = (c.get("iss") in ("https://accounts.google.com", "accounts.google.com") and c.get("aud") == settings.GOOGLE_CLIENT_ID
            and c.get("exp", 0) > time.time() - 60 and c.get("nonce") == nonce and c.get("sub"))
    if not good:
        raise Problem("Google sign-in didn't work just now. Please try again.")
    if not c.get("email") or c.get("email_verified") is not True:
        raise Problem("Google hasn't confirmed that email address yet. Please use another way.")
    return {"google_id": str(c["sub"]), "email": c["email"].strip().lower(), "name": str(c.get("given_name") or c.get("name") or "")[:60], "proven": True}
