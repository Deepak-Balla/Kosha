import io
import json
import zipfile
from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .models import User

HELLO = {"name": "Meera Rao", "country": "IN", "timezone": "Asia/Kolkata", "pay_rhythm": "monthly", "payday_day": "1", "pay_amount": "45,000", "balance": "12000", "savings": "38000",
         "rent": "9000", "rent_day": "5", "weekly_spend": "3500", "loves": ["food", "sport"], "dont_mind": ["shopping"], "goal_name": "Bike", "goal_amount": "60000"}
PAGES = ["home", "activity", "add_statement", "regular", "accounts", "plan", "cushion", "debts", "leaks", "goals", "calendar", "what_if", "ask", "story", "notices", "you", "taste"]


class Arriving(TestCase):
    def setUp(self):
        cache.clear()

    def join(self, **changes):
        self.client.post(reverse("signup"), {"email": "Meera@Example.com", "password": "chai-and-samosa", "agree": "1"})
        return self.client.post(reverse("hello"), {**HELLO, **changes})

    def test_from_signup_to_home(self):
        self.assertRedirects(self.join(), "/")
        u = User.objects.get()
        self.assertEqual((u.email, u.pay_amount, u.accounts.count(), u.recurring.get().amount), ("meera@example.com", 45000_00, 2, -9000_00))
        self.assertEqual(dict(u.tastes.values_list("category", "feeling")), {"eating_out": "joy", "hobbies": "joy", "shopping": "indifferent"})
        self.assertContains(self.client.get("/"), "Safe to spend today")

    def test_every_page_for_every_kind_of_person(self):
        kinds = [{}, {"country": "US", "pay_rhythm": "fortnightly", "payday_anchor": "2027-01-08"}, {"country": "GB", "pay_rhythm": "irregular", "savings": "", "rent": "", "weekly_spend": "", "goal_name": "", "loves": []},
                 {"country": "XX", "currency": "JPY", "pay_rhythm": "semimonthly"}, {"balance": "0", "savings": ""}, {"balance": "-2500", "pay_rhythm": "weekly", "payday_anchor": "2026-12-25"}]
        for changes in kinds:
            User.objects.all().delete()
            self.client.logout()
            self.assertEqual(self.join(**changes).status_code, 302, changes)
            for name in PAGES:
                self.assertEqual(self.client.get(reverse(name)).status_code, 200, (name, changes))
            for q in ("tab=buy&amount=100", "tab=buy&amount=99999999&when=2027-06-01", "tab=job", "tab=cut&percent=50", "tab=bill&amount=500", "tab=buy&amount=abc", "tab=buy&amount=5&when=nope"):
                self.assertEqual(self.client.get(reverse("what_if") + "?" + q).status_code, 200, (q, changes))

    def test_bad_answers_are_explained(self):
        r = self.join(pay_amount="lots", pay_rhythm="weekly")
        self.assertContains(r, "Please type an amount")
        self.assertContains(r, "Pick your next payday")

    def test_must_finish_hello_first(self):
        self.client.post(reverse("signup"), {"email": "m@example.com", "password": "chai-and-samosa", "agree": "1"})
        self.assertRedirects(self.client.get(reverse("plan")), reverse("hello"))

    def test_money_pages_need_a_sign_in(self):
        for name in PAGES[1:]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)

    def test_guessing_passwords_is_slowed(self):
        codes = [self.client.post(reverse("login"), {"email": "x@example.com", "password": "no"}).status_code for _ in range(14)]
        self.assertEqual((codes[0], codes[-1]), (200, 429))

    def test_password_reset_email(self):
        User.objects.create_user("m@example.com", "chai-and-samosa")
        self.client.post(reverse("password_reset"), {"email": "m@example.com"})
        self.assertIn("/password/new/", mail.outbox[0].body)


class Demo(TestCase):
    def setUp(self):
        cache.clear()

    def test_ravi_is_always_three_thousand_short(self):
        self.client.post(reverse("try_demo"))
        page = self.client.get("/")
        self.assertContains(page, "₹3,000")
        self.assertContains(page, "runs out")
        for name in PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_ravi_works_on_any_day(self):
        from unittest.mock import patch

        from companion import moves
        from companion.snapshot import Snapshot

        from .demo import build_ravi
        first = User(timezone="Asia/Kolkata").today().replace(day=1)
        next_month = (first + timedelta(days=31)).replace(day=1)
        # the last days of a month are the hard ones: payday on the 1st is too close for money to run out on the way
        for day in [first, first.replace(day=2), first.replace(day=11), first.replace(day=20)] + [next_month - timedelta(days=i) for i in range(8, 0, -1)]:
            with patch.object(User, "today", lambda self, day=day: day):
                u = User.objects.create_user(f"r{day}@example.com", None)
                build_ravi(u)
                s = Snapshot(u)
                self.assertEqual((s.forecast.status, s.forecast.short_by), ("short", 3000_00), day)
                self.assertGreater(s.forecast.short_on, day)          # not out of money already
                self.assertGreater(s.everyday, 0, day)
                self.assertTrue(moves.candidates(s), day)


class Leaving(TestCase):
    def setUp(self):
        cache.clear()
        from ledger.services import record
        from ledger.tests import person
        self.user = person()
        record(self.user, self.user.accounts.get(), self.user.today(), -100, "=HYPERLINK(evil)")
        self.client.force_login(self.user)

    def test_export_has_everything_and_no_live_formulas(self):
        z = zipfile.ZipFile(io.BytesIO(self.client.get(reverse("download")).content))
        self.assertIn("'=HYPERLINK", z.read("payments.csv").decode("utf-8-sig"))
        self.assertEqual(len(json.loads(z.read("everything.json"))["transactions"]), 1)

    def test_delete_needs_the_password(self):
        self.client.post(reverse("delete_me"), {"password": "wrong"})
        self.assertTrue(User.objects.exists())
        self.client.post(reverse("delete_me"), {"password": "pass-word-9"})
        self.assertFalse(User.objects.exists())
