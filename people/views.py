import secrets

from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from companion.forms import RhythmForm
from companion.models import Taste
from companion.web import back, oops, say, slow_down, snap
from engine.categories import CATEGORIES, DONT_MIND, LIFE, LOVES
from engine.money import CURRENCIES
from engine.packs import PACKS

from .demo import build_ravi
from .forms import HelloForm, SignupForm
from .models import User
from .services import export, finish_hello

BACKEND = "django.contrib.auth.backends.ModelBackend"


def welcome(request):
    return render(request, "welcome.html")


@slow_down("signup", 15, 3600)
def signup(request):
    if request.user.is_authenticated and not request.user.is_demo:
        return redirect("home")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = User.objects.create_user(form.cleaned_data["email"], form.cleaned_data["password"])
        login(request, user, backend=BACKEND)
        return redirect("hello")
    return render(request, "people/signup.html", {"form": form})


@require_POST
@slow_down("demo", 20, 3600)
def try_demo(request):
    """Each visitor gets their own private Ravi, deleted a day later."""
    user = User.objects.create_user(f"ravi-{secrets.token_hex(6)}@demo.invalid", None, is_demo=True)
    build_ravi(user)
    login(request, user, backend=BACKEND)
    return redirect("home")


@login_required
def hello(request):
    if request.user.onboarded_at:
        return redirect("home")
    form = HelloForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        finish_hello(request.user, form.cleaned_data)
        say(request, f"You're all set, {request.user.first_name}.")
        return redirect("home")
    return render(request, "people/hello.html", {
        "form": form, "packs": PACKS.values(), "currencies": CURRENCIES, "loves": LOVES, "dont_mind": DONT_MIND, "days": range(1, 32),
        "symbols": {p.code: CURRENCIES[p.currency][0] for p in PACKS.values()} | {c: v[0] for c, v in CURRENCIES.items()},
    })


@login_required
def you(request):
    user = request.user
    initial = {f: getattr(user, f) for f in ("pay_rhythm", "pay_amount", "payday_day", "payday_anchor")}
    form = RhythmForm(request.POST or None, user=user, initial=initial)
    if request.method == "POST" and form.is_valid():
        form.save(user)
        say(request, "Saved. Your forecast is up to date.")
        return redirect("you")
    from django.conf import settings
    return render(request, "people/you.html", {"form": form, "ai_possible": bool(settings.ANTHROPIC_API_KEY), "s": snap(request)})


@login_required
@require_POST
def switches(request):
    """The on/off choices in You."""
    user, name = request.user, request.POST.get("name")
    if name in ("email_alerts", "ai_allowed"):
        setattr(user, name, request.POST.get("on") == "1")
        user.save(update_fields=[name])
        say(request, "Saved.")
    elif name == "name" and request.POST.get("value", "").strip():
        user.name = request.POST["value"].strip()[:60]
        user.save(update_fields=["name"])
        say(request, "Saved.")
    return back(request, "you")


@login_required
def taste(request):
    user = request.user
    if request.method == "POST":
        for slug in LIFE:
            feeling = request.POST.get(slug)
            if feeling in dict(Taste.FEELINGS):
                Taste.objects.update_or_create(user=user, category=slug, defaults={"feeling": feeling})
        say(request, "Got it. Kosha will protect what you love.")
        return redirect("taste")
    s = snap(request)
    days = min(max(s.data_days, 1), 90)
    spend = {}
    for t in s.txns:
        if t.amount < 0 and (s.today - t.date).days < days:
            spend[t.category] = spend.get(t.category, 0) - t.amount
    rows = [{"cat": CATEGORIES[slug], "monthly": spend.get(slug, 0) * 30 // max(days, 30), "feeling": s.tastes.get(slug, "neutral")} for slug in LIFE]
    rows.sort(key=lambda r: -r["monthly"])
    total = {f: sum(r["monthly"] for r in rows if r["feeling"] == f) for f in ("joy", "neutral", "indifferent")}
    return render(request, "people/taste.html", {"rows": rows, "total": total, "all": sum(total.values()), "feelings": Taste.FEELINGS})


@login_required
def download(request):
    response = HttpResponse(export(request.user), content_type="application/zip")
    response["Content-Disposition"] = 'attachment; filename="my-kosha-data.zip"'
    return response


@login_required
@require_POST
def delete_me(request):
    user = request.user
    if user.is_staff:
        oops(request, "Admin accounts are removed from the admin site.")
        return redirect("you")
    if not user.is_demo and not user.check_password(request.POST.get("password", "")):
        oops(request, "That password didn't match, so nothing was deleted.")
        return redirect("you")
    logout(request)
    user.delete()
    say(request, "Your account and everything in it is gone. Take care.")
    return redirect("welcome")
