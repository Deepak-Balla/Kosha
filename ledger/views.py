from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from companion import moves
from companion.forms import AccountForm, BalanceForm, PaymentForm, RegularForm
from companion.web import back, figures, oops, pop, say, slow_down, snap
from engine import dates, textin
from engine.categories import CATEGORIES, CHOICES
from engine.recurring import CADENCE_WORDS, kind_of
from engine.statements import CantRead

from . import services
from .models import Recurring


@login_required
def activity(request):
    """Every payment, month by month, with where it went."""
    s = snap(request)
    first = s.today.replace(day=1)
    try:
        y, m = (int(x) for x in request.GET.get("m", "").split("-"))
        picked = min(first, first.replace(year=y, month=m)) if 1990 < y < 2200 else first
    except ValueError:
        picked = first
    q, cat = request.GET.get("q", "").strip()[:60], request.GET.get("cat", "")
    after = dates.add_months(picked, 1)
    rows = request.user.transactions.select_related("account")
    if q:
        rows = rows.filter(Q(merchant__icontains=q) | Q(description__icontains=q))     # searching looks through everything
    else:
        rows = rows.filter(date__gte=picked, date__lt=after)
    month_rows = [t for t in rows] if not q else []
    if cat in CATEGORIES:
        rows = rows.filter(category=cat)
    spend = {}
    for t in month_rows:
        if t.amount < 0 and t.cat.group in ("need", "life", "debt", "fee"):
            spend[t.category] = spend.get(t.category, 0) - t.amount
    ranked = sorted(spend.items(), key=lambda kv: -kv[1])
    top = ranked[0][1] if ranked else 1
    page = Paginator(rows, 60).get_page(request.GET.get("page"))
    return render(request, "ledger/activity.html", {
        "s": s, "page": page, "picked": picked, "previous": dates.add_months(picked, -1), "next": after if after <= first else None,
        "bars": [{"cat": CATEGORIES[k], "amount": v, "width": max(2, round(v * 100 / top)), "feeling": s.tastes.get(k)} for k, v in ranked],
        "out": sum(spend.values()), "came_in": sum(t.amount for t in month_rows if t.amount > 0 and t.cat.group == "income"),
        "q": q, "cat": cat, "cat_label": CATEGORIES[cat].label if cat in CATEGORIES else "", "choices": CHOICES,
        "form": PaymentForm(user=request.user, initial={"day": s.today}),
        "uploads": request.user.uploads.filter(confirmed=True).select_related("account").order_by("-id")[:5],
    })


@login_required
@require_POST
def quick_add(request):
    """'250 chai', or a pasted bank message."""
    s, small = snap(request), "application/json" in request.headers.get("Accept", "")      # small: the widget is asking
    parsed = textin.quick(request.POST.get("text", "")[:700], request.user.currency, s.today, request.user.pack.day_first)
    problem = parsed.problem or ("" if s.main_account else "Add an account first, then you can log payments.")
    if problem:
        if small:
            return JsonResponse({"error": problem}, status=400)
        oops(request, problem)
    else:
        was = None if small else figures(request.user)
        t = services.record(request.user, s.main_account, parsed.day, parsed.amount, parsed.description, parsed.source)
        services.refresh_recurring(request.user)
        verb = "in from" if t.amount > 0 else "for"
        done = f"{s.money(abs(t.amount), True)} {verb} {t.merchant}, {dates.day_name(t.date, s.today)}. Filed under {t.cat.label}."
        if small:
            return JsonResponse({"ok": True, "text": done})
        pop(request, done, was)
    return back(request)


@login_required
@require_POST
def add_payment(request):
    form = PaymentForm(request.POST, user=request.user)
    if form.is_valid():
        d, was = form.cleaned_data, figures(request.user)
        t = services.record(request.user, d["account"], d["day"], d["amount"] if d["way"] == "in" else -d["amount"], d["description"], category=d["category"] or None)
        services.refresh_recurring(request.user)
        pop(request, f"Added {request.user.money(abs(t.amount), True)} {'from' if t.amount > 0 else 'for'} {t.merchant}.", was)
    else:
        oops(request, form.first_error)
    return back(request, "activity")


@login_required
@require_POST
def change_payment(request, pk):
    t = get_object_or_404(request.user.transactions, pk=pk)
    if request.POST.get("do") == "delete":
        t.delete()
        services.refresh_recurring(request.user)
        say(request, "Removed.")
    elif request.POST.get("category") in CATEGORIES:
        slug = request.POST["category"]
        n = services.teach(request.user, t, slug)
        extra = f" {n} payments updated, and new ones will follow." if n > 1 else " We'll remember that."
        say(request, f"{t.merchant} is now {CATEGORIES[slug].label}.{extra}")
    return back(request, "activity")


