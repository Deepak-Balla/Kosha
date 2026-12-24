"""The money maths. No database needed."""
from datetime import date, timedelta
from types import SimpleNamespace as Obj

from django.test import SimpleTestCase

from engine import categorize, dates, debts, forecast, leaks, money, packs, recurring, textin, whatif
from engine.statements import CantRead, read_table

D = date


class Money(SimpleTestCase):
    def test_reads_like_people_write(self):
        for text, want in {"₹1,23,456.78": 12345678, "250": 25000, "1.234,56": 123456, "(500.00)": -50000, "250.00 Dr": -25000, "300 CR": 30000,
                           "-40": -4000, "40-": -4000, "Rs. 99": 9900, "12,50": 1250, "1,500": 150000, "": None, "abc": None, "2026-12-24": None}.items():
            self.assertEqual(money.parse(text, "INR"), want, text)

    def test_words_people_type(self):
        for text, want in {"1.5 lakh": 1_50_000_00, "2k": 2000_00, "1 crore": 1_00_00_000_00, "2 cr": 2_00_00_000_00, "Rs 500/-": 500_00, "1e5": None, "12abc34": None, "9" * 30: None}.items():
            self.assertEqual(money.parse(text, "INR", typed=True), want, text)
        self.assertEqual(money.parse("3000CR", "INR"), 3000_00)

    def test_european_amounts(self):
        for text, want in {"1234,56": 1234_56, "1.234": 1234_00, "1.234,56": 1234_56, "1 234,56": 1234_56, "0.50": 50}.items():
            self.assertEqual(money.parse(text, "EUR"), want, text)

    def test_finds_the_price_in_a_sentence(self):
        for text, want in {"an iphone 15 for 80000?": 80000_00, "a 3 month gym plan for 9000": 9000_00, "a 1 crore house": 1_00_00_000_00, "dinner 900 for 4": 900_00, "₹200 7up": 200_00}.items():
            self.assertEqual(money.find(text, "INR")[0], want, text)
        self.assertIsNone(money.find("no number", "INR"))

    def test_shows_local_style(self):
        self.assertEqual(money.fmt(12345678_00, "INR"), "₹1,23,45,678")
        self.assertEqual(money.fmt(12345678_00, "USD"), "$12,345,678")
        self.assertEqual(money.fmt(-1550, "GBP", True), "−£15.50")
        self.assertEqual(money.fmt(-20, "INR"), "₹0")
        self.assertEqual(money.fmt(1500, "JPY"), "¥1,500")

    def test_nice_numbers(self):
        self.assertEqual(money.nice(1837_00, "INR"), 1850_00)
        self.assertEqual(money.nice(1837_00, "INR", down=True), 1800_00)


class Dates(SimpleTestCase):
    def test_paydays(self):
        self.assertEqual(dates.next_payday("monthly", D(2026, 12, 24), 1), D(2027, 1, 1))
        self.assertEqual(dates.next_payday("monthly", D(2027, 1, 31), 31), D(2027, 2, 28))
        self.assertEqual(dates.next_payday("monthly", D(2027, 2, 27), 31), D(2027, 2, 28))
        self.assertEqual(dates.next_payday("semimonthly", D(2026, 12, 15)), D(2026, 12, 31))
        self.assertEqual(dates.next_payday("semimonthly", D(2026, 12, 31)), D(2027, 1, 15))
        self.assertEqual(dates.next_payday("fortnightly", D(2026, 12, 24), anchor=D(2026, 12, 18)), D(2027, 1, 1))
        self.assertEqual(dates.next_payday("weekly", D(2026, 12, 18), anchor=D(2026, 12, 25)), D(2026, 12, 25))
        self.assertIsNone(dates.next_payday("irregular", D(2026, 1, 1)))
        self.assertEqual(dates.last_payday("monthly", D(2026, 12, 24), 28), D(2026, 11, 28))
        self.assertEqual(dates.last_payday("weekly", D(2026, 12, 24), anchor=D(2026, 12, 25)), D(2026, 12, 18))

    def test_easter_and_thanksgiving(self):
        days = {(n, d.year): d for d, n, _ in packs.big_days("GB", D(2027, 1, 1), D(2028, 12, 31))}
        self.assertEqual((days["Easter", 2027], days["Easter", 2028]), (D(2027, 3, 28), D(2028, 4, 16)))
        us = {n: d for d, n, _ in packs.big_days("US", D(2027, 1, 1), D(2027, 12, 31))}
        self.assertEqual(us["Thanksgiving"], D(2027, 11, 25))


