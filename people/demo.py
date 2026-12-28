"""Ravi from the product plan: 28, Pune, ₹45,000 a month, loves cricket and street food, runs short most months.

Dates are worked out from today, so the demo always tells the same story whenever it is opened: he has money now,
and runs out a few days before payday.
"""
import random
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from companion.models import Debt, Jar
from companion.snapshot import Snapshot
from engine import categorize, dates
from ledger.models import Account, Transaction
from ledger.services import refresh_recurring

from .services import save_tastes

SHORT_BY = 3000_00


@transaction.atomic
def build_ravi(user):
    rng = random.Random(28)
    user.name, user.country, user.currency, user.timezone = "Ravi", "IN", "INR", "Asia/Kolkata"
    # Paid on the 1st. In the last days of a month that's too soon for his money to run out on the way, so then it's the 7th.
    today = user.today()
    payday = 1 if (dates.add_months(today, 1, 1) - today).days >= 8 else 7
    user.pay_rhythm, user.payday_day, user.pay_amount = "monthly", payday, 45_000_00
    user.weekly_spend, user.loves = 4_500_00, ["sport", "food"]
    user.onboarded_at = timezone.now() - timedelta(days=200)
    user.save()
    bank = Account.objects.create(user=user, name="HDFC salary account", kind="everyday")
    Account.objects.create(user=user, name="SBI savings", kind="savings", opening=38_000_00)
    save_tastes(user, user.loves, ["subscriptions"])

    rows = []

    def add(day, rupees, text):
        if day <= today:
            rows.append((day, round(rupees * 100), text))

    start = dates.add_months(today.replace(day=1), -6)
    for i in range(7):
        first = dates.add_months(start, i)
        on = lambda d: dates.clamp_day(first.year, first.month, d)
        add(on(payday), 45_000, "NEFT CR SALARY BLUEPEAK SOFTWARE PVT LTD")
        add(on(3), -12_000, "UPI/DR/RENT SHINDE HOUSE/OKAXIS")
        add(on(5), -4_000, "UPI/DR/AAI NAGPUR FAMILY/SBIN")
        add(on(6), -2_150, "ACH D- BAJAJ FINANCE PHONE EMI")
        add(on(8), -rng.randint(780, 1150), "BILLPAY MSEDCL ELECTRICITY")
        add(on(10), -920, "BILLPAY AXIS CREDIT CARD PAYMENT")
        add(on(12), -299, "AIRTEL PREPAID RECHARGE")
        add(on(14), -589, "ACT BROADBAND INTERNET")
        add(on(17), -199, "NETFLIX.COM MUMBAI")
        add(on(21), -299, "AMAZON PRIME VIDEO MEMBERSHIP")
        add(on(23), -119, "SPOTIFY INDIA")
        if i % 2 == 0:
            add(on(19), -1_480, "IRCTC TATKAL PUNE NAGPUR")
            add(on(22), -1_390, "IRCTC TATKAL NAGPUR PUNE")
        if i in (1, 3, 5):
            add(on(26), -23.60 * rng.choice([1, 2]), "ATM FEE OTHER BANK CHARGE")
        if i == 4:
            add(on(12), -590, "LATE FEE CREDIT CARD AXIS")
        add(on(rng.randint(8, 20)), -rng.randint(700, 1900), rng.choice(["MYNTRA DESIGNS", "AMAZON PAY INDIA", "FLIPKART INTERNET"]))
        add(on(rng.randint(8, 27)), -rng.randint(600, 1600), rng.choice(["MYNTRA DESIGNS", "AMAZON PAY INDIA", "AJIO"]))
        add(on(rng.randint(5, 25)), -rng.randint(220, 480), "BOOKMYSHOW")
        add(on(rng.randint(5, 25)), -180, "UPI/DR/STAR HAIRCUT SALON/YBL")
    street = ["UPI/DR/JOSHI VADA PAV/PAYTM", "UPI/DR/FC ROAD PANI PURI/YBL", "UPI/DR/KATTA CHAI TEA/OKSBI", "UPI/DR/GOODLUCK CAFE/YBL", "SWIGGY BANGALORE", "ZOMATO ONLINE ORDER"]
    day = start
    while day < today:                      # today starts fresh
        if rng.random() < 0.72:
            pick = rng.choice(street)
            add(day, -(rng.randint(230, 460) if "SWIGGY" in pick or "ZOMATO" in pick else rng.randint(50, 190)), pick)
        if rng.random() < 0.55:
            add(day, -rng.randint(40, 170), rng.choice(["PUNE METRO RECHARGE", "RAPIDO BIKE TAXI", "UPI/DR/AUTO RICKSHAW/YBL"]))
        if day.weekday() == 5:
            add(day, -rng.randint(300, 400), "UPI/DR/CRICKET TURF BANER/OKICICI")
        if day.weekday() in (2, 6):
            add(day, -rng.randint(520, 1_080), rng.choice(["DMART BANER PUNE", "ZEPTO MARKETPLACE", "UPI/DR/SAI KIRANA STORE/YBL"]))
        if day.weekday() == 4 and rng.random() < 0.75:
            add(day, -rng.randint(700, 1_450), "UPI/DR/DINNER WITH FRIENDS RESTAURANT/YBL")
        day += timedelta(days=1)

    txns = []
    for day, amount, text in sorted(rows, key=lambda r: r[0]):
        merchant, category = categorize.recognise(text, amount, "IN")
        txns.append(Transaction(user=user, account=bank, date=day, amount=amount, description=text, merchant=merchant, category=category, source="demo"))
    Transaction.objects.bulk_create(txns)
    refresh_recurring(user)

    card = user.recurring.filter(kind="loan", amount=-920_00).first()
    phone = user.recurring.filter(kind="loan", amount=-2150_00).first()
    Debt.objects.create(user=user, name="Axis credit card", kind="card", balance=18_400_00, start_balance=24_000_00, rate=4200, payment=920_00, due_day=10, recurring=card)
    Debt.objects.create(user=user, name="Phone on EMI", kind="bnpl", balance=8_600_00, start_balance=25_800_00, rate=1400, payment=2_150_00, due_day=6, recurring=phone)
    Jar.objects.create(user=user, kind="goal", name="Bike", icon="bike", target=60_000_00, by_date=dates.add_months(today, 14))

    # Set the bank balance so the forecast lands where the story says: ₹3,000 short before payday.
    s = Snapshot(user)
    bank.set_balance(bank.balance - s.forecast.low_balance - SHORT_BY)
