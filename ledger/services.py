"""Putting money movements into the ledger, carefully."""
from collections import Counter
from datetime import date, timedelta

from django.db import transaction

from engine import categorize, recurring, statements

from .models import MerchantRule, Recurring, Transaction


def rules_for(user):
    return dict(MerchantRule.objects.filter(user=user).values_list("merchant", "category"))


def record(user, account, day, amount, description, source="manual", category=None):
    merchant, guess = categorize.recognise(description, amount, user.country, rules_for(user))
    return Transaction.objects.create(
        user=user, account=account, date=day, amount=amount, description=description[:250],
        merchant=merchant, category=category or guess, source=source,
    )


def teach(user, txn, category):
    """Correct one payment, and remember it for this merchant from now on."""
    MerchantRule.objects.update_or_create(user=user, merchant=txn.merchant.lower(), defaults={"category": category})
    same = Transaction.objects.filter(user=user, merchant=txn.merchant)
    same = same.filter(amount__lt=0) if txn.amount < 0 else same.filter(amount__gt=0)
    changed = same.update(category=category)
    refresh_recurring(user)
    return changed


# ---------------------------------------------------------------- statements
def _key(day, amount, description):
    return (day.isoformat(), amount, " ".join(description.upper().split())[:60])


def prepare_upload(user, account, filename, data, password=""):
    """Read a file into rows waiting for a yes. Marks what we already have."""
    parsed = statements.read_file(filename, data, user.currency, user.pack.day_first, password, today=user.today())
    first, last = min(r.day for r in parsed.rows), max(r.day for r in parsed.rows)
    have = list(Transaction.objects.filter(user=user, account=account, date__gte=first - timedelta(days=2), date__lte=last + timedelta(days=2)))
    exact = Counter(_key(t.date, t.amount, t.description) for t in have)
    # things typed in by hand won't match word for word, so match on amount and nearby date
    loose = [t for t in have if t.source in ("manual", "message")]
    rules, rows = rules_for(user), []
    for r in parsed.rows:
        key, status = _key(r.day, r.amount, r.description), "new"
        if exact[key] > 0:
            exact[key] -= 1
            status = "have"
        else:
            twin = next((t for t in loose if t.amount == r.amount and abs((t.date - r.day).days) <= 2), None)
            if twin:
                loose.remove(twin)
                status = "maybe"
        merchant, category = categorize.recognise(r.description, r.amount, user.country, rules)
        rows.append({"d": r.day.isoformat(), "a": r.amount, "t": r.description, "m": merchant, "c": category, "s": status, "k": r.marked})
    user.uploads.filter(confirmed=False).delete()
    upload = user.uploads.create(account=account, filename=filename[-120:], rows=rows, closing=parsed.closing)
    return upload, parsed


@transaction.atomic
def confirm_upload(upload, keep, balance_now=None, flip=False):
    """Save the chosen rows. `keep` is a set of row numbers."""
    user, account = upload.user, upload.account
    before = account.balance
    chosen = [r for i, r in enumerate(upload.rows) if i in keep]
    rules, new = rules_for(user), []
    # "wrong way round" is about the amounts we had to guess; one the bank marked CR or DR is right already
    all_marked = all(r.get("k") for r in upload.rows)
    for r in chosen:
        amount, merchant, category = r["a"], r["m"], r["c"]
        if flip and (all_marked or not r.get("k")):
            amount = -amount
            merchant, category = categorize.recognise(r["t"], amount, user.country, rules)
        new.append(Transaction(user=user, account=account, upload=upload, date=date.fromisoformat(r["d"]), amount=amount,
                               description=r["t"], merchant=merchant, category=category, source="statement"))
    Transaction.objects.bulk_create(new, batch_size=1000)
    del account._balance
    # The balance people see should be the real one. Old history must not change it.
    if balance_now is None or balance_now == before:
        account.keep_balance(before)
    else:
        account.set_balance(balance_now)
        upload.shift = balance_now - before
    upload.confirmed, upload.rows = True, []
    upload.save()
    refresh_recurring(user)
    return len(new)


def likely_balance(upload):
    """What the account should hold now, judging by the last printed balance. None for older statements, which can't know."""
    last = max(date.fromisoformat(r["d"]) for r in upload.rows)
    if upload.closing is None or (upload.user.today() - last).days > 10:
        return None
    later = upload.account.transactions.filter(date__gt=last)
    return upload.closing + sum(t.amount for t in later)


@transaction.atomic
def undo_upload(upload):
    account = upload.account
    before = account.balance - upload.shift
    upload.transactions.all().delete()
    account.keep_balance(before)
    upload.delete()
    refresh_recurring(account.user)


# ---------------------------------------------------------------- repeating payments
def refresh_recurring(user):
    """Re-detect repeating payments, without trampling on what the person told us."""
    today = user.today()
    txns = list(user.transactions.filter(date__gte=today - timedelta(days=430)).only("date", "amount", "merchant", "category"))
    found = {(r.merchant, r.kind): r for r in recurring.detect(txns, today)}
    existing = {(r.name, r.kind): r for r in user.recurring.all()}
    for key, r in found.items():
        row = existing.pop(key, None)
        if row is None:
            Recurring.objects.create(
                user=user, name=r.merchant, category=r.category, kind=r.kind, cadence=r.cadence, amount=r.amount,
                first_amount=r.first_amount, times=r.times, next_date=r.next_date, last_date=r.last_date, day=r.day)
            continue
        if row.ignored:
            continue
        row.last_date, row.times, row.first_amount = r.last_date, r.times, r.first_amount
        row.next_date, row.day = r.next_date, r.day
        if not row.by_hand:
            row.category, row.cadence, row.amount = r.category, r.cadence, r.amount
        row.save()
    for row in existing.values():
        if row.ignored:
            continue
        if row.by_hand:
            _roll_forward(row, txns, today)
        elif not row.cancelled_on:
            row.delete()             # it was detected before and has since stopped


def _roll_forward(row, txns, today):
    """Hand-entered bills: once the payment shows up, or its day passes, look to the next one."""
    paid = [t.date for t in txns if t.merchant.lower() == row.name.lower() and (t.amount < 0) == (row.amount < 0)]
    latest = max(paid, default=None)
    if row.last_date and row.last_date > today - timedelta(days=400) and (latest is None or latest < row.last_date):
        # the payment that ticked this bill off was deleted, so the bill is due again
        back = recurring.step(row.next_date, row.cadence, row.day, back=True)
        row.next_date, row.last_date = back if back >= today else row.next_date, latest
    elif latest and latest != row.last_date:
        row.last_date = latest
        while row.next_date <= row.last_date + timedelta(days=5):
            row.next_date = recurring.step(row.next_date, row.cadence, row.day)
    while row.next_date < today:
        row.next_date = recurring.step(row.next_date, row.cadence, row.day)
    row.save()