class Forecast(SimpleTestCase):
    today = D(2026, 12, 20)
    payday = D(2027, 1, 1)      # 12 days

    def run_it(self, **kw):
        base = dict(today=self.today, until=self.payday, free=12_000_00, dues=[], pace=500_00, usual_income=0)
        return forecast.run(**{**base, **kw})

    def test_shares_what_is_left(self):
        f = self.run_it(dues=[forecast.Due(D(2026, 12, 25), -2_400_00, "Phone")])
        self.assertEqual((f.days_left, f.committed, f.raw_per_day), (12, 2_400_00, 800_00))
        self.assertEqual(f.end_balance, 12_000_00 - 2_400_00 - 6_000_00)
        self.assertEqual(f.status, "ok")

    def test_a_coffee_costs_exactly_one_coffee_today(self):
        before = self.run_it(cap=False)
        after = self.run_it(cap=False, free=12_000_00 - 150_00, spent_today=150_00)
        self.assertEqual(before.safe_today - after.safe_today, 150_00)
        self.assertEqual(before.safe_per_day, after.safe_per_day)

    def test_shortfall_day_and_size(self):
        f = self.run_it(free=3_000_00)
        self.assertEqual((f.status, f.short_on, f.short_by), ("short", D(2026, 12, 26), 3_000_00))

    def test_bill_on_payday_is_not_counted_before_it(self):
        self.assertEqual(self.run_it(dues=[forecast.Due(self.payday, -5_000_00, "Rent")]).committed, 0)

    def test_money_that_has_not_arrived_cannot_be_spent(self):
        pay = forecast.Due(D(2026, 12, 26), 90_000_00, "Client", "income")
        f = self.run_it(free=600_00, dues=[pay], cap=False, pace=0)
        self.assertEqual((f.safe_per_day, f.pinch), (100_00, D(2026, 12, 26)))        # 600 over the 6 days until it lands
        self.assertGreater(f.even_per_day, 7_000_00)
        self.assertEqual(self.run_it(free=0, daily_income=2_000_00).safe_today, 0)

    def test_buffer_never_exceeds_a_tenth(self):
        self.assertEqual(self.run_it(usual_income=1_00_000_00).buffer, 1_200_00)
        self.assertEqual(self.run_it(free=-500_00, usual_income=1_00_000_00).buffer, 0)

    def test_plenty_of_money_is_not_a_reason_to_spend(self):
        f = self.run_it(free=5_00_000_00)
        self.assertEqual(f.safe_per_day, 750_00)
        self.assertTrue(f.capped)

    def test_one_splurge_does_not_change_the_pace_much(self):
        steady = [(self.today - timedelta(days=i), 500_00) for i in range(1, 61)]
        splurge = steady + [(self.today - timedelta(days=10), 40_000_00)]
        self.assertEqual(forecast.daily_pace(steady, self.today), 500_00)
        self.assertLess(forecast.daily_pace(splurge, self.today), 650_00)

    def test_careful_income(self):
        weeks = [5000, 5000, 5000, 20000]
        rows = [(self.today - timedelta(days=7 * i), v * 100) for i, v in enumerate(weeks)]
        self.assertEqual(forecast.steady_income(rows, self.today), 5000_00)


class Debt(SimpleTestCase):
    def test_no_interest_loan(self):
        self.assertEqual(debts.payoff(12_000_00, 0, 1_000_00), debts.Payoff(12, 0))

    def test_never_ending(self):
        self.assertIsNone(debts.payoff(1_00_000_00, 4200, 3_500_00).months)
        self.assertIsNone(debts.plan([debts.Owed(1, "x", 1_00_000_00, 4200, 3_000_00)])["months"])

    def test_matches_textbook(self):
        # 100,000 at 12% a year for 12 months is 8,884.88 a month
        p = debts.payoff(1_00_000_00, 1200, 8_884_88)
        self.assertEqual(p.months, 12 if p.months == 12 else 13)
        self.assertAlmostEqual(p.interest / 100, 6618.55, delta=1)

    def test_priciest_first_costs_least(self):
        owed = [debts.Owed(1, "card", 50_000_00, 4200, 3_000_00), debts.Owed(2, "loan", 10_000_00, 1200, 1_000_00)]
        best, quick = debts.plan(owed, 2_000_00, "save_most"), debts.plan(owed, 2_000_00, "quick_win")
        self.assertEqual((best["order"], quick["order"]), ([1, 2], [2, 1]))
        self.assertLessEqual(best["interest"], quick["interest"])
        self.assertLess(quick["finished"][2], best["finished"][2])

    def test_minimum_trap_is_long(self):
        t = debts.minimum_trap(18_400_00, 4200, packs.INDIA.card_min, 100)
        self.assertGreater(t.months, 60)
        self.assertGreater(t.interest, 18_400_00)