# ---------------------------------------------------------------- statements
@login_required
@slow_down("statement", 40, 3600)
def add_statement(request):
    accounts = list(request.user.accounts.all())
    context = {"accounts": accounts, "pack": request.user.pack}
    if request.method == "POST":
        file, account = request.FILES.get("file"), next((a for a in accounts if str(a.id) == request.POST.get("account")), None)
        if not account:
            context["problem"] = "Choose which account this statement belongs to."
        elif not file:
            context["problem"] = "Choose a file first."
        elif file.size > settings.MAX_STATEMENT_BYTES:
            context["problem"] = "That file is over 10 MB. Try a shorter period."
        else:
            try:
                upload, parsed = services.prepare_upload(request.user, account, file.name, file.read(), request.POST.get("password", ""))
                request.session["unsure"] = parsed.unsure_signs
                return redirect("check_statement", upload.id)
            except CantRead as e:
                context["problem"] = str(e)
    return render(request, "ledger/add_statement.html", context)


@login_required
def check_statement(request, pk):
    upload = get_object_or_404(request.user.uploads.select_related("account"), pk=pk, confirmed=False)
    if request.method == "POST":
        keep = {int(i) for i in request.POST.getlist("keep") if i.isdigit()}
        form = AccountForm({"name": "x", "kind": "everyday", "balance": request.POST.get("balance")}, user=request.user)
        form.is_valid()
        if "balance" in form.errors:
            oops(request, "Please check the balance you typed.")
        elif not keep:
            oops(request, "Nothing was ticked, so nothing was added.")
        else:
            n = services.confirm_upload(upload, keep, form.cleaned_data["balance"], flip=request.POST.get("flip") == "1")
            say(request, f"{n} payments added. Kosha now knows you a lot better.")
            return redirect("home")
    from datetime import date
    rows = [{"i": i, "day": date.fromisoformat(r["d"]), "amount": r["a"], "merchant": r["m"], "text": r["t"], "cat": CATEGORIES[r["c"]], "status": r["s"]} for i, r in enumerate(upload.rows)]
    rows.reverse()
    fresh = [r for r in rows if r["status"] == "new"]
    balance = services.likely_balance(upload)
    return render(request, "ledger/check_statement.html", {
        "upload": upload, "rows": rows, "fresh": len(fresh), "have": len([r for r in rows if r["status"] == "have"]), "maybe": len([r for r in rows if r["status"] == "maybe"]),
        "first": rows[-1]["day"], "last": rows[0]["day"], "out": -sum(r["amount"] for r in fresh if r["amount"] < 0), "came_in": sum(r["amount"] for r in fresh if r["amount"] > 0),
        "balance_form": AccountForm(user=request.user, initial={"balance": balance if balance is not None else upload.account.balance}),
        "from_statement": balance is not None, "unsure": request.session.get("unsure", False),
    })


@login_required
@require_POST
def undo_statement(request, pk):
    services.undo_upload(get_object_or_404(request.user.uploads, pk=pk, confirmed=True))
    say(request, "That statement has been taken out again.")
    return redirect("activity")


# ---------------------------------------------------------------- regular payments
@login_required
def regular(request):
    s = snap(request)
    form = RegularForm(request.POST or None, user=request.user, initial={"next_date": s.today})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        amount = d["amount"] if d["way"] == "in" else -d["amount"]
        category = "income" if d["way"] == "in" else d["category"]
        Recurring.objects.update_or_create(
            user=request.user, name=d["name"].strip(), kind=kind_of(category, d["name"].strip(), amount),
            defaults=dict(category=category, cadence=d["cadence"], amount=amount, first_amount=amount, next_date=d["next_date"], day=d["next_date"].day, by_hand=True, cancelled_on=None, ignored=False))
        pop(request, f"{d['name']} added to your forecast.")
        return redirect("regular")
    groups = [(label, icon, [r for r in s.active if r.kind == kind]) for kind, label, icon in
              (("bill", "Bills", "receipt"), ("subscription", "Subscriptions", "repeat"), ("loan", "Loan payments", "credit-card"), ("income", "Money in", "wallet"))]
    for _, _, rows in groups:
        for r in rows:
            r.often = CADENCE_WORDS[r.cadence]
            r.form = RegularForm(user=request.user, auto_id=f"r{r.id}_%s", initial={
                "name": r.name, "way": "in" if r.amount > 0 else "out", "amount": abs(r.amount), "category": r.category, "cadence": r.cadence, "next_date": max(r.next_date, s.today)})
    return render(request, "ledger/regular.html", {
        "s": s, "form": form, "groups": [g for g in groups if g[2]], "total": sum(r.monthly for r in s.active if r.amount < 0),
        "cancelled": [r for r in s.recurring if r.cancelled_on],
    })


