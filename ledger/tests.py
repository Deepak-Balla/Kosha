from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from people.models import User

from . import services
from .models import Account, Transaction

ROOT = Path(__file__).resolve().parent.parent


def person(email="a@example.com", **kw):
    user = User.objects.create_user(email, "pass-word-9", name="Asha", pay_amount=52_000_00, onboarded_at=timezone.now(), **kw)
    Account.objects.create(user=user, name="Bank", kind="everyday", opening=10_000_00)
    return user


class Upload(TestCase):
    def setUp(self):
        # The sample statement ends on 19 December 2026. Weeks later its subscriptions rightly count as stopped, so stay near that day.
        clock = patch.object(User, "today", return_value=date(2026, 12, 20))
        clock.start()
        self.addCleanup(clock.stop)
        self.user = person()
        self.client.force_login(self.user)
        self.account = self.user.accounts.get()

    def send(self, name, password=""):
        folder = ROOT / ("ledger/testfiles" if name == "locked.pdf" else "samples")
        return self.client.post(reverse("add_statement"), {"file": SimpleUploadedFile(name, (folder / name).read_bytes()), "account": self.account.id, "password": password})

    def test_csv_excel_and_pdf_agree(self):
        seen = set()
        for name in ("statement-example.csv", "statement-example.xlsx", "statement-example.pdf"):
            self.assertEqual(self.send(name).status_code, 302, name)
            up = self.user.uploads.get(confirmed=False)
            seen.add((len(up.rows), sum(r["a"] for r in up.rows), up.closing))
        self.assertEqual(len(seen), 1, seen)

    def test_whole_journey_and_no_double_counting(self):
        self.send("statement-example.csv")
        up = self.user.uploads.get()
        n = len(up.rows)
        page = self.client.get(reverse("check_statement", args=[up.id]))
        self.assertContains(page, "Does this look right?")
        self.client.post(reverse("check_statement", args=[up.id]), {"keep": range(n), "balance": "12,345.50"})
        self.assertEqual(self.user.transactions.count(), n)
        self.assertEqual(Account.objects.get(id=self.account.id).balance, 12_345_50)
        names = set(self.user.recurring.values_list("name", flat=True))
        self.assertTrue({"Netflix", "JioHotstar", "Spotify"} <= names, names)
        # the same file again: everything recognised as already here
        self.send("statement-example.xlsx")
        again = self.user.uploads.get(confirmed=False)
        self.assertEqual({r["s"] for r in again.rows}, {"have"})
        # and undo puts things back
        self.client.post(reverse("undo_statement", args=[up.id]))
        self.assertEqual(self.user.transactions.count(), 0)
        self.assertEqual(Account.objects.get(id=self.account.id).balance, 10_000_00)

    def test_typed_payment_is_spotted(self):
        services.record(self.user, self.account, self.user.today().replace(year=2026, month=11, day=11), -649_00, "netflix")
        self.send("statement-example.csv")
        rows = self.user.uploads.get().rows
        self.assertEqual([r["s"] for r in rows if r["m"] == "Netflix" and r["d"] == "2026-11-11"], ["maybe"])

    def test_locked_pdf(self):
        self.assertContains(self.send("locked.pdf"), "needs its password")
        self.assertEqual(self.send("locked.pdf", "1990").status_code, 302)

    def test_rubbish_is_refused_kindly(self):
        for name, data in (("x.exe", b"MZ\x00\x01"), ("x.csv", b"hello,world\n1,2"), ("x.xlsx", b"PK\x03\x04broken"), ("x.pdf", b"%PDF-1.4 broken"), ("x.csv", b""), ("x.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1bad")):
            r = self.client.post(reverse("add_statement"), {"file": SimpleUploadedFile(name, data), "account": self.account.id})
            self.assertEqual(r.status_code, 200, name)
            self.assertContains(r, "note warn")


class Everyday(TestCase):
    def setUp(self):
        self.user, self.other = person(), person("b@example.com")
        self.client.force_login(self.user)

    def test_quick_add_changes_the_balance(self):
        self.client.post(reverse("quick_add"), {"text": "250 chai"})
        t = self.user.transactions.get()
        self.assertEqual((t.amount, t.category), (-250_00, "eating_out"))
        self.assertEqual(self.user.accounts.get().balance, 9_750_00)

    def test_correcting_teaches(self):
        a = self.user.accounts.get()
        first = services.record(self.user, a, self.user.today(), -100, "ZORBLAX 1")
        services.record(self.user, a, self.user.today() - timedelta(days=3), -100, "ZORBLAX 2")
        self.client.post(reverse("change_payment", args=[first.id]), {"category": "hobbies"})
        self.assertEqual(set(self.user.transactions.values_list("category", flat=True)), {"hobbies"})
        self.assertEqual(services.record(self.user, a, self.user.today(), -5, "ZORBLAX 3").category, "hobbies")

    def test_people_cannot_touch_each_other(self):
        theirs = services.record(self.other, self.other.accounts.get(), self.other.today(), -100, "secret shop")
        r = self.other.recurring.create(name="Rent", amount=-100, next_date=self.other.today())
        up = self.other.uploads.create(account=self.other.accounts.get(), filename="x", confirmed=True)
        draft = self.other.uploads.create(account=self.other.accounts.get(), filename="y")
        for name, pk in (("change_payment", theirs.id), ("change_regular", r.id), ("undo_statement", up.id), ("change_account", self.other.accounts.get().id), ("check_statement", draft.id)):
            self.assertEqual(self.client.post(reverse(name, args=[pk]), {"do": "delete"}).status_code, 404, name)
        self.client.post(reverse("add_payment"), {"amount": "5", "way": "out", "description": "x", "day": self.user.today(), "account": self.other.accounts.get().id})
        self.assertEqual(Transaction.objects.filter(account__user=self.other).count(), 1)
        self.assertNotContains(self.client.get(reverse("activity"), {"q": "secret"}), "Secret Shop")

    def test_back_link_cannot_leave_the_site(self):
        r = self.client.post(reverse("quick_add"), {"text": "10 tea", "next": "https://evil.example/"})
        self.assertEqual(r["Location"], "/")

    def test_cancelled_sub_that_charges_again(self):
        a, today = self.user.accounts.get(), self.user.today()
        for i in (90, 60, 30):
            services.record(self.user, a, today - timedelta(days=i), -199_00, "NETFLIX")
        services.refresh_recurring(self.user)
        r = self.user.recurring.get()
        self.client.post(reverse("change_regular", args=[r.id]), {"do": "cancel"})
        self.user.recurring.update(cancelled_on=today - timedelta(days=5))
        services.record(self.user, a, today, -199_00, "NETFLIX")
        services.refresh_recurring(self.user)
        self.assertTrue(self.user.recurring.get().still_charging)


