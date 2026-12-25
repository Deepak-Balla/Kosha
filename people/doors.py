"""Every way in, and every way out.

- Email and password: Kosha's own, or checked by Supabase when that's set up.
- A code by email, or to a mobile number (WhatsApp or SMS). No password needed; a new address or number makes an account.
- Continue with Google.
All of them end in arrive(): it finds the person, or asks a newcomer to agree first and then makes their account.
Admins always use their own password.
"""
import logging
import secrets
import time
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth import views as auth
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from companion import devices
from companion.web import oops, say

from . import google, security, supabase
from .forms import SignupForm
from .models import User
from .security import Problem, clean_phone, client_ip, limited

BACKEND = "django.contrib.auth.backends.ModelBackend"
AGREE = "Please tick the box first, so we know you agree."
BEEN = "kosha_been"             # accounts this browser has signed in to: see _been_here
RECENT = 15 * 60
log = logging.getLogger("kosha")


# ---------------------------------------------------------------- small helpers
def _safe_next(request, url):
    return url if url and url_has_allowed_host_and_scheme(url, {request.get_host()}, request.is_secure()) else ""


def _email(raw):
    email = str(raw or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise Problem("Please check that email address.") from None
    return email


def _back(request):
    return request.build_absolute_uri(reverse("login"))


def email_codes():
    """Can we email someone a code?"""
    return supabase.enabled() or bool(settings.EMAIL_HOST) or settings.TESTING


def _is_someone(request):
    return request.user.is_authenticated and not request.user.is_demo


def guests_only(view):
    @wraps(view)
    def inner(request, *args, **kw):
        return redirect("home") if _is_someone(request) else view(request, *args, **kw)
    return never_cache(inner)


def _door(request, mode, problem="", status=200, **extra):
    """The sign-in page. mode: 'in' or 'up'."""
    way = request.POST.get("way") or request.GET.get("way") or "email"
    return render(request, "people/door.html", {
        "mode": mode, "problem": problem, "channels": [(c, security.CHANNELS.get(c, "")) for c in security.channels()], "test_mode": security.channels() == ["test"],
        "way": way if way == "phone" and security.channels() else "email", "google": google.ready(), "codes": email_codes(), "supabase": supabase.enabled(),
        "next": _safe_next(request, request.POST.get("next") or request.GET.get("next")), "email": request.POST.get("email", ""), "phone": request.POST.get("phone", ""), **extra}, status=status)


def _been_here(request, to):
    """Has this browser signed in to the account behind this email or number before? Strangers can't use up its limits."""
    user = User.objects.filter(email=to).first() or User.objects.filter(phone=to).first()
    return bool(user) and str(user.pk) in request.get_signed_cookie(BEEN, default="").split(".")


# ---------------------------------------------------------------- the end of every way in
def enter(request, user, next_url="", greet=""):
    login(request, user, backend=BACKEND)
    for left_over in ("newcomer", "door", "google", "after_google", "locked"):
        request.session.pop(left_over, None)
    request.session["seen"] = int(time.time())
    request.session["entered"] = int(time.time())
    security.clear_limit(f"pin:{user.pk}")          # they've just shown who they are, so the PIN starts afresh
    if greet:
        say(request, greet)
    if next_url and (user.onboarded_at or next_url.startswith("/admin/")):
        answer = redirect(next_url)
    else:
        answer = redirect("/admin/" if user.is_staff and not user.onboarded_at else "home")
    if not user.is_demo:
        been = [pk for pk in request.get_signed_cookie(BEEN, default="").split(".") if pk and pk != str(user.pk)]
        answer.set_signed_cookie(BEEN, ".".join([*been[-4:], str(user.pk)]), max_age=400 * 86400, httponly=True, samesite="Lax", secure=settings.HTTPS)
    return answer


def _known(who):
    """(The account this belongs to, something to tell them), linked up for next time. None for a newcomer."""
    user = None
    for key in ("supabase_id", "google_id", "phone"):
        if who.get(key):
            user = user or User.objects.filter(**{key: who[key]}).first()
    by_email = None if user or not who.get("email") else User.objects.filter(email=who["email"]).first()
    user = user or by_email
    if not user:
        return None
    if user.is_staff or user.is_demo or not user.is_active:
        raise Problem("This account can't sign in that way." + (" Admins use their email and password." if user.is_staff else ""))
    if who.get("test") and user.email:
        raise Problem("This account has an email now, so please sign in with that. On-screen test codes can't open it.")
    if by_email and not who.get("proven"):
        raise Problem("There's already an account with this email. Please sign in with your password.")
    greet = ""
    if by_email and user.prove_email():
        greet = "We've checked that this email is yours. To be safe, older ways into this account are off. You can set a new password under You."
    changed = [k for k in ("supabase_id", "google_id") if who.get(k) and str(getattr(user, k) or "") != who[k]]
    for k in changed:
        setattr(user, k, who[k])
    if changed:
        user.save(update_fields=changed)
    return user, greet


def _new_at_supabase(who):
    return not User.objects.filter(supabase_id=who["supabase_id"]).exists()


def arrive(request, who, next_url="", agreed=False, everywhere_else_out=False):
    """`who` is what we know for sure: an email, phone, google_id or supabase_id, and maybe a name."""
    found = _known(who)
    if found:
        if everywhere_else_out:
            found[0].sign_out_everywhere()
        return enter(request, found[0], next_url, found[1])
    if who.get("email") and not who.get("proven"):
        raise Problem("We need to check that this email is yours first. Please use “Email me a code”.")
    if not agreed:
        request.session["newcomer"] = {"who": who, "next": next_url, "at": int(time.time())}
        return redirect("agree")
    if limited("signup:" + client_ip(request), 20, 3600):
        raise Problem("Too many new accounts from here. Please try again later.")
    try:
        with transaction.atomic():
            user = User.objects.create_user(who.get("email"), None, name=who.get("name", ""), phone=who.get("phone"), google_id=who.get("google_id"),
                                            supabase_id=who.get("supabase_id"), email_verified=bool(who.get("email") and who.get("proven")), consent_at=timezone.now())
    except IntegrityError:              # two taps at once: the first one made it
        found = _known(who)
        if not found:
            raise Problem("Please try that once more.") from None
        user = found[0]
    return enter(request, user, next_url)


@guests_only
def agree(request):
    """A newcomer who came with a code or Google says yes to how their data is kept."""
    new = request.session.get("newcomer")
    if not new or time.time() - new["at"] > 1800:
        request.session.pop("newcomer", None)
        return redirect("login")
    problem = ""
    if request.method == "POST":
        if request.POST.get("agree"):
            try:
                return arrive(request, new["who"], new["next"], agreed=True)
            except Problem as p:
                problem = str(p)
        else:
            problem = AGREE
    return render(request, "people/agree.html", {"who": new["who"], "problem": problem})


# ---------------------------------------------------------------- email and password
def _own_password(user):
    """Does Kosha hold this person's password itself? (With Supabase on, that's admins and people from before.)"""
    return bool(user and user.has_usable_password() and (not supabase.enabled() or user.is_staff or not user.supabase_id))


@sensitive_post_parameters("password")
@guests_only
def sign_in(request):
    if request.method != "POST":
        return _door(request, "in")
    email, password, next_url = request.POST.get("email", "").strip().lower(), request.POST.get("password", "")[:200], _safe_next(request, request.POST.get("next"))
    key = f"login:{email}:{client_ip(request)}"
    if limited(key, 8, 900) or limited("login:" + client_ip(request), 60, 900):
        return _door(request, "in", "That's a lot of tries. Please wait 15 minutes and try again.", 429)
    try:
        known = User.objects.filter(email=email).first()
        if supabase.enabled() and not _own_password(known):
            try:
                token = supabase.sign_in(email, password)
            except supabase.Refused as p:
                if p.code != "email_not_confirmed":
                    raise
                return _ask_for_code(request, "first", email, next_url)
            who = supabase.person(token)
            supabase.finish(token)
            security.clear_limit(key)
            if _new_at_supabase(who):       # a password alone doesn't show whose address it is: anyone could have signed up with it
                return _ask_for_code(request, "first", email, next_url)
            return arrive(request, who, next_url)
        user = authenticate(request, username=email, password=password) if email else None
        if not user:
            raise Problem("That email and password don't match. Try again?")
        security.clear_limit(key)
        return enter(request, user, next_url)
    except Problem as p:
        return _door(request, "in", str(p))


@sensitive_post_parameters("password")
@guests_only
def sign_up(request):
    if request.method != "POST":
        return _door(request, "up")
    if limited("signuptry:" + client_ip(request), 40, 3600):        # before anything can say whether an address is taken
        return _door(request, "up", "That's a lot of tries. Please wait an hour and try again.", 429)
    form, next_url = SignupForm(request.POST, by_code=supabase.enabled()), _safe_next(request, request.POST.get("next"))
    if not form.is_valid():
        return _door(request, "up", form=form)
    if limited("signup:" + client_ip(request), 20, 3600):
        return _door(request, "up", "Too many new accounts from here. Please try again later.", 429)
    email = form.cleaned_data["email"]
    try:
        if supabase.enabled():              # first a code, then a password: nobody can plant one on someone else's address
            return _ask_for_code(request, "first", email, next_url, agreed=True)
        user = User.objects.create_user(email, form.cleaned_data["password"], consent_at=timezone.now())
    except Problem as p:
        return _door(request, "up", str(p))
    except IntegrityError:
        return _door(request, "up", "There's already an account with this email. Try signing in.")
    return enter(request, user, next_url)


# ---------------------------------------------------------------- codes
# kind: phone, email, add_phone, add_email; and with Supabase, recovery and first (a new account). Those two also choose a password.
NEEDS_PASSWORD = ("first", "recovery")


def _ask_for_code(request, kind, to, next_url="", agreed=False, channel="email"):
    """Send a code, and remember in this browser's session what it was for."""
    door = {"kind": kind, "to": to, "next": next_url, "agreed": agreed, "channel": channel, "box": kind + secrets.token_hex(8)}
    _send(request, door)
    request.session["door"] = door
    return redirect("check_code")


def _send(request, door):
    """Sends (or sends again). In test mode the code itself is kept to be shown."""
    to, ip, known = door["to"], client_ip(request), _been_here(request, door["to"])
    door.update(shown=None, at=int(time.time()))
    door.pop("token", None)
    if door["kind"] in ("phone", "add_phone"):
        door["shown"] = security.send_phone_code(to, door["channel"], ip, request.get_host().split(":")[0], door["box"], known)
    elif supabase.enabled():
        security.slow(to, ip, known)
        # Someone from before Supabase was switched on isn't known there yet, so a "recovery" code would never come
        old = User.objects.filter(email=to, supabase_id=None, is_staff=False).exists()
        door["type"] = "recovery" if door["kind"] == "recovery" and not old else "email"
        supabase.send(door["type"], to, _back(request))
        security.clear_limit("tries:" + door["box"])
    else:
        security.send_email_code(to, ip, door["box"], known)


@require_POST
@guests_only
def phone_code(request):
    try:
        phone = clean_phone(request.POST.get("phone"))
        if not phone:
            raise Problem("Please check that number. For example: 98765 43210.")
        channel = request.POST.get("channel") if request.POST.get("channel") in security.channels() else (security.channels() or [""])[0]
        return _ask_for_code(request, "phone", phone, _safe_next(request, request.POST.get("next")), channel=channel)
    except Problem as p:
        return _door(request, "in", str(p), way="phone" if security.channels() else "email")


@guests_only
def email_code(request):
    if not email_codes():
        return redirect("login")
    problem, next_url = "", _safe_next(request, request.POST.get("next") or request.GET.get("next"))
    if request.method == "POST":
        try:
            return _ask_for_code(request, "email", _email(request.POST.get("email")), next_url)
        except Problem as p:
            problem = str(p)
    return render(request, "people/email_code.html", {"problem": problem, "next": next_url, "email": request.POST.get("email", "")})


def _finish_code(request, door):
    """The code is typed: check it and do what it was for."""
    kind, to, typed = door["kind"], door["to"], request.POST.get("code", "")
    if limited("check:" + client_ip(request), 60, 900):
        raise Problem("That's a lot of tries. Please wait 15 minutes.")
    if kind in ("phone", "add_phone") or not supabase.enabled():
        security.check_code(to, typed, door["box"])
        if kind == "add_phone":
            return _save_phone(request, to)
        if kind == "add_email":
            return _save_email(request, to)
        who = {"phone": to, "test": door["channel"] == "test"} if kind == "phone" else {"email": to, "proven": True}
        return arrive(request, who, door["next"])

    # From here on it's Supabase's code
    password = request.POST.get("password", "")[:200] if kind in NEEDS_PASSWORD else ""
    if kind in NEEDS_PASSWORD:
        _good_password(password, to)
    if not door.get("token"):               # the code works once, so keep what it gave us even if something after this goes wrong
        if limited("tries:" + door["box"], security.TRIES, 3600):
            raise Problem("Too many wrong tries. Please ask for a new code.")
        door.update(token=supabase.check(door["type"], to, typed), typed=True)
        request.session["door"] = door
    token = door["token"]
    who = supabase.person(token)
    if who["email"] != to:
        raise Problem("That code was for a different email address.")
    who["proven"] = who["proven"] or bool(door.get("typed"))
    if password:
        supabase.set_password(token, password)
    elif _new_at_supabase(who):
        supabase.forget_password(token)
    supabase.finish(token)
    if kind == "add_email":
        return _save_email(request, to, supabase_id=who["supabase_id"])
    return arrive(request, who, door["next"], agreed=door["agreed"], everywhere_else_out=kind == "recovery")


def _good_password(password, email):
    try:
        validate_password(password, User(email=email))
    except ValidationError as err:
        raise Problem(" ".join(err.messages)) from None


@sensitive_post_parameters("password", "code")
@never_cache
def check_code(request):
    door = request.session.get("door")
    if not door or time.time() - door["at"] > 3600 or door["kind"].startswith("add_") != _is_someone(request):
        request.session.pop("door", None)
        return redirect("home" if _is_someone(request) else "login")
    problem = note = ""
    if request.method == "POST":
        try:
            if request.POST.get("again"):
                channel = request.POST["again"] if request.POST["again"] in security.channels() else door["channel"]
                door["channel"] = channel
                _send(request, door)
                request.session["door"] = door
                note = "A new code is on its way."
            else:
                answer = _finish_code(request, door)
                request.session.pop("door", None)
                return answer
        except Problem as p:
            problem = str(p)
    phone = door["kind"] in ("phone", "add_phone")
    others = [(c, security.CHANNELS[c]) for c in security.real_channels() if c != door["channel"]] if phone else []
    return render(request, "people/check_code.html", {
        "door": door, "phone": phone, "to": security.masked(door["to"]) if phone else door["to"], "way": security.CHANNELS.get(door["channel"], "email"), "others": others,
        "need_password": door["kind"] in NEEDS_PASSWORD, "have_token": bool(door.get("token")) and door["kind"] in NEEDS_PASSWORD, "problem": problem, "note": note, "links": supabase.enabled() and door["kind"] != "add_email"})


@require_POST
@guests_only
def from_link(request):
    """Someone tapped the link in Supabase's email instead of typing its code: the token comes back in the page's address
    (static/js/kosha.js hands it over). Only in the browser that asked for the email, so nobody can be signed in to an account
    that isn't theirs by opening a link they were sent."""
    door, token = request.session.get("door"), request.POST.get("token", "")
    if not supabase.enabled() or not door or door["kind"] in ("phone", "add_phone", "add_email") or time.time() - door["at"] > 3600:
        return _door(request, "in", "Your email is confirmed. Please sign in here.")
    try:
        who = supabase.person(token)
        if who["email"] != door["to"]:
            raise Problem("That link was for a different email address.")
        if door["kind"] in NEEDS_PASSWORD:
            door["token"] = token
            request.session["door"] = door
            return redirect("check_code")
        if who["proven"] and _new_at_supabase(who):
            supabase.forget_password(token)
        supabase.finish(token)
        request.session.pop("door", None)
        return arrive(request, who, door["next"], agreed=door["agreed"])
    except Problem as p:
        return _door(request, "in", str(p))


# ---------------------------------------------------------------- forgotten password
@guests_only
def forgot(request):
    if not supabase.enabled():
        return _own_reset(request)
    problem = ""
    if request.method == "POST":
        try:
            return _ask_for_code(request, "recovery", _email(request.POST.get("email")))
        except Problem as p:
            problem = str(p)
    return render(request, "people/reset.html", {"problem": problem, "by_code": True, "email": request.POST.get("email", "")})


def _own_reset(request):
    no_mail = not (settings.EMAIL_HOST or settings.TESTING)          # the link only reaches Kosha's log, so say so
    to = request.POST.get("email", "").strip().lower()
    if request.method == "POST" and (limited("reset:" + client_ip(request), 8, 3600) or limited(("reset:mine:" if _been_here(request, to) else "reset:") + to, 4, 3600)):
        return render(request, "people/reset.html", {"problem": "That's a lot of tries. Please wait an hour.", "no_mail": no_mail}, status=429)
    return auth.PasswordResetView.as_view(template_name="people/reset.html", email_template_name="people/reset_email.txt", subject_template_name="people/reset_subject.txt",
                                          extra_context={"no_mail": no_mail, "local": settings.LOCAL_ONLY})(request)


class NewPassword(auth.PasswordResetConfirmView):
    """The link in our own reset email. Opening it proves the address is theirs."""
    template_name = "people/reset_new.html"

    def form_valid(self, form):
        self.user.prove_email()
        self.user.sign_out_everywhere()
        return super().form_valid(form)


# ---------------------------------------------------------------- Google
@guests_only
def google_start(request):
    if not google.ready():
        return redirect("login")
    request.session["after_google"] = _safe_next(request, request.GET.get("next"))
    return redirect(google.start(request.session, request.build_absolute_uri(reverse("google_back"))))


@guests_only
def google_back(request):
    try:
        who, token = google.finish(request.session, request.GET)
        if token:
            if who["proven"] and _new_at_supabase(who):
                supabase.forget_password(token)
            supabase.finish(token)
        return arrive(request, who, request.session.pop("after_google", ""))
    except Problem as p:
        oops(request, str(p))           # a redirect, so the used-up code doesn't stay in the address bar
        return redirect("login")


# ---------------------------------------------------------------- signed in: how you sign in
def must_return(request):
    """Someone without a password here can only change how they sign in shortly after signing in."""
    return not _own_password(request.user) and time.time() - request.session.get("entered", 0) > RECENT


def _sure(request):
    """An open page isn't enough to add a way in: a minute at someone's computer shouldn't become a key to their account."""
    if must_return(request):
        raise Problem("To be safe, please sign in again first. Then you can change this.")
    if _own_password(request.user):
        if limited(f"password:{request.user.pk}", 10, 900):
            raise Problem("That's a lot of tries. Please wait 15 minutes.")
        if not request.user.check_password(request.POST.get("password_now", "")[:200]):
            raise Problem("That's not your password, so nothing was changed.")


def _tell_owner(user, what):
    if user.email and (settings.EMAIL_HOST or settings.TESTING):
        try:
            send_mail("Your Kosha account changed", f"{what}\n\nIf that was you, there's nothing to do. If not, sign in, change your password and tap “Sign out all” under You:\n{settings.SITE_URL}/you/", None, [user.email])
        except OSError as err:
            log.warning("Could not tell someone about a change: %s", err)


def _save_phone(request, phone):
    if User.objects.filter(phone=phone).exclude(pk=request.user.pk).exists():
        raise Problem("Another Kosha account already uses this number.")
    request.user.phone = phone
    try:
        with transaction.atomic():
            request.user.save(update_fields=["phone"])
    except IntegrityError:
        raise Problem("Another Kosha account already uses this number.") from None
    _tell_owner(request.user, "A mobile number was added, and can now be used to sign in.")
    say(request, "Saved. You can now sign in with your mobile number too.")
    return redirect("you")


@login_required
@require_POST
def my_phone(request):
    """Add, change or remove the mobile number. A code goes to the new number first."""
    user = request.user
    if request.POST.get("do") == "remove":
        if not user.email:
            oops(request, "Your mobile number is how you sign in, so it can't be removed. You can change it instead.")
        else:
            user.phone = None
            user.save(update_fields=["phone"])
            say(request, "Your number is removed.")
        return redirect("you")
    try:
        phone = clean_phone(request.POST.get("phone"))
        # Never with on-screen test codes: they'd let anyone at this computer into an account that has a password.
        if user.is_demo or not security.real_channels():
            raise Problem("Mobile codes aren't set up here yet.")
        if not phone:
            raise Problem("Please check that number. For example: 98765 43210.")
        if phone == user.phone:
            raise Problem("That's already your number.")
        _sure(request)
        channel = request.POST.get("channel") if request.POST.get("channel") in security.real_channels() else security.real_channels()[0]
        return _ask_for_code(request, "add_phone", phone, channel=channel)
    except Problem as p:
        oops(request, str(p))
        return redirect("you")


def _save_email(request, email, password=None, supabase_id=None):
    user = request.user
    user.email, user.email_verified = email, password is None
    fields = ["email", "email_verified"]
    if supabase_id:
        user.supabase_id = supabase_id
        fields.append("supabase_id")
    if password:
        user.set_password(password)
        fields.append("password")
    if user.phone and not security.real_channels():        # a test number was never proven, and test codes can't open this account now
        user.phone = None
        fields.append("phone")
    try:
        with transaction.atomic():
            user.save(update_fields=fields)
    except IntegrityError:
        raise Problem("There's already an account with this email. Please sign in with it instead.") from None
    if password:
        update_session_auth_hash(request, user)
    say(request, f"Saved. From now on, you can sign in with {email}.")
    return redirect("you")


@sensitive_post_parameters("password")
@login_required
@require_POST
def my_email(request):
    """Someone who came with a mobile number adds an email address. We send it a code; where Kosha can't send emails, they choose
    a password with it instead, just like signing up."""
    user = request.user
    try:
        if user.is_demo or user.email:
            raise Problem("Your account already has an email.")
        _sure(request)
        email = _email(request.POST.get("email"))
        if limited(f"add_email:{user.pk}", 10, 3600):
            raise Problem("That's a lot of tries. Please wait an hour.")
        if User.objects.filter(email=email).exists():
            raise Problem("There's already an account with this email. Please sign in with it instead.")
        if not email_codes():
            password = request.POST.get("password", "")[:200]
            _good_password(password, email)
            return _save_email(request, email, password=password)
        return _ask_for_code(request, "add_email", email)
    except Problem as p:
        oops(request, str(p))
        return redirect("you")


@sensitive_post_parameters()
@login_required
@never_cache
def my_password(request):
    """Change it, or set a first one (someone who came with Google or a code)."""
    user = request.user
    if user.is_demo or not user.email:
        return redirect("you")
    if supabase.enabled() and not _own_password(user):
        oops(request, "To change your password, sign out and tap “Forgot your password?”.")
        return redirect("you")
    if must_return(request):
        oops(request, "To be safe, please sign in again first. Then you can set a password.")
        return redirect("you")
    form = (PasswordChangeForm if user.has_usable_password() else SetPasswordForm)(user, request.POST or None)
    if request.method == "POST":
        if limited(f"password:{user.pk}", 10, 900):
            oops(request, "That's a lot of tries. Please wait 15 minutes.")
            return redirect("you")
        if form.is_valid():
            form.save()
            request.user.sign_out_everywhere(_this_device(request))
            update_session_auth_hash(request, form.user)
            say(request, "Password saved. Other devices have been signed out.")
            return redirect("you")
    return render(request, "people/password.html", {"form": form})


def _this_device(request):
    row = devices.mine(request)
    return row and row.pk


@login_required
@require_POST
def sign_out_others(request):
    request.user.sign_out_everywhere(_this_device(request))
    update_session_auth_hash(request, request.user)
    say(request, "Done. This is now the only place you're signed in.")
    return redirect("you")


# ---------------------------------------------------------------- app lock
@login_required
@require_POST
def set_lock(request):
    user, pin = request.user, request.POST.get("pin", "")
    if request.POST.get("do") == "off":
        user.lock_pin = ""
        say(request, "App lock is off.")
    elif not (pin.isascii() and pin.isdigit() and 4 <= len(pin) <= 6):
        oops(request, "A PIN is 4 to 6 numbers.")
        return redirect("you")
    elif len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210":
        oops(request, "That PIN is too easy to guess. Try another.")
        return redirect("you")
    else:
        user.lock_pin = make_password(pin)
        security.clear_limit(f"pin:{user.pk}")
        request.session["seen"] = int(time.time())
        say(request, "App lock is on. Kosha will ask for your PIN after 5 quiet minutes.")
    user.save(update_fields=["lock_pin"])
    return redirect("you")


@login_required
@require_POST
def lock_now(request):
    if request.user.lock_pin:
        request.session["locked"] = True
        request.session.cycle_key()         # a slow page still on its way in another tab can't save the unlocked session back
    return redirect("unlock")


def is_locked(request):
    """Has someone with a PIN been away too long?"""
    if not request.user.lock_pin:
        return False
    return bool(request.session.get("locked")) or time.time() - request.session.get("seen", 0) > settings.LOCK_AFTER


@sensitive_post_parameters("pin")
@login_required
@never_cache
def unlock(request):
    next_url = _safe_next(request, request.POST.get("next") or request.GET.get("next")) or "/"
    if not is_locked(request):
        return redirect(next_url)
    request.session["locked"] = True
    problem = ""
    if request.method == "POST":
        key = f"pin:{request.user.pk}"
        if limited(key, 5, 86400):          # a day, so patience doesn't help a guesser
            logout(request)
            oops(request, "Too many wrong PINs, so we signed you out to be safe.")
            return redirect("login")
        if check_password(request.POST.get("pin", "")[:10], request.user.lock_pin):
            security.clear_limit(key)
            request.session.pop("locked", None)
            request.session["seen"] = int(time.time())
            return redirect(next_url)
        problem = "That's not your PIN. Try again."
    return render(request, "people/unlock.html", {"problem": problem, "next": next_url})


@login_required
def awake(request):
    """A page someone is still reading says so, so the lock doesn't surprise them."""
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------- admin
def admin_door(request):
    """Admins sign in on the same page as everyone else, with the same limits."""
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect("/admin/")
        oops(request, "That page is only for the people who run Kosha.")
        return redirect("home")
    return redirect(reverse("login") + "?next=" + (_safe_next(request, request.GET.get("next")) or "/admin/"))


def privacy(request):
    return render(request, "people/privacy.html", {
        "owner": settings.SITE_OWNER, "contact": settings.PRIVACY_CONTACT, "supabase": supabase.enabled(), "google": google.ready(), "ai": bool(settings.ANTHROPIC_API_KEY),
        "senders": [n for c, n in (("whatsapp", "Meta (WhatsApp)"), ("sms", "Twilio (SMS)")) if c in security.real_channels()]})


def terms(request):
    return render(request, "people/terms.html", {"owner": settings.SITE_OWNER})