class Recognise(SimpleTestCase):
    def test_bank_gibberish(self):
        for text, want in {
            "UPI/DR/4471920/RAJU TEA STALL/YESB/q12@ybl": ("Raju Tea Stall", "eating_out"), "UPI-SWIGGY INSTAMART-x@y": ("Instamart", "groceries"),
            "UPI-SWIGGY-swiggy@axb": ("Swiggy", "eating_out"), "PUNE METRO RECHARGE": ("Pune Metro Recharge", "transport"),
            "LIC OF INDIA": ("LIC", "insurance"), "PUBLIC LIBRARY": ("Public Library", "other"), "LATE FEE CREDIT CARD": ("Credit card", "fees"),
            "ELECTRICITY BOARD": ("Electricity Board", "bills"), "TEAM OUTING": ("Team Outing", "other"),
        }.items():
            self.assertEqual(categorize.recognise(text, -100, "IN"), want, text)

    def test_learned_rules_win(self):
        self.assertEqual(categorize.recognise("UPI-SWIGGY-a@b", -1, "IN", {"swiggy": "groceries"})[1], "groceries")

    def test_money_in(self):
        self.assertEqual(categorize.recognise("AMAZON REFUND", 100, "IN")[1], "refund")
        self.assertEqual(categorize.recognise("NEFT ACME SALARY", 100, "IN")[1], "income")


class QuickText(SimpleTestCase):
    today = D(2026, 12, 24)

    def q(self, text, cur="INR"):
        return textin.quick(text, cur, self.today)

    def test_short_notes(self):
        for text, amount, words, day in [
            ("250 chai", -250_00, "chai", self.today), ("chai 250", -250_00, "chai", self.today), ("spent ₹1,200 on shoes", -1200_00, "shoes", self.today),
            ("got 5000 from papa", 5000_00, "papa", self.today), ("+300 sold old books", 300_00, "sold old books", self.today),
            ("yesterday 1.5k groceries", -1500_00, "groceries", D(2026, 12, 23)), ("2 samosas 40", -40_00, "2 samosas", self.today),
            ("250 chai day before yesterday", -250_00, "chai", D(2026, 12, 22)),
        ]:
            p = self.q(text)
            self.assertEqual((p.amount, p.description, p.day), (amount, words, day), text)

    def test_not_a_payment(self):
        for text in ("", "hello", "0 chai", "99999999999999999k x", "9999999999999 lakh x"):
            self.assertTrue(self.q(text).problem, text)

    def test_bank_messages(self):
        p = self.q("Rs.349.00 debited from A/c XX1234 on 22-12-26 to VPA zomato@hdfcbank ZOMATO. UPI Ref 635512. Not you? Call 1800...")
        self.assertEqual((p.amount, p.day, p.source), (-349_00, D(2026, 12, 22), "message"))
        self.assertIn("zomato", p.description.lower())
        p = self.q("Dear Customer, your A/c XX99 is credited with INR 45,000.00 on 01Dec26 by ACME CORP. Avl Bal INR 47,200.10")
        self.assertEqual((p.amount, p.day, p.description), (45000_00, D(2026, 12, 1), "ACME CORP"))
        p = self.q("ICICI Bank Acct XX123 debited for Rs 180.00 on 23-Dec-26; RAJU STORES credited. UPI:6355.")
        self.assertEqual((p.amount, p.description), (-180_00, "RAJU STORES"))

    def test_reminders_are_not_payments(self):
        self.assertIn("reminder", self.q("Your bill of Rs 1,299 for Airtel will be debited on 28-12-26 from your account").problem)
        self.assertTrue(self.q("123456 is the OTP for txn of INR 500.00 at Amazon. Do not share it with anyone").problem)


class Repeats(SimpleTestCase):
    today = D(2026, 12, 24)

    def rows(self, merchant, category, amount, days):
        return [Obj(date=d, amount=amount, merchant=merchant, category=category) for d in days]

    def test_monthly_bill(self):
        r = recurring.detect(self.rows("Netflix", "subscriptions", -199_00, [D(2026, m, 17) for m in (10, 11, 12)]), self.today)
        self.assertEqual((r[0].kind, r[0].cadence, r[0].next_date), ("subscription", "monthly", D(2027, 1, 17)))

    def test_stopped_things_are_ignored(self):
        self.assertEqual(recurring.detect(self.rows("Netflix", "subscriptions", -199_00, [D(2026, m, 17) for m in (6, 7, 8)]), self.today), [])

    def test_weekly_cricket_is_not_a_bill(self):
        self.assertEqual(recurring.detect(self.rows("Turf", "hobbies", -300_00, [self.today - timedelta(days=7 * i) for i in range(8)]), self.today), [])

    def test_month_end_keeps_its_day(self):
        self.assertEqual(recurring.occurrences(D(2027, 1, 31), "monthly", D(2027, 1, 1), D(2027, 4, 1), 31), [D(2027, 1, 31), D(2027, 2, 28), D(2027, 3, 31)])


    def test_31st_survives_february(self):
        d, seen = D(2027, 1, 31), []
        for _ in range(3):
            d = recurring.step(d, "monthly", 31)
            seen.append(d.day)
        self.assertEqual(seen, [28, 31, 30])
        self.assertEqual(recurring.step(D(2027, 3, 31), "monthly", 31, back=True), D(2027, 2, 28))


