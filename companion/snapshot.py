"""One honest picture of a person's money, worked out once per page.

This is the only place where the database meets the engines.
"""
from collections import defaultdict
from datetime import timedelta
from functools import cached_property

from engine import dates, floors, forecast, leaks, recurring
from engine.categories import CATEGORIES, SPEND
from engine.recurring import per_month

from . import balance

HISTORY = 200


class Snapshot:
    def __init__(self, user, today=None):
        self.user = user
        self.today = today or user.today()
        self.money = user.money

    # ------------------------------------------------------------ what you have
    @cached_property
    def accounts(self):
        return balance.accounts(self.user)

    @cached_property
    def everyday(self):
        return sum(a.balance for a in self.accounts if a.spendable)

    @cached_property
    def savings(self):
        return sum(a.balance for a in self.accounts if not a.spendable)

    @cached_property
    def main_account(self):
        return next((a for a in self.accounts if a.kind == "everyday"), None) or next((a for a in self.accounts if a.spendable), None) or (self.accounts[0] if self.accounts else None)

    @cached_property
    def savings_account(self):
        return max((a for a in self.accounts if not a.spendable), key=lambda a: a.balance, default=None)

    @cached_property
    def jars(self):
        """Every jar, with .saved, .in_everyday and .in_savings worked out."""
        spend = {a.id: a.spendable for a in self.accounts}
        jars = list(self.user.jars.prefetch_related("entries"))
        for jar in jars:
            jar.in_everyday = sum(e.amount for e in jar.entries.all() if spend.get(e.account_id))
            jar.in_savings = sum(e.amount for e in jar.entries.all() if not spend.get(e.account_id))
            jar.saved = jar.in_everyday + jar.in_savings
            jar.percent = min(100, round(jar.saved * 100 / jar.target)) if jar.target else 0
        return jars

    @cached_property
    def cushion(self):
        return next((j for j in self.jars if j.kind == "cushion"), None)

    @property
    def goals(self):
        return [j for j in self.jars if j.kind == "goal" and not j.done_at]

    @cached_property
    def cushion_saved(self):
        return self.cushion.saved if self.cushion else 0

    @cached_property
    def set_aside(self):
        return sum(j.in_everyday for j in self.jars)

    @cached_property
    def free(self):
        """Everyday money without a job."""
        return self.everyday - self.set_aside

    @cached_property
    def idle(self):
        """Savings that no jar has claimed."""
        return max(0, self.savings - sum(j.in_savings for j in self.jars))

    # ------------------------------------------------------------ what moves
    @cached_property
    def txns(self):
        return list(self.user.transactions.filter(date__gte=self.today - timedelta(days=HISTORY), date__lte=self.today)
                    .only("date", "amount", "merchant", "category", "account_id", "user_id", "description"))

    @cached_property
    def data_days(self):
        return (self.today - min(t.date for t in self.txns)).days if self.txns else 0

    @property
    def has_data(self):
        return bool(self.user.pay_amount) and bool(self.accounts)

    @cached_property
    def recurring(self):
        return list(self.user.recurring.filter(ignored=False))

    @cached_property
    def active(self):
        """Repeating payments still going (cancelled ones are only interesting to the leak finder)."""
        return [r for r in self.recurring if not r.cancelled_on]

    @cached_property
    def subs(self):
        return [r for r in self.recurring if r.kind == "subscription" and (not r.cancelled_on or r.still_charging)]

    @cached_property
    def debts(self):
        return [d for d in self.user.debts.select_related("recurring") if d.balance > 0]

    @cached_property
    def plans(self):
        return list(self.user.plans.filter(paid=False, day__gte=self.today).select_related("jar"))

    @cached_property
    def overdue(self):
        """Big days that went by without an answer. Nobody knows yet if they were paid, so the forecast leaves them out."""
        return list(self.user.plans.filter(paid=False, day__lt=self.today).select_related("jar"))

    @cached_property
    def tastes(self):
        return dict(self.user.tastes.values_list("category", "feeling"))

    @cached_property
    def _regular_names(self):
        return {r.name for r in self.recurring if r.amount < 0}

    @cached_property
    def everyday_spend(self):
        """Spending you decide on day by day: no rent, bills, subscriptions or loan payments."""
        return [t for t in self.txns if t.amount < 0 and t.category in SPEND
                and t.category not in ("rent", "emi", "insurance") and t.merchant not in self._regular_names]

    @cached_property
    def spent_today(self):
        return -sum(t.amount for t in self.everyday_spend if t.date == self.today)

    @cached_property
    def pace(self):
        spend = [(t.date, -t.amount) for t in self.everyday_spend]
        return forecast.daily_pace(spend, self.today, fallback=self.user.weekly_spend // 7)

    def balance_days(self, days):
        """[(day, everyday money at the end of it)], oldest first, going back no further than the payments we know."""
        spend, by_day = {a.id for a in self.accounts if a.spendable}, defaultdict(int)
        for t in self.txns:
            if t.account_id in spend:
                by_day[t.date] += t.amount
        out, left = [], self.everyday
        for i in range(min(days, self.data_days + 1)):
            day = self.today - timedelta(days=i)
            out.append((day, left))
            left -= by_day.get(day, 0)
        return out[::-1]

    # ------------------------------------------------------------ income
    @cached_property
    def _incomes(self):
        return [t for t in self.txns if t.amount > 0 and t.category == "income"]

    @cached_property
    def monthly_income(self):
        if self.user.irregular and len(self._incomes) >= 4:
            return forecast.steady_income([(t.date, t.amount) for t in self._incomes], self.today) * 52 // 12
        return self.user.monthly_income

    def _is_pay(self, r):
        pay = self.user.pay_amount
        return r.kind == "income" and pay and abs(r.amount - pay) <= pay * 0.35

    @cached_property
    def until(self):
        u = self.user
        return dates.next_payday(u.pay_rhythm, self.today, u.payday_day, u.payday_anchor) or self.today + timedelta(days=30)

    @cached_property
    def pay_is_late(self):
        """Payday came in the last few days but we haven't seen the money."""
        u = self.user
        last = dates.last_payday(u.pay_rhythm, self.today, u.payday_day, u.payday_anchor)
        if not last or not u.pay_amount or (self.today - last).days > 3:
            return False
        if u.onboarded_at and u.onboarded_at.date() >= last:
            return False
        return not any(t.amount >= u.pay_amount // 2 and t.date >= last - timedelta(days=5) for t in self._incomes)

    # ------------------------------------------------------------ what's coming
    def dues_until(self, end):
        """Every known payment between today and `end`."""
        out = []
        for r in self.active:
            if self._is_pay(r) or (r.kind == "income" and self.user.irregular):
                continue
            day = (r.day or r.next_date.day) if r.cadence in ("monthly", "quarterly", "yearly") else None
            for d in recurring.occurrences(r.next_date, r.cadence, self.today, end, day):
                out.append(forecast.Due(d, r.amount, r.name, r.kind, r.id))
        for debt in self.debts:
            if debt.payment and (not debt.recurring_id or debt.recurring.cancelled_on):
                d = dates.clamp_day(self.today.year, self.today.month, debt.due_day)
                d = d if d >= self.today else dates.add_months(d, 1, debt.due_day)
                while d < end:
                    out.append(forecast.Due(d, -min(debt.payment, debt.balance), debt.name, "loan"))
                    d = dates.add_months(d, 1, debt.due_day)
        for p in self.plans:
            if p.day < end:
                saved = next((j.saved for j in self.jars if j.id == p.jar_id), 0)
                if p.amount > saved:
                    out.append(forecast.Due(p.day, saved - p.amount, p.name, "plan", p.id))
        return sorted(out, key=lambda d: d.day)

    @cached_property
    def forecast_args(self):
        u = self.user
        dues, daily = self.dues_until(self.until), 0
        if u.irregular:
            daily = self.monthly_income * 12 // 365 if len(self._incomes) >= 4 else u.pay_amount * 8 // 300   # a careful 80%
        elif self.pay_is_late:
            dues = dues + [forecast.Due(self.today, u.pay_amount, "Your pay", "income")]
        return dict(today=self.today, until=self.until, free=self.free, dues=dues, pace=self.pace,
                    spent_today=self.spent_today, daily_income=daily, usual_income=u.pay_amount)

    @cached_property
    def forecast(self):
        return forecast.run(**self.forecast_args)

    # ------------------------------------------------------------ a normal month
    @cached_property
    def monthly_regular(self):
        """Repeating payments and unlinked loan payments, per month."""
        total = sum(r.monthly for r in self.active if r.amount < 0 and r.category != "savings")
        return total + sum(d.payment for d in self.debts if not d.recurring_id)

    @cached_property
    def monthly_needs(self):
        """The must-pays: what a month costs if you cut everything you could."""
        must = sum(r.monthly for r in self.active if r.amount < 0 and r.kind != "subscription" and r.category != "savings")
        must += sum(d.payment for d in self.debts if not d.recurring_id)
        spend = self.everyday_spend
        if self.data_days >= 14 and spend:
            days = min(self.data_days, 90)
            start = self.today - timedelta(days=days)
            needs = -sum(t.amount for t in spend if CATEGORIES[t.category].group == "need" and start <= t.date < self.today)
            must += needs * 30 // days
        else:
            must += self.pace * 30 * 6 // 10
        return must or self.monthly_income * 6 // 10

    @cached_property
    def monthly_usual(self):
        return self.monthly_regular + self.pace * 30

    @cached_property
    def monthly_leftover(self):
        return self.monthly_income - self.monthly_usual

    # ------------------------------------------------------------ looking back
    @cached_property
    def low_months(self):
        """(times money ran very low, cycles looked at) over the last 3 paydays."""
        u = self.user
        if u.irregular or not self.txns or not u.pay_amount:
            return 0, 0
        spend_ids = {a.id for a in self.accounts if a.spendable}
        by_day = defaultdict(int)
        for t in self.txns:
            if t.account_id in spend_ids:
                by_day[t.date] += t.amount
        ends, d = [], dates.last_payday(u.pay_rhythm, self.today, u.payday_day, u.payday_anchor)
        first = min(t.date for t in self.txns)
        for _ in range(3):
            before = dates.last_payday(u.pay_rhythm, d - timedelta(days=1), u.payday_day, u.payday_anchor)
            if before < first:
                break
            ends.append((before, d))
            d = before
        if not ends:
            return 0, 0
        low = {}
        balance, day, oldest = self.everyday, self.today, ends[-1][0]
        while day >= oldest:
            low[day] = balance                    # closing balance that day
            balance -= by_day.get(day, 0)
            day -= timedelta(days=1)
        line = u.pay_amount * 3 // 100
        times = sum(min(v for k, v in low.items() if a <= k < b) < line for a, b in ends)
        return times, len(ends)

    def month(self, first_day):
        """Totals for one calendar month."""
        nxt = dates.add_months(first_day, 1, 1)
        rows = [t for t in self.txns if first_day <= t.date < nxt]
        spend = defaultdict(int)
        for t in rows:
            if t.amount < 0 and t.category in SPEND:
                spend[t.category] -= t.amount
        return {
            "rows": rows, "spend": dict(spend), "out": sum(spend.values()),
            "in": sum(t.amount for t in rows if t.amount > 0 and CATEGORIES[t.category].group == "income"),
        }

    # ------------------------------------------------------------ leaks
    @cached_property
    def fees(self):
        since = self.today - timedelta(days=90)
        rows = [t for t in self.txns if t.category == "fees" and t.amount < 0 and t.date >= since]
        return -sum(t.amount for t in rows), len(rows)

    @cached_property
    def quiet_leaks(self):
        """Leaks someone said they're happy with."""
        return set(self.user.moves.filter(answer__in=("dismissed", "protected"), kind__startswith="leak_").values_list("key", flat=True))

    @cached_property
    def leaks(self):
        total, count = self.fees
        found = leaks.find(self.subs, total // 3, count, self.money, self.user.love_tags)
        return [l for l in found if f"leak:{l.key}" not in self.quiet_leaks]

    @property
    def sure_leaks(self):
        return [l for l in self.leaks if l.sure]

    @cached_property
    def plugged(self):
        """What cancelled things used to cost each month."""
        return sum(r.monthly for r in self.recurring if r.cancelled_on and not r.still_charging)

    # ------------------------------------------------------------ debts and floors
    @cached_property
    def pricey(self):
        line = self.user.pack.pricey_debt
        return sorted((d for d in self.debts if d.rate > line), key=lambda d: (-d.rate, d.balance))

    @cached_property
    def _floors(self):
        low, cycles = self.low_months
        line = self.user.pack.pricey_debt
        every_pricey = [d for d in self.user.debts.all() if d.rate > line]
        return floors.assess(
            forecast=self.forecast, low_months=low, cycles=cycles, cushion=self.cushion_saved,
            monthly_needs=self.monthly_needs, pricey_owed=sum(d.balance for d in self.pricey),
            pricey_start=sum(max(d.start_balance, d.balance) for d in every_pricey), any_debt=bool(self.debts),
            leak_monthly=sum(l.monthly for l in self.sure_leaks), plugged_monthly=self.plugged,
            goals_saved=sum(g.saved for g in self.goals), goals_target=sum(g.target for g in self.goals),
            has_data=self.has_data, money=self.money, cover=dates.cover)

    @property
    def floors(self):
        return self._floors[0]

    @property
    def floor(self):
        return self._floors[1]

    @property
    def runs_out(self):
        """'tomorrow' or 'on Friday 25 Dec'."""
        words = dates.day_name(self.forecast.short_on, self.today)
        return words if words in ("today", "tomorrow") else f"on {words}"

    @cached_property
    def headline(self):
        """The first sentence on the home screen: will I be okay?"""
        f, m = self.forecast, self.money
        when = "for the next 30 days" if self.user.irregular else f"until payday on {dates.day_name(self.until)}"
        if not self.has_data:
            return "Let's finish setting you up."
        if f.status == "short":
            if f.short_on == self.today:
                return "You're out of everyday money today. Let's sort it."
            return f"At this pace your money runs out {self.runs_out}, {m(f.short_by)} short of payday." if not self.user.irregular else f"At this pace your money runs out {self.runs_out}."
        if f.status == "tight":
            return f"You'll be okay {when}, but it's close."
        return f"You'll be okay {when}."
