"""Read-only answers about someone's money. Used by Ask Kosha, with or without AI.

Nothing here can change anything. Amounts are returned ready to read, already formatted,
so a language model never has to do arithmetic or guess a currency.
"""
import re
from datetime import date, timedelta

from engine import dates, debts, money, whatif
from engine.categories import CATEGORIES, SPEND
from engine.recurring import CADENCE_WORDS

from . import balance


def safe_to_spend(s):
    f, m = s.forecast, s.money
    return {
        "left_to_spend_today": m(max(0, f.safe_today)), "per_day_until_payday": m(f.safe_per_day), "already_spent_today": m(f.spent_today),
        "payday": f"{s.until:%d %b %Y}", "days_left": f.days_left, "money_you_can_use": m(f.free), "set_aside_in_jars": m(s.set_aside),
        "bills_before_payday": m(f.committed), "small_buffer_kept_back": m(f.buffer), "usual_spending_per_day": m(f.pace),
    }


def outlook(s):
    f, m = s.forecast, s.money
    return {
        "summary": s.headline, "status": f.status, "likely_left_on_payday": m(f.end_balance), "short_by": m(f.short_by) if f.short_on else None,
        "money_runs_out_on": f"{f.short_on:%d %b %Y}" if f.short_on else None,
        "coming_up": [{"name": d.name, "when": f"{d.day:%d %b}", "amount": m(abs(d.amount)), "direction": "in" if d.amount > 0 else "out"} for d in f.dues],
    }


def floor(s):
    return {"current_floor": s.floor.name, "why": s.floor.line,
            "floors": [{"floor": x.n, "name": x.name, "state": x.state, "where_you_stand": x.line} for x in s.floors]}


def _window(s, period):
    first = s.today.replace(day=1)
    if period == "last_month":
        return dates.add_months(first, -1), first - timedelta(days=1), "last month"
    m = re.fullmatch(r"last_(\d{1,4})_days", period)
    if m and int(m[1]):
        n = min(int(m[1]), 3660)
        return s.today - timedelta(days=n - 1), s.today, f"in the last {n} days"
    m = re.fullmatch(r"(\d{4})-(\d{2})", period)
    if m and 1 <= int(m[2]) <= 12 and int(m[1]) > 1900:
        start = date(int(m[1]), int(m[2]), 1)
        return start, dates.add_months(start, 1) - timedelta(days=1), f"in {start:%B %Y}"
    if period == "this_year":
        return s.today.replace(month=1, day=1), s.today, "this year"
    if period == "last_year":
        return date(s.today.year - 1, 1, 1), date(s.today.year - 1, 12, 31), "last year"
    if period == "yesterday":
        return s.today - timedelta(days=1), s.today - timedelta(days=1), "yesterday"
    if period == "last_week":
        monday = s.today - timedelta(days=s.today.weekday() + 7)
        return monday, monday + timedelta(days=6), "last week"
    if period == "today":
        return s.today, s.today, "today"
    if period == "this_week":
        return s.today - timedelta(days=s.today.weekday()), s.today, "this week"
    return first, s.today, "this month"


def _between(s, start, end):
    """Older dates than the snapshot keeps come straight from the ledger."""
    if start >= s.today - timedelta(days=190):
        return [t for t in s.txns if start <= t.date <= end]
    return list(s.user.transactions.filter(date__gte=start, date__lte=end))


# everyday words -> our categories
WORDS = {
    "food": {"eating_out", "groceries"}, "restaurants": {"eating_out"}, "restaurant": {"eating_out"}, "dining": {"eating_out"}, "takeaway": {"eating_out"}, "eating": {"eating_out"},
    "grocery": {"groceries"}, "travel": {"transport", "trips"}, "travelling": {"transport", "trips"}, "commute": {"transport"}, "cabs": {"transport"}, "taxis": {"transport"},
    "petrol": {"transport"}, "fuel": {"transport"}, "bills": {"bills"}, "bill": {"bills"}, "utilities": {"bills"}, "clothes": {"shopping"}, "entertainment": {"fun", "subscriptions"},
    "movies": {"fun"}, "streaming": {"subscriptions"}, "loans": {"emi"}, "loan": {"emi"}, "emi": {"emi"}, "emis": {"emi"}, "medicine": {"health"}, "doctor": {"health"}, "home": {"rent"},
}