class FoundByTheTester(TestCase):
    """Each of these was a real bug once."""

    def setUp(self):
        self.user = person()
        self.client.force_login(self.user)
        self.account = self.user.accounts.get()

    def bring_in(self, *rows, balance=None, flip=False, closing=None):
        up = self.user.uploads.create(account=Account.objects.get(id=self.account.id), closing=closing, rows=[
            {"d": d, "a": a, "t": t, "m": t, "c": "other", "s": "new", "k": k} for d, a, t, k in rows])
        services.confirm_upload(up, set(range(len(rows))), balance, flip)
        return up

    @property
    def balance(self):
        return Account.objects.get(id=self.account.id).balance

    def test_undoing_the_older_of_two_statements(self):
        a = self.bring_in(("2026-10-01", -1000_00, "A", True))
        b = self.bring_in(("2026-11-01", -3000_00, "B", True))
        services.undo_upload(self.user.uploads.get(id=a.id))
        self.assertEqual(self.balance, 10_000_00)
        services.undo_upload(self.user.uploads.get(id=b.id))
        self.assertEqual(self.balance, 10_000_00)

    def test_undo_keeps_a_later_correction_and_later_payments(self):
        a = self.bring_in(("2026-10-01", -1000_00, "A", True), balance=12_000_00)
        services.record(self.user, self.account, self.user.today(), -100_00, "chai")
        services.undo_upload(self.user.uploads.get(id=a.id))
        self.assertEqual(self.balance, 9_900_00)
        a = self.bring_in(("2026-10-01", -1000_00, "A", True), balance=12_000_00)
        Account.objects.get(id=self.account.id).set_balance(50_000_00)
        services.undo_upload(self.user.uploads.get(id=a.id))
        self.assertEqual(self.balance, 50_000_00)

    def test_old_statement_does_not_guess_todays_balance(self):
        up = self.user.uploads.create(account=self.account, closing=500_00, rows=[{"d": "2025-01-01", "a": -1, "t": "x", "m": "x", "c": "other", "s": "new"}])
        self.assertIsNone(services.likely_balance(up))
        self.assertContains(self.client.get(reverse("check_statement", args=[up.id])), 'value="10000"')

    def test_flip_leaves_marked_rows_alone(self):
        self.bring_in(("2026-12-01", 1000_00, "AMAZON", False), ("2026-12-05", 3000_00, "PAYMENT RECEIVED", True), flip=True)
        self.assertEqual(sorted(self.user.transactions.values_list("amount", flat=True)), [-1000_00, 3000_00])

    def test_huge_cells_and_amounts_are_refused_kindly(self):
        data = ("Date,Details,Amount\n2026-12-01," + "x" * 140_000 + ",5\n").encode()
        r = self.client.post(reverse("add_statement"), {"file": SimpleUploadedFile("x.csv", data), "account": self.account.id})
        self.assertContains(r, "note warn")
        self.client.post(reverse("quick_add"), {"text": "99999999999999999k x"})
        self.assertFalse(self.user.transactions.exists())

    def test_deleting_a_payment_makes_the_bill_due_again(self):
        due = self.user.today() + timedelta(days=4)
        self.client.post(reverse("regular"), {"name": "Rent", "way": "out", "amount": "9500", "category": "rent", "cadence": "monthly", "next_date": due})
        self.client.post(reverse("quick_add"), {"text": "9500 rent"})
        self.assertGreater(self.user.recurring.get().next_date, due)
        self.client.post(reverse("change_payment", args=[self.user.transactions.get().id]), {"do": "delete"})
        self.assertEqual(self.user.recurring.get().next_date, due)

    def test_not_a_regular_payment_is_remembered(self):
        for i in (60, 30, 1):
            services.record(self.user, self.account, self.user.today() - timedelta(days=i), -199_00, "NETFLIX")
        services.refresh_recurring(self.user)
        self.client.post(reverse("change_regular", args=[self.user.recurring.get().id]), {"do": "delete"})
        self.client.post(reverse("quick_add"), {"text": "20 chai"})
        self.assertEqual(self.client.get(reverse("regular")).context["groups"], [])
