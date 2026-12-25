"""Setting up, exporting and removing a person's data."""
import csv
import io
import json
import zipfile

from django.db import transaction
from django.utils import timezone

from companion.models import Jar, Taste
from engine import dates, packs
from engine.categories import LOVES
from ledger.models import Account, Recurring


@transaction.atomic
def finish_hello(user, d):
    pack = packs.get(d["country"])
    user.name, user.country = d["name"].strip(), pack.code
    user.currency = (d["currency"] or "USD") if pack.code == "XX" else pack.currency
    user.timezone = d["timezone"] or pack.timezone
    user.pay_rhythm, user.pay_amount = d["pay_rhythm"], d["pay_amount"]
    user.payday_day, user.payday_anchor = d["payday_day"] or 1, d["payday_anchor"]
    user.weekly_spend = d["weekly_spend"] or 0
    user.loves = d["loves"]
    user.onboarded_at = timezone.now()
    user.save()
    today = user.today()
    Account.objects.create(user=user, name="My bank account", kind="everyday", opening=d["balance"])
    if d["savings"]:
        Account.objects.create(user=user, name="My savings", kind="savings", opening=d["savings"])
    if d["rent"]:
        day = d["rent_day"] or 1
        due = dates.clamp_day(today.year, today.month, day)
        Recurring.objects.create(user=user, name="Rent", category="rent", kind="bill", cadence="monthly", amount=-d["rent"], first_amount=-d["rent"],
                                 next_date=due if due >= today else dates.add_months(due, 1, day), by_hand=True)
    save_tastes(user, d["loves"], d["dont_mind"])
    if d["goal_name"] and d["goal_amount"]:
        Jar.objects.create(user=user, kind="goal", name=d["goal_name"].strip(), target=d["goal_amount"], by_date=dates.add_months(today, 12))


def save_tastes(user, loves, dont_mind):
    joys = {cat for slug in loves for cat in LOVES[slug][2] if cat not in ("education", "family")}
    for cat in joys:
        Taste.objects.update_or_create(user=user, category=cat, defaults={"feeling": "joy"})
    for cat in set(dont_mind) - joys:
        Taste.objects.update_or_create(user=user, category=cat, defaults={"feeling": "indifferent"})


def _safe_cell(value):
    """Stop spreadsheet programs from running a cell that starts like a formula."""
    text = str(value)
    return "'" + text if text[:1] in "=+-@\t\r" else text


def export(user):
    """Everything we hold about someone, as a zip of a spreadsheet and a JSON file."""
    from engine.money import unit
    base = unit(user.currency)
    sheet = io.StringIO()
    out = csv.writer(sheet)
    out.writerow(["Date", "Description", "Merchant", "Category", "Amount", "Currency", "Account"])
    for t in user.transactions.select_related("account").order_by("date", "id"):
        out.writerow([t.date, _safe_cell(t.description), _safe_cell(t.merchant), t.cat.label, t.amount / base if base > 1 else t.amount, user.currency, _safe_cell(t.account.name)])

    def rows(qs, *fields):
        return [dict(zip(fields, r)) for r in qs.values_list(*fields)]
    everything = {
        "about": {"note": f"Amounts are whole numbers in the smallest unit of {user.currency} ({base} = 1).", "exported": timezone.now()},
        "you": {f: getattr(user, f) for f in ("email", "phone", "name", "country", "currency", "timezone", "pay_rhythm", "payday_day", "payday_anchor", "pay_amount", "weekly_spend", "loves", "joined_at")},
        "accounts": [{"name": a.name, "kind": a.kind, "balance": a.balance} for a in user.accounts.all()],
        "transactions": rows(user.transactions, "date", "description", "merchant", "category", "amount", "source", "account__name"),
        "regular_payments": rows(user.recurring, "name", "kind", "category", "cadence", "amount", "next_date", "cancelled_on"),
        "jars": [{"name": j.name, "kind": j.kind, "target": j.target, "by": j.by_date, "entries": rows(j.entries, "day", "amount", "account__name")} for j in user.jars.all()],
        "debts": rows(user.debts, "name", "kind", "balance", "rate", "payment", "due_day"),
        "big_days": rows(user.plans, "name", "day", "amount", "paid"),
        "tastes": rows(user.tastes, "category", "feeling"),
        "answers": rows(user.moves, "day", "title", "answer"),
        "chat": rows(user.chat, "created_at", "mine", "text"),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("payments.csv", "\ufeff" + sheet.getvalue())
        z.writestr("everything.json", json.dumps(everything, default=str, indent=2, ensure_ascii=False))
    return buffer.getvalue()