def spending(s, period="this_month", search=""):
    start, end, words = _window(s, period)
    rows = [t for t in _between(s, start, end) if t.amount < 0 and t.category in SPEND]
    q = search.strip().lower()
    if q:
        kinds = WORDS.get(q, set())
        rows = [t for t in rows if t.category in kinds or q in t.merchant.lower() or q in t.description.lower() or q in CATEGORIES[t.category].label.lower() or q == t.category]
    by_cat, by_shop = {}, {}
    for t in rows:
        by_cat[t.category] = by_cat.get(t.category, 0) - t.amount
        by_shop[t.merchant] = by_shop.get(t.merchant, 0) - t.amount
    top = lambda d, n, name: [{"name": name(k), "amount": s.money(v)} for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:n]]
    return {"period": words, "search": search or None, "total": s.money(-sum(t.amount for t in rows)), "payments": len(rows),
            "by_category": top(by_cat, 6, lambda k: CATEGORIES[k].label), "top_places": top(by_shop, 5, str)}


def income(s, period="this_month"):
    start, end, words = _window(s, period)
    rows = [t for t in _between(s, start, end) if t.amount > 0 and t.category == "income"]
    return {"period": words, "total": s.money(sum(t.amount for t in rows)), "payments": len(rows), "usual_month": s.money(s.monthly_income),
            "next_payday": None if s.user.irregular else f"{s.until:%d %b}"}


def balances(s):
    """Free to use, set aside, savings, and what the bank shows, which is all of them together."""
    m, t = s.money, balance.totals(s.accounts)
    off = t["off_cushion"] + t["off_goals"]
    return {"free_in_everyday_accounts": m(t["free"]), "savings": m(t["savings"]), "set_aside_from_everyday_accounts": m(off) if off else None, "cushion": m(t["cushion"]),
            "bank_shows_in_all": m(t["bank"]), "owed": m(sum(d.balance for d in s.debts)),
            "accounts": [{"name": a.name, "balance_in_kosha": m(a.net), "set_aside": m(a.aside), "bank_shows": m(a.balance)} for a in s.accounts]}


def left_each_month(s):
    return {"left_in_a_usual_month": s.money(s.monthly_leftover), "comes_out_ahead": s.monthly_leftover > 0, "income": s.money(s.monthly_income), "goes_out": s.money(s.monthly_usual)}


def regular_payment(s, question):
    """The bill or subscription a question names, if there is one."""
    asked = set(re.findall(r"[a-z]{3,}", question.lower()))
    for r in s.active:
        if r.amount < 0 and (asked & set(re.findall(r"[a-z]{4,}", r.name.lower())) or r.category in asked):
            return {"name": r.name, "amount": s.money(-r.amount), "often": CADENCE_WORDS[r.cadence], "next": f"{r.next_date:%d %b}"}
    return None


def cushion(s):
    m = s.money
    return {"cushion": m(s.cushion_saved), "one_month_of_must_pays": m(s.monthly_needs),
            "covers": dates.cover(s.cushion_saved * 30 / s.monthly_needs) if s.monthly_needs else "unknown", "savings_not_set_aside": m(s.idle)}


