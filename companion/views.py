import json
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from engine import dates, debts as debt_engine, packs, whatif
from engine.money import nice, parse, symbol, unit
from ledger.services import record

from . import alerts, balance, chat, moves, story
from .forms import BalanceForm, DebtForm, GoalForm, KForm, MoneyField, PlanForm
from .models import Debt, Move
from .web import back, figures, oops, pop, say, slow_down, snap


# ---------------------------------------------------------------- home
def chart_data(s, f=None):
    """The road to payday, ready for the chart."""
    f, base = f or s.forecast, unit(s.user.currency)
    return {
        "currency": s.user.currency, "symbol": s.money(0).replace("0", ""), "buffer": f.buffer / base,
        "points": [{"day": d.day.isoformat(), "label": dates.day_name(d.day, s.today), "short": dates.short_date(d.day), "value": d.balance / base, "text": s.money(d.balance),
                    "dues": [{"name": x.name, "text": s.money(x.amount), "out": x.amount < 0} for x in d.dues]} for d in f.days],
    }


@login_required
def home(request):
    s = snap(request)
    alerts.check(s)
    options = moves.candidates(s)
    done = request.user.moves.filter(day=s.today, answer="accepted").first()
    resting = bool(done) and s.forecast.status != "short" and "more" not in request.GET
    soon = [d for d in s.dues_until(s.today + timedelta(days=21)) if d.amount < 0][:5]
    return render(request, "home.html", {
        "s": s, "f": s.forecast, "move": None if resting else (options[0] if options else None), "done": done, "resting": resting, "more": len(options),
        "chart": chart_data(s), "soon": soon, "recent": request.user.transactions.all()[:5], "examples": request.user.pack.examples,
        "warnings": request.user.alerts.filter(read=False, tone="warn")[:1], "b": balance.picture(s), "balance_form": BalanceForm(user=request.user),
    })


@login_required
def widget(request):
    """Just your balance, in a small window of its own."""
    s = snap(request)
    return render(request, "widget.html", {"s": s, "f": s.forecast, "b": balance.picture(s), "now": timezone.localtime(timezone=ZoneInfo(request.user.timezone)), "examples": request.user.pack.examples})


@login_required
def live(request):
    """The parts of a page that refresh by themselves."""
    if request.GET.get("part") == "purse":
        return render(request, "parts/purse.html")
    s = snap(request)
    return render(request, "parts/widget.html", {"s": s, "f": s.forecast, "b": balance.picture(s), "now": timezone.localtime(timezone=ZoneInfo(request.user.timezone))})


@login_required
@require_POST
def answer_move(request):
    s, reply, was = snap(request), request.POST.get("reply", ""), figures(request.user)
    spec = moves.answer(s, request.POST.get("key", ""), reply)
    if not spec:
        oops(request, "That suggestion has changed since you opened the page. Here's the latest.")
    elif reply == "accepted":
        pop(request, spec.done, was)
    elif reply == "protected":
        say(request, "Understood. We'll leave that alone.")
    else:
        say(request, "No problem. Here's something else." if len(moves.candidates(snap(request))) else "No problem.")
    return redirect("home")


# ---------------------------------------------------------------- plan
@login_required
def plan(request):
    s = snap(request)
    return render(request, "plan/plan.html", {"s": s, "freed": s.plugged, "accepted": request.user.moves.filter(answer="accepted").count()})


class JarForm(KForm):
    amount = MoneyField(label="Amount")


def _jar_move(request, s, jar):
    """Put money in or take money out of a jar. `source` is an account. Without one, everyday money is used."""
    form = JarForm(request.POST, user=request.user)
    if not form.is_valid():
        oops(request, form.first_error)
        return
    amount, m, source, was = form.cleaned_data["amount"], s.money, request.POST.get("source", ""), figures(request.user)
    if request.POST.get("do") == "take":
        moves.take_from_jar(jar, amount, s.today)
        pop(request, f"{m(min(amount, jar.saved), True)} taken out of {jar.name}. That's what it's there for.", was)
        return
    accounts = [a for a in s.accounts if str(a.id) == source] or moves.everyday(s)
    if jar.kind == "cushion" and not all(a.spendable for a in accounts):
        oops(request, "Your cushion comes out of an everyday account. Savings are left alone.")
        return
    room = sum(max(0, a.free) for a in accounts)
    if amount > room:
        oops(request, f"You only have {m(room)} free there right now.")
        return
    moves.set_aside(jar, accounts, amount, s.today)
    pop(request, f"{m(amount, True)} set aside in {jar.name}.", was)


