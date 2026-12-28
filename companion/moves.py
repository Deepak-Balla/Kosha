"""One next move: pick the single most useful thing to do today, and learn from the answer.

Moves are worked out fresh each time. Only the *answers* are stored, so Kosha can stop
suggesting what someone doesn't want and lean towards what they say yes to.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from engine import dates, debts, money
from engine.categories import CATEGORIES, LIFE
from engine.recurring import CADENCES

from .models import Jar, JarEntry, Move, Taste

REST = {"later": 3, "dismissed": 45, "protected": 3650, "accepted": 1}   # days before the same move may return


@dataclass
class Spec:
    key: str
    kind: str
    floors: tuple            # floors this helps with; empty = any
    score: float
    title: str
    body: str
    yes: str = "Did it"
    link: str = ""           # go somewhere instead of answering
    no: str = "Not for me"
    love: bool = False       # offer "I love this, keep it"
    monthly: int = 0
    icon: str = "sparkles"
    amount: int = 0
    ref: int | None = None
    done: str = "Nice. That's today's move done."


def _short_moves(s):
    f, m = s.forecast, s.money
    gap = f.short_by
    cover = lambda amount: min(1, amount / gap) * 15 if gap else 0
    if s.idle >= gap:
        amount = min(s.idle, money.nice(gap + f.buffer, s.user.currency))
        yield Spec("bridge", "bridge", (1,), 70 + cover(amount), f"Lend yourself {m(amount)} from savings",
                   f"That closes the {m(gap)} gap before payday without borrowing from anyone. You can put it back when your pay lands.",
                   yes="I've moved it", icon="arrow-left-right", amount=amount,
                   done=f"Good. {m(amount)} is now in your everyday money and the gap is closed.")
    if f.safe_per_day:
        cut = 1 - f.safe_per_day / f.pace if f.pace else 0
        yield Spec(f"slow:{s.until}", "slow", (1,), 86 if cut < 0.5 else 66, f"Keep to {m(f.safe_per_day)} a day until {dates.short_date(s.until)}",
                   f"You usually spend about {m(f.pace)} a day. Easing off for {f.days_left} days gets you to payday with nothing owed.",
                   yes="I'll try it", icon="footprints", done="Good plan. Your home screen shows what's left each day.")
    movable = [d for d in f.dues if d.kind in ("bill", "loan", "subscription") and d.amount < 0 and (d.day - s.today).days >= 2]
    if movable:
        big = min(movable, key=lambda d: d.amount)
        if -big.amount >= gap * 0.3:
            yield Spec(f"shift:{big.name[:50]}", "shift", (1,), 52 + cover(-big.amount), f"Ask to move your {big.name} payment",
                       f"{m(-big.amount)} goes out on {dates.day_name(big.day)}, just before payday. Many companies will shift a due date by a week if you ask.",
                       yes="I've asked", icon="calendar-clock", done="Well done for asking. When the new date is agreed, update it under Regular payments.")


def _trim_moves(s):
    """Ease off things they told us they don't care about. Never the things they love."""
    since = s.today - timedelta(days=30)
    spend = Counter()
    for t in s.everyday_spend:
        if t.date >= since and t.category in LIFE:
            spend[t.category] -= t.amount
    for slug, total in spend.most_common():
        feeling = s.tastes.get(slug, "neutral")
        if feeling == "joy" or total < max(s.monthly_income // 50, 1):
            continue
        save = money.nice(total // 3, s.user.currency, down=True)
        cat = CATEGORIES[slug]
        opening = "You said you don't mind much about this one." if feeling == "indifferent" else "You haven't told us this is a favourite."
        yield Spec(f"trim:{slug}:{s.today:%Y%m}", "trim", (1, 2, 3), 74 if feeling == "indifferent" else 48,
                   f"Go lighter on {cat.label.lower()} this month",
                   f"{opening} You spent {s.money(total)} on it in the last 30 days. Cutting a third would free {s.money(save)}.",
                   yes="I'll try it", love=True, icon=cat.icon, monthly=0, amount=save, ref=None,
                   done="Good choice. The things you love stay untouched.")


def _leak_moves(s):
    for leak in s.leaks:
        if leak.kind == "fees":
            yield Spec("leak:fees", "leak_fees", (4,), 50, "Put a stop to fees", leak.body, yes="I'll watch for these", icon="badge-alert",
                       done="Good. Fees are the easiest leak to close.")
            continue
        sure = leak.sure
        yield Spec(f"leak:{leak.key}", f"leak_{leak.kind}", (1, 2, 3, 4) if sure else (4,), (76 if sure else 58) + min(10, leak.monthly * 200 / max(s.monthly_income, 1)),
                   leak.title, leak.body, yes="I've cancelled it", love=True, no="Not now, thanks", monthly=leak.monthly, icon="repeat", ref=leak.recurring_id,
                   done=f"That's {s.money(leak.monthly * 12)} a year back in your pocket.")


def _cushion_moves(s):
    m, cur = s.money, s.user.currency
    need = max(0, s.monthly_needs - s.cushion_saved)
    if not need:
        return
    if s.idle >= 20 * money.unit(cur) and s.idle * 20 > s.monthly_needs:
        amount = min(need, money.nice(s.idle * 6 // 10, cur, down=True))
        left = s.idle - amount
        yield Spec("cushion:idle", "cushion_idle", (1, 2), 82, f"Turn {m(amount)} of your savings into a cushion",
                   f"You have {m(s.idle)} in savings that isn't set aside for anything. Naming part of it your cushion covers {dates.cover(amount * 30 / s.monthly_needs)} of must-pay costs. The money stays where it is"
                   + (f", and {m(left)} is still free." if left > 0 else "."),
                   yes="Make it my cushion", icon="umbrella", amount=amount, done=f"You now have a cushion of {m(s.cushion_saved + amount)}. That's what calm feels like.")
    f = s.forecast
    if f.status == "ok" and f.spare > 0 and f.days_left > 1:
        amount = min(need, money.nice(f.spare * 15 // 100, cur, down=True))
        if amount >= max(money.unit(cur), s.monthly_needs // 200):
            yield Spec(f"goodday:{s.today}", "good_day", (2,), 72, f"Today's a good day to set aside {m(amount)}",
                       f"You're on track to have {m(f.spare)} spare on payday. A small bit now goes to your cushion and you won't miss it.",
                       yes="Set it aside", icon="sun", amount=amount, no="Skip today", done=f"{m(amount)} tucked away. Your cushion is now {m(s.cushion_saved + amount)}.")


def _debt_moves(s):
    m = s.money
    for d in s.debts:
        if d.kind in ("card", "app", "personal", "bnpl") and not d.rate:
            yield Spec(f"rate:{d.id}", "rate", (1, 2, 3), 60, f"Find the interest rate on {d.name}",
                       "It's on your statement or in the app, often called APR or finance charge. With it, Kosha can show what this debt really costs.",
                       yes="Add the rate", link=f"/plan/debts/#debt-{d.id}", icon="search")
    if not s.pricey:
        return
    top = s.pricey[0]
    now = debts.payoff(top.balance, top.rate, top.payment)
    spare_idle = s.idle if s.floor.n >= 3 else 0
    if spare_idle > s.monthly_needs // 10:
        amount = min(spare_idle, top.balance)
        yearly = debts.monthly_interest(amount, top.rate) * 12
        yield Spec(f"kill:{top.id}", "debt_lump", (3,), 84, f"Use {m(amount)} of idle savings on {top.name}",
                   f"That debt costs you about {m(yearly)} a year on this amount, far more than savings earn. Your cushion stays whole.",
                   yes="I've paid it", icon="swords", amount=amount, ref=top.id, done=f"Brilliant. {top.name} is down to {m(top.balance - amount)}.")
    extra = money.nice(max(0, s.monthly_leftover) // 3, s.user.currency, down=True)
    if extra:
        faster = debts.payoff(top.balance, top.rate, top.payment + extra)
        if faster.months:
            if now.months is None:
                line = f"At today's payment this debt never ends. With {m(extra)} more a month it's gone in {dates.span(faster.months)}."
            else:
                line = f"{m(extra)} more a month clears it {dates.span(now.months - faster.months)} sooner and saves {m(now.interest - faster.interest)} in interest."
            if now.months is None or now.months > faster.months:
                yield Spec(f"extra:{top.id}", "debt_extra", (3,), 78, f"Pay {m(extra)} extra on {top.name}", line,
                           yes="I'll pay extra", icon="trending-down", amount=extra, ref=top.id, done="Great. Your payoff date just moved closer.")


def _grow_moves(s):
    m = s.money
    if not s.goals:
        yield Spec("goal:first", "goal_first", (5,), 70, "Pick something to look forward to",
                   "A bike, a trip, a course. Give it a price and a date and Kosha works out the monthly amount.", yes="Start a goal jar", link="/plan/goals/", icon="target")
        return
    for g in s.goals:
        left = g.target - g.saved
        if left <= 0:
            continue
        months = max(1, round((g.by_date - s.today).days / 30)) if g.by_date else 12
        monthly = -(-left // months)
        amount = money.nice(min(monthly, max(s.forecast.spare // 2, 0)), s.user.currency, down=True)
        if amount > 0 and s.forecast.status == "ok" and not any(e.day.month == s.today.month and e.day.year == s.today.year for e in g.entries.all()):
            yield Spec(f"goal:{g.id}:{s.today:%Y%m}", "goal_topup", (5,), 74, f"Put {m(amount)} towards {g.name}",
                       f"You're at {m(g.saved)} of {m(g.target)}. Your everyday money can spare it this month.", yes="Set it aside", icon=g.icon,
                       amount=amount, ref=g.id, done=f"{g.name} is now at {m(g.saved + amount)}.")


def _anytime_moves(s):
    from engine import packs
    u, m = s.user, s.money
    if s.pay_is_late:
        yield Spec(f"pay:{s.today:%Y%m%d}", "pay_check", (), 99, "Did your pay arrive?", f"We expected about {m(u.pay_amount)} by now and haven't seen it in your list.",
                   yes=f"Yes, add {m(u.pay_amount)}", no="Not yet", icon="wallet", amount=u.pay_amount, done="Added. Here's to a fresh start.")
    if s.data_days < 25:
        yield Spec("statement", "statement", (), 71, "Show Kosha your last 6 months",
                   "Right now we're working from your best guesses. Add one bank statement and we'll find your bills, habits and leaks on our own.",
                   yes="Add a statement", link="/money/add-statement/", no="Maybe later", icon="file-up")
    if not s.tastes:
        yield Spec("taste", "taste", (), 57, "Tell us what you love", "Kosha never asks you to cut the things that make you happy. It takes a minute.",
                   yes="Choose favourites", link="/you/taste/", no="Maybe later", icon="heart")
    planned = {p.name.lower() for p in s.plans}
    for day, name, icon in packs.big_days(u.country, s.today + timedelta(days=14), s.today + timedelta(days=80)):
        if name.lower() not in planned:
            weeks = (day - s.today).days // 7
            yield Spec(f"plan:{name}:{day.year}", "plan", (), 45 + max(0, 12 - weeks), f"{name} is {weeks} weeks away",
                       "Does it usually cost you? Decide on an amount now and it won't sting later.", yes="Plan for it",
                       link=f"/plan/calendar/?name={name.replace('&', '%26').replace(' ', '+')}&day={day}&icon={icon}", no="Not my thing", icon=icon)
            break


def candidates(s):
    """Every move that makes sense today, best first."""
    if not s.has_data:
        return []
    makers = [_anytime_moves, _leak_moves, _trim_moves, _cushion_moves, _debt_moves, _grow_moves]
    if s.forecast.status == "short":
        makers.insert(0, _short_moves)
    resting, said = {}, {"yes": Counter(), "no": Counter()}
    for mv in s.user.moves.all()[:400]:
        resting.setdefault(mv.key, mv)
        said["yes" if mv.answer == "accepted" else "no"][mv.kind] += mv.answer != "later"
    out = []
    for make in makers:
        for spec in make(s):
            if spec.floors and s.floor.n not in spec.floors:
                continue
            last = resting.get(spec.key)
            if last and (s.today - last.day).days < REST[last.answer]:
                continue
            # the learning loop: lean towards what they accept, away from what they turn down
            yes, no = said["yes"][spec.kind], said["no"][spec.kind]
            spec.score *= max(0.5, min(1.3, (3 + yes) / (3 + no)))
            out.append(spec)
    return sorted(out, key=lambda x: -x.score)


def add_to_jar(jar, account, amount, day):
    return JarEntry.objects.create(jar=jar, account=account, amount=amount, day=day)


def set_aside(jar, accounts, amount, day):
    """Set money aside in the accounts that have it to spare, the first ones first."""
    for a in accounts:
        part = min(amount, max(0, a.free))
        if part:
            add_to_jar(jar, a, part, day)
            amount -= part


def everyday_first(s):
    return sorted((a for a in s.accounts if a.spendable), key=lambda a: a != s.main_account)


def fullest_savings(s):
    return sorted((a for a in s.accounts if not a.spendable), key=lambda a: -a.free)


def take_from_jar(jar, amount, day):
    """Take money out of the accounts that really hold it, everyday ones first."""
    held = jar.entries.values_list("account_id", "account__kind").annotate(n=Sum("amount"))
    for account_id, _, inside in sorted(held, key=lambda h: h[1] == "savings"):
        part = min(amount, max(0, inside))
        if part:
            JarEntry.objects.create(jar=jar, account_id=account_id, amount=-part, day=day)
            amount -= part


def ensure_cushion(user, target):
    jar, _ = Jar.objects.get_or_create(user=user, kind="cushion", defaults={"name": "My cushion", "icon": "umbrella", "target": target})
    return jar


@transaction.atomic
def answer(s, key, reply):
    """Carry out what the person chose. Returns the move, or None if it no longer applies."""
    spec = next((c for c in candidates(s) if c.key == key), None)
    if not spec or reply not in dict(Move.ANSWERS) or (reply == "accepted" and spec.link):
        return None
    user = s.user
    # leaks turned down with "not now" shouldn't be silenced for good
    if spec.kind.startswith("leak_") and reply == "dismissed":
        reply = "later"
    if reply == "accepted":
        _do(s, spec)
    elif reply == "protected":
        if spec.kind == "trim":
            Taste.objects.update_or_create(user=user, category=spec.key.split(":")[1], defaults={"feeling": "joy"})
        elif spec.ref:
            user.recurring.filter(id=spec.ref).update(protected=True)
    Move.objects.create(user=user, key=spec.key, kind=spec.kind, floor=s.floor.n, title=spec.title[:200], answer=reply,
                        monthly=spec.monthly if reply == "accepted" else 0, day=s.today)
    return spec


def _do(s, spec):
    from ledger.services import record
    user, today = s.user, s.today
    if spec.kind == "bridge":
        move_between(user, s.savings_account, s.main_account, spec.amount, today)
    elif spec.kind.startswith("leak_") and spec.ref:
        user.recurring.filter(id=spec.ref).update(cancelled_on=today)
    elif spec.kind in ("cushion_idle", "good_day"):
        jar = ensure_cushion(user, s.monthly_needs)
        set_aside(jar, fullest_savings(s) if spec.kind == "cushion_idle" else everyday_first(s), spec.amount, today)
    elif spec.kind == "goal_topup":
        set_aside(user.jars.get(id=spec.ref), everyday_first(s), spec.amount, today)
    elif spec.kind == "debt_lump":
        debt = user.debts.get(id=spec.ref)
        debt.balance = max(0, debt.balance - spec.amount)
        debt.save(update_fields=["balance"])
        record(user, s.savings_account, today, -spec.amount, f"Paid off part of {debt.name}", category="emi")
    elif spec.kind == "debt_extra":
        debt = user.debts.get(id=spec.ref)
        debt.payment += spec.amount
        if debt.recurring_id:
            r = debt.recurring
            r.amount -= round(spec.amount / CADENCES[r.cadence][3])      # the extra is per month
            r.by_hand = True
            r.save(update_fields=["amount", "by_hand"])
        debt.save(update_fields=["payment"])
    elif spec.kind == "pay_check":
        record(user, s.main_account, today, spec.amount, "Salary", category="income")


def move_between(user, source, target, amount, day):
    from ledger.services import record
    record(user, source, day, -amount, f"To {target.name}", category="transfer")
    record(user, target, day, amount, f"From {source.name}", category="transfer")


def finish_plan(plan, s):
    """A planned cost was paid: empty its jar and close it."""
    plan.paid = True
    plan.save(update_fields=["paid"])
    if plan.jar_id:
        jar = next((j for j in s.jars if j.id == plan.jar_id), None)
        if jar:
            empty_jar(jar, s.today)


def empty_jar(jar, day):
    totals = Counter()
    for e in jar.entries.all():
        totals[e.account_id] += e.amount
    for account_id, amount in totals.items():
        if amount:
            JarEntry.objects.create(jar=jar, account_id=account_id, amount=-amount, day=day)
    jar.done_at = timezone.now()
    jar.save(update_fields=["done_at"])