def debt_map(s):
    """Same sums as the debt page: when one debt is finished, its payment moves on to the next."""
    m, out = s.money, []
    done = debts.plan([debts.Owed(d.id, d.name, d.balance, d.rate, d.payment) for d in s.debts], 0, "save_most")["finished"]
    for d in s.debts:
        p = debts.payoff(d.balance, d.rate, d.payment)
        out.append({"name": d.name, "owed": m(d.balance), "yearly_rate_percent": d.rate / 100, "monthly_payment": m(d.payment),
                    "done_in": dates.span(done[d.id]) if d.id in done else None, "done_in_without_moving_payments_on": dates.span(p.months) if p.months else None})
    return {"debts": out, "total_owed": m(sum(d.balance for d in s.debts)), "pay_extra_on_first": s.pricey[0].name if s.pricey else None}


def leaks(s):
    return {"leaks": [{"what": x.title, "detail": x.body, "per_month": s.money(x.monthly), "certain": x.sure} for x in s.leaks],
            "freed_so_far_per_month": s.money(s.plugged)}


def goals(s):
    return {"goals": [{"name": g.name, "saved": s.money(g.saved), "target": s.money(g.target), "by": f"{g.by_date:%b %Y}" if g.by_date else None} for g in s.goals]}


def can_i_afford(s, amount, days_from_now=0):
    """amount in whole currency units."""
    minor = money.to_minor(amount, s.user.currency)
    if minor <= 0 or minor > 10 ** 14:
        return {"error": "The amount needs to be more than zero."}
    day = s.today + timedelta(days=max(0, min(int(days_from_now), 365)))
    v = whatif.afford(s.forecast_args, minor, day, s.monthly_leftover, s.monthly_income)
    m = s.money
    return {
        "amount": m(minor), "answer": {"yes": "Yes, comfortably", "careful": "Yes, but it will be tight", "not_yet": "Not yet"}[v.answer], "code": v.answer,
        "safe_per_day_before": m(v.before.safe_per_day), "safe_per_day_after": m(v.after.safe_per_day), "left_on_payday_after": m(v.after.end_balance),
        "short_by_after": m(v.after.short_by) if v.after.short_on else None,
        "months_to_save_for_it": v.months_to_save, "days_of_work_it_costs": v.work_days,
    }


GLOSSARY = {
    "safe to spend": "What you can spend today and still reach payday with every bill paid.",
    "cushion": "Money kept for bad surprises: a lost job, a hospital bill, a broken phone. Also called an emergency fund.",
    "emergency fund": "Money kept for bad surprises. Kosha calls it your cushion.",
    "interest": "The price of borrowing money, or the reward for lending it. On a 42% card, owing 100 for a year costs about 42.",
    "apr": "The yearly price of a debt, as a percentage. Higher means more expensive.",
    "minimum payment": "The smallest amount a card lets you pay. It keeps the bank happy but most of it is interest, so the debt barely shrinks.",
    "emi": "A fixed amount you pay every month until a loan is finished.",
    "bnpl": "Buy now, pay later. It is a loan, even when it doesn't feel like one. Late fees can be steep.",
    "sip": "A small fixed amount invested automatically every month.",
    "mutual fund": "Many people's money pooled together and invested by a manager. Its value moves up and down.",
    "index fund": "One purchase that owns a tiny slice of many companies at once. Cheap and simple, but it can fall in bad years.",
    "fd": "Fixed deposit. You lend money to a bank for a set time and it promises a set amount back.",
    "fixed deposit": "You lend money to a bank for a set time and it promises a set amount back.",
    "isa": "A UK account where you never pay tax on what your savings earn.",
    "401k": "A US retirement account you fill from your pay. Employers often add free money.",
    "credit score": "A number lenders use to guess whether you'll pay back on time. Paying on time is the best way to lift it.",
    "inflation": "Prices slowly rising. The same money buys a little less each year.",
    "overdraft": "Spending more than your account holds. The bank covers it, then charges you.",
}


def explain(s, term):
    key = term.strip().lower().rstrip("?.")
    for k in sorted(GLOSSARY, key=len, reverse=True):
        if k == key or f" {k} " in f" {key} ":
            return {"term": k, "meaning": GLOSSARY[k]}
    return {"term": term, "meaning": None}