@login_required
def cushion(request):
    s = snap(request)
    if request.method == "POST":
        if request.POST.get("do") == "switch" and s.cushion:
            was = figures(request.user)
            amount = moves.out_of_savings(s)
            if amount is None:
                oops(request, "Your everyday accounts don't have that much free right now.")
            else:
                pop(request, "Your cushion now comes out of your everyday money. Your savings are left alone.", was)
            return back(request, "cushion")
        jar = moves.ensure_cushion(request.user, s.monthly_needs)
        _jar_move(request, s, next(j for j in snap(request).jars if j.id == jar.id))
        return back(request, "cushion")
    steps = [("1 week", s.monthly_needs * 7 // 30), ("1 month", s.monthly_needs), ("3 months", s.monthly_needs * 3), ("6 months", s.monthly_needs * 6)]
    steps = [{"name": n, "amount": a, "reached": s.cushion_saved >= a} for n, a in steps]
    goal = next((x for x in steps if not x["reached"]), steps[-1])
    top = goal["amount"] or 1
    entries, left = list(s.cushion.entries.select_related("account")[:12]) if s.cushion else [], s.cushion_saved
    for e in entries:                          # newest first, so walk back from what's there now
        e.after = left
        left -= e.amount
    return render(request, "plan/cushion.html", {
        "s": s, "steps": steps, "goal": goal, "percent": min(100, s.cushion_saved * 100 // top), "days": dates.cover(s.cushion_saved * 30 / s.monthly_needs) if s.monthly_needs else "",
        "entries": entries, "sources": [a for a in moves.everyday(s) if a.free > 0], "holding": [a for a in s.accounts if a.in_cushion],
        "in_savings": sum(a.in_cushion for a in s.accounts if not a.spendable),
    })


@login_required
def debts(request):
    s, user = snap(request), request.user
    form = DebtForm(request.POST or None, user=user)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        Debt.objects.create(user=user, name=d["name"], kind=d["kind"], balance=d["balance"], start_balance=d["balance"], rate=int((d["rate"] or 0) * 100),
                            payment=d["payment"], due_day=d["due_day"], recurring=d["recurring"])
        pop(request, f"{d['name']} is on your map. Seeing it is the hard part.")
        return redirect("debts")
    how = "quick_win" if request.GET.get("how") == "quick_win" else "save_most"
    base = unit(user.currency)
    extra = max(0, min(parse(request.GET.get("extra", ""), user.currency, typed=True) or 0, 10 ** 13))
    owed = [debt_engine.Owed(d.id, d.name, d.balance, d.rate, d.payment) for d in s.debts]
    now, faster = debt_engine.plan(owed, 0, how), debt_engine.plan(owed, extra, how)
    alone = {o.id: debt_engine.payoff(o.balance, o.rate, o.payment) for o in owed}
    line = {d.id: d for d in s.debts}
    ordered = []
    for n, i in enumerate(faster["order"], 1):
        d = line[i]
        d.place, d.solo, d.gone_in = n, alone[i], faster["finished"].get(i)
        d.gone_by = dates.add_months(s.today, d.gone_in) if d.gone_in else None
        d.solo_span = dates.span(d.solo.months) if d.solo.months else None
        d.percent = max(0, 100 - d.balance * 100 // max(d.start_balance, d.balance, 1))
        d.trap = None
        if d.kind == "card" and d.rate:
            t = debt_engine.minimum_trap(d.balance, d.rate, user.pack.card_min, base)
            d.trap = {"span": dates.span(t.months) if t.months else None, "interest": t.interest}
        d.per_hundred = debt_engine.in_words(d.rate)
        d.form = DebtForm(user=user, auto_id=f"d{d.id}_%s", initial={"name": d.name, "kind": d.kind, "balance": d.balance, "rate": d.rate / 100, "payment": d.payment, "due_day": d.due_day, "recurring": d.recurring_id})
        ordered.append(d)
    top = max(s.monthly_leftover, s.monthly_income // 10, 10 * base)
    return render(request, "plan/debts.html", {
        "s": s, "form": form, "debts": ordered, "total": sum(d.balance for d in s.debts), "how": how, "extra": extra, "extra_whole": extra // base,
        "symbol": symbol(user.currency), "paying": sum(d.payment for d in s.debts), "max_extra": max(nice(top, user.currency) // base, extra // base), "step": max(1, nice(top // 20, user.currency) // base),
        "now": now, "faster": faster, "now_span": dates.span(now["months"]) if now["months"] else None, "faster_span": dates.span(faster["months"]) if faster["months"] else None,
        "saved": now["interest"] - faster["interest"] if now["months"] and faster["months"] else 0,
        "sooner": dates.span(now["months"] - faster["months"]) if now["months"] and faster["months"] and now["months"] > faster["months"] else None,
        "cleared": user.debts.filter(balance=0),
    })


@login_required
@require_POST
def change_debt(request, pk):
    d, do, user = get_object_or_404(request.user.debts, pk=pk), request.POST.get("do"), request.user
    if do == "delete":
        d.delete()
        say(request, "Removed.")
    elif do == "pay":
        form = JarForm(request.POST, user=user)
        if form.is_valid():
            s, paid, was = snap(request), min(form.cleaned_data["amount"], d.balance), figures(user)
            d.balance -= paid
            d.save(update_fields=["balance"])
            if request.POST.get("log") and s.main_account:
                record(user, s.main_account, s.today, -paid, f"Payment to {d.name}", category="emi")
            pop(request, f"{d.name} is gone. Completely gone. Well done!" if d.balance == 0 else f"{user.money(paid)} off {d.name}. {user.money(d.balance)} to go.", was)
        else:
            oops(request, form.first_error)
    elif do == "edit":
        form = DebtForm(request.POST, user=user)
        if form.is_valid():
            c = form.cleaned_data
            d.name, d.kind, d.balance, d.rate = c["name"], c["kind"], c["balance"], int((c["rate"] or 0) * 100)
            d.payment, d.due_day, d.recurring = c["payment"], c["due_day"], c["recurring"]
            d.start_balance = max(d.start_balance, d.balance)
            d.save()
            say(request, f"{d.name} updated.")
        else:
            oops(request, form.first_error)
    return redirect("debts")


@login_required
def leaks(request):
    s = snap(request)
    if request.method == "POST":
        leak = next((x for x in s.leaks if x.key == request.POST.get("key")), None)
        reply = request.POST.get("reply")
        if leak and reply in ("accepted", "protected"):
            if leak.recurring_id:
                change = {"cancelled_on": s.today} if reply == "accepted" else {"protected": True}
                request.user.recurring.filter(id=leak.recurring_id).update(**change)
            Move.objects.create(user=request.user, key=f"leak:{leak.key}", kind=f"leak_{leak.kind}", floor=4, title=leak.title[:200], answer=reply,
                                monthly=leak.monthly if reply == "accepted" else 0, day=s.today)
            if reply == "accepted" and leak.recurring_id:
                pop(request, f"That's {s.money(leak.monthly * 12)} a year back.")
            else:
                say(request, "Noted. We won't bring it up again." if reply == "protected" else "Good. We'll keep watching.")
        return redirect("leaks")
    return render(request, "plan/leaks.html", {"s": s, "sure": [x for x in s.leaks if x.sure], "ask": [x for x in s.leaks if not x.sure], "loved": [r for r in s.subs if r.protected],
                                               "sure_total": sum(x.monthly for x in s.sure_leaks), "subs_total": sum(r.monthly for r in s.active if r.kind == "subscription")})


@login_required
def goals(request):
    s = snap(request)
    form = GoalForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        request.user.jars.create(kind="goal", name=d["name"], icon=d["icon"], target=d["target"], by_date=d["by_date"])
        pop(request, f"{d['name']} has its own jar now.")
        return redirect("goals")
    room = max(0, s.monthly_leftover)
    for g in s.goals:
        left = max(0, g.target - g.saved)
        months = max(1, round((g.by_date - s.today).days / 30)) if g.by_date else None
        g.monthly = -(-left // months) if months else None
        g.at_pace = whatif.goal_months(g.target, g.saved, room // 2)
        g.at_pace_words = dates.span(g.at_pace) if g.at_pace else None
    return render(request, "plan/goals.html", {
        "s": s, "form": form, "room": room, "options": request.user.pack.options, "unlocked": s.floor.n >= 5,
        "sources": sorted((a for a in s.accounts if a.free > 0), key=lambda a: not a.spendable),
        "finished": [j for j in s.jars if j.kind == "goal" and j.done_at],
    })


@login_required
@require_POST
def change_goal(request, pk):
    s = snap(request)
    jar = next((j for j in s.jars if j.id == pk and j.kind == "goal"), None)
    if not jar:
        return redirect("goals")
    do, was = request.POST.get("do"), figures(request.user)
    if do in ("add", "take"):
        _jar_move(request, s, jar)
    elif do == "done":
        moves.empty_jar(jar, s.today)
        pop(request, f"{jar.name}: done! Enjoy it. You earned it.", was)
    elif do == "delete":
        jar.delete()
        say(request, "Jar removed. The money in it is free again.")
    return redirect("goals")


@login_required
def calendar(request):
    s, user = snap(request), request.user
    first = {"name": request.GET.get("name", "")[:60], "day": request.GET.get("day", ""), "icon": request.GET.get("icon", "")}
    form = PlanForm(request.POST or None, user=user, initial=first)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        plan = user.plans.create(name=d["name"], day=d["day"], amount=d["amount"], icon=d["icon"])
        if request.POST.get("jar") and (d["day"] - s.today).days > 20:
            plan.jar = user.jars.create(kind="goal", name=d["name"], icon=d["icon"], target=d["amount"], by_date=d["day"])
            plan.save(update_fields=["jar"])
        weeks = max(1, (d["day"] - s.today).days // 7)
        pop(request, f"{d['name']} is planned. That's about {s.money(-(-d['amount'] // weeks))} a week from now.")
        return redirect("calendar")
    planned = {p.name.lower() for p in s.plans}
    for p in s.plans:
        weeks = max(1, (p.day - s.today).days // 7)
        p.saved = next((j.saved for j in s.jars if j.id == p.jar_id), 0)
        p.weekly = -(-max(0, p.amount - p.saved) // weeks)
        p.away = dates.cover((p.day - s.today).days)
        p.percent = min(100, p.saved * 100 // p.amount) if p.amount else 0
    for p in s.overdue:
        p.saved = next((j.saved for j in s.jars if j.id == p.jar_id), 0)
    ideas = [{"day": d, "name": n, "icon": i, "away": dates.cover((d - s.today).days)} for d, n, i in packs.big_days(user.country, s.today, dates.add_months(s.today, 12)) if n.lower() not in planned]
    return render(request, "plan/calendar.html", {"s": s, "form": form, "plans": s.plans, "ideas": ideas[:12]})


@login_required
@require_POST
def change_plan(request, pk):
    plan, s, was = get_object_or_404(request.user.plans.select_related("jar"), pk=pk), snap(request), figures(request.user)
    if request.POST.get("do") == "paid":
        moves.finish_plan(plan, s)
        pop(request, f"{plan.name}: paid for, and no surprise. If the payment isn't under Money yet, add it there.", was)
    else:
        if plan.jar:
            plan.jar.delete()
        plan.delete()
        say(request, "Removed from your calendar.")
    return redirect("calendar")


# ---------------------------------------------------------------- what if
class AffordForm(KForm):
    amount = MoneyField(label="What does it cost?")


@login_required
def what_if(request):
    s, user = snap(request), request.user
    m = s.money
    context = {"s": s, "tab": request.GET.get("tab") if request.GET.get("tab") in ("job", "bill", "cut") else "buy"}
    pot = max(0, s.everyday) + max(0, s.savings)
    if context["tab"] == "buy":
        form = AffordForm(request.GET if request.GET.get("amount") else None, user=user)
        context.update(form=form, item=request.GET.get("item", "")[:60], today=s.today)
        if form.is_bound and form.is_valid():
            try:
                day = max(s.today, date.fromisoformat(request.GET.get("when") or s.today.isoformat()))
            except ValueError:
                day = s.today
            amount = form.cleaned_data["amount"]
            v = whatif.afford(s.forecast_args, amount, day, s.monthly_leftover, s.monthly_income)
            context.update(v=v, amount=amount, day=day, chart=chart_data(s, v.after) if day < s.until else None, before=chart_data(s, v.before) if day < s.until else None)
    elif context["tab"] == "job":
        r = whatif.no_income(pot, s.monthly_needs, s.monthly_usual)
        context.update(r=r, lean=dates.cover(r.days_lean), usual=dates.cover(r.days_usual), width_usual=min(100, r.days_usual * 100 // 180), width_lean=min(100, r.days_lean * 100 // 180))
    elif context["tab"] == "cut":
        percent = request.GET.get("percent", "30")
        percent = int(percent) if percent in ("10", "20", "30", "50") else 30
        income = s.monthly_income * (100 - percent) // 100
        context.update(percent=percent, income=income, gap=s.monthly_usual - income, lean_gap=s.monthly_needs - income,
                       lasts=dates.cover(whatif.no_income(pot, s.monthly_needs, s.monthly_usual, income).days_usual) if s.monthly_usual > income else None, choices=(10, 20, 30, 50))
    else:
        form = AffordForm(request.GET if request.GET.get("amount") else None, user=user)
        form.fields["amount"].label = "How big is the bill?"
        context["form"] = form
        if form.is_bound and form.is_valid():
            context["shock"] = whatif.surprise_bill(form.cleaned_data["amount"], s.cushion_saved, s.idle, s.forecast.spare)
    context["month_of_needs"] = m(s.monthly_needs)
    return render(request, "whatif.html", context)


# ---------------------------------------------------------------- ask
@login_required
@slow_down("ask", 60, 600)
def ask(request):
    if request.method == "POST":
        question = request.POST.get("question", "").strip()[:500]
        if not question:
            return JsonResponse({"error": "Type a question first."}, status=400)
        s = snap(request)
        text, by_ai = chat.answer(s, question)
        request.user.chat.create(mine=True, text=question)
        request.user.chat.create(mine=False, text=text, by_ai=by_ai)
        if request.headers.get("Accept", "").startswith("application/json"):
            return JsonResponse({"answer": text, "ai": by_ai})
        return redirect("ask")
    history = list(request.user.chat.order_by("-id")[:40])[::-1]
    return render(request, "ask.html", {"history": history, "suggestions": chat.SUGGESTIONS, "ai": chat.ai_ready(request.user)})


@login_required
@require_POST
def clear_chat(request):
    request.user.chat.all().delete()
    say(request, "Conversation cleared.")
    return redirect("ask")


# ---------------------------------------------------------------- story and alerts
@login_required
def month_story(request):
    s = snap(request)
    months = story.months_available(s)
    picked = next((d for d in months if f"{d:%Y-%m}" == request.GET.get("m")), None)
    if picked is None and months:
        picked = months[1] if len(months) > 1 else months[0]      # last full month
    return render(request, "story.html", {"s": s, "months": months, "picked": picked, "tale": story.tell(s, picked) if picked else None})


@login_required
def notices(request):
    rows = list(request.user.alerts.all()[:40])
    request.user.alerts.filter(read=False).update(read=True)
    return render(request, "notices.html", {"rows": rows})


# ---------------------------------------------------------------- app plumbing
def health(request):
    from people.models import User
    User.objects.aggregate(n=Sum("id"))
    return HttpResponse("ok", content_type="text/plain")


def manifest(request):
    from django.templatetags.static import static
    return HttpResponse(json.dumps({
        "name": "Kosha", "short_name": "Kosha", "description": "Know you'll be okay.", "id": "/", "start_url": "/", "display": "standalone",
        "background_color": "#0b3b3d", "theme_color": "#0b3b3d",
        "icons": [{"src": static(f"img/icon-{n}.png"), "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any"} for n in (192, 512)],
        "shortcuts": [{"name": "My balance", "url": "/widget/", "icons": [{"src": static("img/icon-192.png"), "sizes": "192x192"}]},
                      {"name": "Ask Kosha", "url": "/ask/", "icons": [{"src": static("img/icon-192.png"), "sizes": "192x192"}]}],
    }), content_type="application/manifest+json")


def service_worker(request):
    response = render(request, "sw.js", {"stamp": timezone.now().strftime("%Y%m%d")}, content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    return response


def offline(request):
    return render(request, "offline.html")