class Leaks(SimpleTestCase):
    def sub(self, i, name, monthly, **kw):
        return Obj(**{**dict(id=i, name=name, monthly=monthly, first_monthly=monthly, times=6, protected=False, still_charging=False), **kw})

    def test_duplicate_protects_what_you_love(self):
        subs = [self.sub(1, "JioHotstar", 299_00), self.sub(2, "SonyLIV", 199_00)]
        fan = leaks.find(subs, 0, 0, str, {"cricket"})
        self.assertEqual((fan[0].kind, fan[0].recurring_id), ("double", 2))
        self.assertEqual(leaks.find(subs, 0, 0, str)[0].recurring_id, 1)

    def test_price_rise_and_zombie(self):
        kinds = {l.recurring_id: l.kind for l in leaks.find([self.sub(1, "Netflix", 649_00, first_monthly=499_00), self.sub(2, "Spotify", 119_00, still_charging=True)], 0, 0, str)}
        self.assertEqual(kinds, {1: "price", 2: "zombie"})


class WhatIf(SimpleTestCase):
    args = dict(today=D(2026, 12, 20), until=D(2027, 1, 1), free=12_000_00, dues=[], pace=500_00, spent_today=0, daily_income=0, usual_income=0)

    def test_answers(self):
        ask = lambda amount: whatif.afford(self.args, amount, D(2026, 12, 21), 4_000_00, 44_000_00)
        self.assertEqual(ask(500_00).answer, "yes")
        self.assertEqual(ask(5_500_00).answer, "careful")
        v = ask(9_000_00)
        self.assertEqual((v.answer, v.months_to_save, v.work_days), ("not_yet", 3, 4.5))

    def test_runway_and_shock(self):
        self.assertEqual(whatif.no_income(90_000_00, 30_000_00, 45_000_00).days_lean, 90)
        s = whatif.surprise_bill(20_000_00, 5_000_00, 10_000_00, 2_000_00)
        self.assertEqual((s.from_cushion, s.from_savings, s.from_everyday, s.gap), (5_000_00, 10_000_00, 2_000_00, 3_000_00))


class Statements(SimpleTestCase):
    today = D(2026, 12, 24)

    def read(self, rows, **kw):
        return read_table(rows, "INR", today=self.today, **kw)

    def test_debit_credit_columns(self):
        s = self.read([["junk"], ["Date", "Narration", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"], ["01/12/26", "SALARY", "", "45,000.00", "46,000.00"], ["", "ACME", "", "", ""], ["13/12/26", "RENT", "12,000.00", "", "34,000.00"]])
        self.assertEqual([(r.day, r.amount) for r in s.rows], [(D(2026, 12, 1), 45000_00), (D(2026, 12, 13), -12000_00)])
        self.assertEqual((s.rows[0].description, s.closing), ("SALARY ACME", 34000_00))

    def test_american_dates_worked_out_from_the_data(self):
        s = self.read([["Date", "Description", "Amount"], ["12/03/2026", "A", "-5"], ["12/22/2026", "B", "-6"]])
        self.assertEqual(s.rows[0].day, D(2026, 12, 3))

    def test_newest_first_and_balance_gives_direction(self):
        s = self.read([["Date", "Details", "Amount", "Balance"], ["2026-12-05", "Shop", "100", "850"], ["2026-12-04", "Refund", "50", "950"], ["2026-12-03", "Shop", "100", "900"], ["2026-12-02", "Pay", "1000", "1000"]])
        self.assertEqual([r.amount for r in s.rows][1:], [-100_00, 50_00, -100_00])
        self.assertEqual(s.closing, 850_00)

    def test_card_statement_marks_only_payments(self):
        s = self.read([["Date", "Details", "Amount"], ["01/12/26", "AMAZON", "1,000.00"], ["05/12/26", "PAYMENT RECEIVED", "3,000.00 CR"]])
        self.assertEqual([r.amount for r in s.rows], [-1000_00, 3000_00])

    def test_one_day_newest_first(self):
        s = self.read([["Date", "Details", "Debit", "Credit", "Balance"], ["01/12/26", "B", "100", "", "800"], ["01/12/26", "A", "100", "", "900"]])
        self.assertEqual(s.closing, 800_00)

    def test_no_table(self):
        with self.assertRaises(CantRead):
            self.read([["hello"], ["world"]])