@login_required
@require_POST
def change_regular(request, pk):
    r, do = get_object_or_404(request.user.recurring, pk=pk), request.POST.get("do")
    if do == "cancel":
        r.cancelled_on = request.user.today()
        r.save(update_fields=["cancelled_on"])
        say(request, f"{r.name} is out of your forecast. If it charges you again, we'll tell you.")
    elif do == "restore":
        r.cancelled_on = None
        r.save(update_fields=["cancelled_on"])
        say(request, f"{r.name} is back in your forecast.")
    elif do == "protect":
        r.protected = not r.protected
        r.save(update_fields=["protected"])
        say(request, f"{r.name} is protected. We won't suggest cutting it." if r.protected else f"{r.name} is no longer protected.")
    elif do == "delete":
        r.ignored = True
        r.save(update_fields=["ignored"])
        say(request, f"Removed. {r.name} won't be treated as regular.")
    elif do == "edit":
        form = RegularForm(request.POST, user=request.user)
        if form.is_valid():
            d = form.cleaned_data
            if d["next_date"] != max(r.next_date, request.user.today()):
                r.day = d["next_date"].day
            r.cadence, r.next_date, r.by_hand = d["cadence"], d["next_date"], True
            r.amount = d["amount"] if r.amount > 0 else -d["amount"]
            if r.amount < 0:
                r.category = d["category"]
            r.save()
            say(request, f"{r.name} updated.")
        else:
            oops(request, form.first_error)
    return back(request, "regular")


# ---------------------------------------------------------------- accounts
@login_required
def accounts(request):
    s = snap(request)
    form = AccountForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        request.user.accounts.create(name=d["name"], kind=d["kind"], opening=d["balance"])
        pop(request, f"{d['name']} added.")
        return redirect("accounts")
    for a in s.accounts:
        a.form = AccountForm(user=request.user, auto_id=f"a{a.id}_%s", initial={"name": a.name, "kind": a.kind, "balance": a.balance})
    return render(request, "ledger/accounts.html", {"s": s, "form": form, "sources": [a for a in moves.everyday(s) if a.free > 0]})


@login_required
@require_POST
def change_account(request, pk):
    a = get_object_or_404(request.user.accounts, pk=pk)
    if request.POST.get("do") == "delete":
        if request.user.accounts.count() == 1:
            oops(request, "Kosha needs at least one account to work with.")
        else:
            a.delete()
            services.refresh_recurring(request.user)
            say(request, f"{a.name} and its payments were removed.")
        return redirect("accounts")
    form = AccountForm(request.POST, user=request.user)
    if form.is_valid():
        d = form.cleaned_data
        a.name, a.kind = d["name"], d["kind"]
        a.save(update_fields=["name", "kind"])
        if d["balance"] != a.balance:
            a.set_balance(d["balance"])
        say(request, f"{a.name} updated.")
    else:
        oops(request, form.first_error)
    return redirect("accounts")


@login_required
@require_POST
def check_balance(request, pk):
    """From the balance card: 'yes, still right', or what the bank app really says."""
    a = get_object_or_404(request.user.accounts, pk=pk)
    if request.POST.get("do") == "same":
        a.still_right()
        say(request, "Thanks. Your forecast is standing on solid ground.")
        return back(request)
    form = BalanceForm(request.POST, user=request.user)
    if not form.is_valid():
        oops(request, form.first_error)
        return back(request)
    now, gap, money, was = form.cleaned_data["balance"], a.balance - form.cleaned_data["balance"], request.user.money, figures(request.user)
    if request.POST.get("log") and gap > 0 and a.spendable:
        # Yesterday, not today: it was spent some time since the last check, and shouldn't use up what's safe to spend today.
        services.record(request.user, a, request.user.today() - timedelta(days=1), -gap, "Forgotten small things", category="other")
        done = f"Your bank shows {money(now, True)} in {a.name}. We added {money(gap, True)} of forgotten spending under yesterday."
    else:
        done = f"Your bank shows {money(now, True)} in {a.name}." + (f" That's {money(abs(gap), True)} {'less' if gap > 0 else 'more'} than we had." if gap else "")
    a.set_balance(now)
    pop(request, done, was)
    return back(request)
