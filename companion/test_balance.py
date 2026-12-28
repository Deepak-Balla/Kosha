"""The balance card, the little window, and alerts on a phone."""
import json
from datetime import timedelta
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import ec
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ledger.services import record
from ledger.tests import person

from . import alerts, balance, chat, devices, moves, push, tasks
from .snapshot import Snapshot


class Money(TestCase):
    def setUp(self):
        cache.clear()
        self.u = person()
        self.u.onboarded_at = timezone.now()
        self.u.save()
        self.a = self.u.accounts.get()
        self.a.set_balance(10_000_00)
        self.client.force_login(self.u)

    def bal(self):
        return self.u.accounts.get(pk=self.a.pk).balance


class Balance(Money):
    def test_everywhere_says_the_same(self):
        self.u.accounts.create(name="Nest egg", kind="savings", opening=5_000_00)
        for page in ("/", "/plan/", "/widget/", "/api/live/", "/api/live/?part=purse"):
            self.assertContains(self.client.get(page), "₹10,000", msg_prefix=page)
        self.assertContains(self.client.get("/api/live/"), "₹5,000")

    def test_yes_still_right(self):
        self.u.accounts.update(checked_at=timezone.now() - timedelta(days=20))
        self.assertContains(self.client.get("/"), "20 days ago")
        self.client.post(reverse("check_balance", args=[self.a.pk]), {"do": "same"})
        self.assertContains(self.client.get("/"), "Checked today")
        self.assertEqual(self.bal(), 10_000_00)

    def test_fixing_it(self):
        url = reverse("check_balance", args=[self.a.pk])
        self.client.post(url, {"balance": "9,360"})
        self.assertEqual((self.bal(), self.u.transactions.count()), (9_360_00, 0))
        self.client.post(url, {"balance": "9,000", "log": "1"})
        t = self.u.transactions.get()
        self.assertEqual((self.bal(), t.amount, t.merchant, t.date), (9_000_00, -360_00, "Forgotten Small Things", self.u.today() - timedelta(days=1)))      # today's safe amount isn't used up
        self.client.post(url, {"balance": "9,500", "log": "1"})          # more, not less: nothing was forgotten
        self.assertEqual((self.bal(), self.u.transactions.count()), (9_500_00, 1))
        self.client.post(url, {"balance": "lots"})
        self.assertEqual(self.bal(), 9_500_00)

    def test_only_your_own(self):
        other = person("other@example.com")
        self.assertEqual(self.client.post(reverse("check_balance", args=[other.accounts.get().pk]), {"balance": "1"}).status_code, 404)

    def test_the_line_ends_at_todays_balance(self):
        today = self.u.today()
        for days, amount in ((9, -500_00), (3, -200_00), (0, -100_00)):
            record(self.u, self.a, today - timedelta(days=days), amount, "chai")
        s = Snapshot(self.u)
        days = dict(s.balance_days(30))
        self.assertEqual(len(days), 10)
        self.assertEqual((days[today], days[today - timedelta(days=1)], days[today - timedelta(days=4)]), (s.everyday, s.everyday + 100_00, s.everyday + 300_00))
        self.assertEqual(balance.picture(s)["change"], -300_00)

    def test_renaming_isnt_checking(self):
        self.u.accounts.update(checked_at=timezone.now() - timedelta(days=20))
        self.client.post(reverse("change_account", args=[self.a.pk]), {"name": "My bank", "kind": "everyday", "balance": "10000"})
        self.assertLess(self.u.accounts.get().checked_at, timezone.now() - timedelta(days=19))

    def test_a_reminder_when_its_old(self):
        self.u.accounts.update(checked_at=timezone.now() - timedelta(days=15))
        alerts.check(Snapshot(self.u))
        alerts.check(Snapshot(self.u))
        self.assertEqual(self.u.alerts.filter(key__startswith="balance:").count(), 1)

    def test_adding_from_the_window(self):
        ask = lambda text: self.client.post(reverse("quick_add"), {"text": text}, headers={"accept": "application/json"})
        self.assertIn("250", ask("250 chai").json()["text"])
        self.assertEqual(self.bal(), 9_750_00)
        self.assertEqual(ask("hello").status_code, 400)

    def test_needs_a_sign_in(self):
        self.client.logout()
        for page in ("/widget/", "/api/live/"):
            self.assertEqual(self.client.get(page).status_code, 302)


class SetAside(Money):
    """Money in the cushion comes off the balance on every page. What the bank itself shows is never touched."""
    def setUp(self):
        super().setUp()
        self.nest = self.u.accounts.create(name="Nest egg", kind="savings", opening=5_000_00)

    def aside(self, rupees, source):
        return self.client.post(reverse("cushion"), {"do": "add", "amount": str(rupees), "source": source}, follow=True)

    def three(self, account):
        a = next(a for a in balance.accounts(self.u) if a.id == account.id)
        return a.balance, a.aside, a.free

    def test_every_page_takes_it_off(self):
        self.aside(3000, self.a.id)
        self.assertEqual(self.three(self.a), (10_000_00, 3_000_00, 7_000_00))
        for page in ("/", "/plan/", "/widget/", "/api/live/", "/api/live/?part=purse", "/money/", "/money/accounts/", "/plan/cushion/"):
            self.assertContains(self.client.get(page), "₹7,000", msg_prefix=page)
        for page in ("/", "/widget/", "/api/live/?part=purse", "/money/accounts/"):
            self.assertContains(self.client.get(page), "₹3,000", msg_prefix=page)               # and it's kept track of
        self.assertIn("₹7,000 free in everyday accounts and ₹5,000 in savings. Another ₹3,000 of everyday money is set aside, so your bank shows ₹15,000", chat.built_in(Snapshot(self.u), "what is my balance"))

    def test_thirty_thousand_with_twenty_set_aside(self):
        """ICICI shows 10,000, the cushion is an account of its own with 20,000, and savings aren't touched."""
        self.a.name = "ICICI"
        self.a.save()
        self.a.set_balance(30_000_00)
        self.aside(20_000, self.a.id)
        t = balance.purse(self.u)
        self.assertEqual({a.name: a.net for a in t["accounts"]}, {"ICICI": 10_000_00, "Nest egg": 5_000_00})
        self.assertEqual((t["free"], t["cushion"], t["cushion_in"], t["savings"]), (10_000_00, 20_000_00, "ICICI", 5_000_00))
        for page in ("/money/accounts/", "/"):
            r = self.client.get(page)
            for text in ("<b>Cushion</b>", "Kept in ICICI", "₹10,000", "₹20,000", "₹5,000"):
                self.assertContains(r, text, msg_prefix=page)
        self.client.post(reverse("cushion"), {"do": "take", "amount": "20000"})
        self.assertNotContains(self.client.get("/money/accounts/"), "<b>Cushion</b>")        # it's only there while there's money in it

    def test_savings_are_left_alone(self):
        self.assertContains(self.aside(100, self.nest.id), "Savings are left alone")
        self.assertEqual(self.three(self.nest), (5_000_00, 0, 5_000_00))
        self.assertNotContains(self.client.get(reverse("cushion")), f'<option value="{self.nest.id}"')
        jar = self.u.jars.create(name="Trip", target=9_000_00)
        self.client.post(reverse("change_goal", args=[jar.id]), {"do": "add", "amount": "2000", "source": self.nest.id})       # a goal can be kept there...
        t = balance.purse(self.u)
        self.assertEqual((t["goals"], t["off_goals"], t["savings"], t["free"]), (2_000_00, 0, 5_000_00, 10_000_00))       # ...without changing any balance
        self.assertContains(self.client.get("/money/accounts/"), "Part of your savings")     # said out loud, so nobody counts it twice
        self.client.post(reverse("change_goal", args=[jar.id]), {"do": "add", "amount": "300", "source": self.a.id})
        self.assertContains(self.client.get("/money/accounts/"), "of it is part of your savings")

    def test_an_older_cushion_in_savings_can_come_out_of_everyday_money(self):
        moves.add_to_jar(moves.ensure_cushion(self.u, 1), self.nest, 4_000_00, self.u.today())
        self.assertEqual((balance.purse(self.u)["free"], balance.purse(self.u)["savings"]), (10_000_00, 5_000_00))
        for page in ("/plan/cushion/", "/money/accounts/", "/"):
            self.assertContains(self.client.get(page), "Take it from my everyday money instead", msg_prefix=page)
        self.a.set_balance(3_000_00)
        self.assertContains(self.client.post(reverse("cushion"), {"do": "switch"}, follow=True), "that much free")
        self.assertEqual(self.three(self.nest)[1], 4_000_00)                                 # nothing half done
        self.a.set_balance(10_000_00)
        r = self.client.post(reverse("cushion"), {"do": "switch"}, follow=True)
        self.assertContains(r, "left alone")
        self.assertNotContains(r, "Take it from my everyday money instead")
        self.assertEqual((self.three(self.a), self.three(self.nest)), ((10_000_00, 4_000_00, 6_000_00), (5_000_00, 0, 5_000_00)))
        self.assertEqual(Snapshot(self.u).cushion_saved, 4_000_00)

    def test_back_to_the_page_it_was_done_on(self):
        self.assertRedirects(self.client.post(reverse("cushion"), {"do": "add", "amount": "10", "next": "/money/accounts/"}), "/money/accounts/")
        self.assertRedirects(self.client.post(reverse("cushion"), {"do": "add", "amount": "10", "next": "https://evil.example/"}), "/plan/cushion/")

    def test_no_accounts_no_widget_button(self):
        self.u.accounts.all().delete()
        self.assertNotContains(self.client.get("/"), "my-balance")

    def test_the_widget_opens_on_the_page(self):
        for page in ("/", "/plan/", "/money/"):
            r = self.client.get(page)
            self.assertContains(r, 'data-pop="my-balance"', msg_prefix=page)
            self.assertContains(r, 'id="my-balance"', count=1, msg_prefix=page)
            self.assertNotContains(r, "data-popout", msg_prefix=page)

    def test_the_pop_up_says_what_changed(self):
        r = self.aside(3000, self.a.id)
        self.assertContains(r, "data-news")
        news = str(list(r.context["messages"])[0]).split("\n")
        self.assertEqual(news[0], "₹3,000 set aside in My cushion.")
        self.assertCountEqual(news[1:], [f"{self.a.name}\t₹10,000\t₹7,000", "My cushion\t₹0\t₹3,000"])

    def test_taking_it_out_gives_it_back(self):
        self.aside(3000, self.a.id)
        self.client.post(reverse("cushion"), {"do": "take", "amount": "1000"})
        self.assertEqual(self.three(self.a), (10_000_00, 2_000_00, 8_000_00))
        r = self.client.post(reverse("cushion"), {"do": "take", "amount": "99999"}, follow=True)   # never more than is there
        self.assertContains(r, "₹2,000</span> taken out")
        self.assertEqual(self.three(self.a), (10_000_00, 0, 10_000_00))

    def test_checking_with_the_bank_uses_the_banks_number(self):
        self.aside(3000, self.a.id)
        self.assertContains(self.client.get("/"), 'Does it say <span class="amt">₹10,000</span>')
        self.client.post(reverse("check_balance", args=[self.a.pk]), {"balance": "9,500"})
        self.assertEqual(self.three(self.a), (9_500_00, 3_000_00, 6_500_00))
        page = self.client.get(reverse("accounts"))
        self.assertEqual(next(a for a in page.context["s"].accounts if a.id == self.a.id).form.initial["balance"], 9_500_00)

    def test_only_what_that_account_has_free(self):
        self.u.accounts.create(name="Cash", kind="cash", opening=8_000_00)
        self.assertContains(self.aside(12_000, self.a.id), "only have")
        self.assertEqual(self.three(self.a)[1], 0)
        self.aside(12_000, "everyday")                    # spread over both, so neither goes below zero
        self.assertEqual([a.free for a in balance.accounts(self.u) if a.spendable], [0, 6_000_00])

    def test_somebody_elses_account(self):
        other = person("other@example.com").accounts.get()
        self.aside(100, other.id)
        self.assertFalse(other.jar_entries.exists())

    def test_the_line_leaves_out_what_was_set_aside_then(self):
        today = self.u.today()
        record(self.u, self.a, today - timedelta(days=12), -100_00, "chai")
        jar = moves.ensure_cushion(self.u, 1)
        moves.add_to_jar(jar, self.a, 1_000_00, today - timedelta(days=2))
        moves.add_to_jar(jar, self.nest, 500_00, today - timedelta(days=1))      # savings aren't on this line
        s = Snapshot(self.u)
        p = balance.picture(s)
        days = dict(p["days"])
        self.assertEqual((days[today], days[today - timedelta(days=2)], days[today - timedelta(days=3)]), (s.free, s.free, s.everyday))
        self.assertEqual(p["change"], -1_000_00)

    def test_history_keeps_a_running_total(self):
        self.aside(3000, self.a.id)
        self.aside(500, self.a.id)
        self.client.post(reverse("cushion"), {"do": "take", "amount": "1000"})
        self.assertEqual([e.after for e in self.client.get(reverse("cushion")).context["entries"]], [2_500_00, 3_500_00, 3_000_00])

    def test_a_mistake_comes_back_as_words(self):
        r = self.aside("lots", self.a.id)
        self.assertContains(r, "toast bad")
        self.assertNotContains(r, "data-news")


class Alerts(Money):
    def setUp(self):
        super().setUp()
        self.browser = ec.generate_private_key(ec.SECP256R1())
        self.secret = b"s" * 16
        self.sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": push.b64u(push._point(self.browser.public_key())), "auth": push.b64u(self.secret)}}
        self.settings_on = override_settings(VAPID_PRIVATE_KEY=push.new_keys()[0])
        self.settings_on.enable()
        self.addCleanup(self.settings_on.disable)
        self.posts = []
        p = patch.object(push, "_post", lambda url, data, headers, timeout=10: self.posts.append(data) or self.status)
        p.start()
        self.addCleanup(p.stop)
        self.status = 201

    def on(self, **changes):
        return self.client.post(reverse("push_subscribe"), json.dumps({**self.sub, **changes}), content_type="application/json")

    def last(self):
        return json.loads(push.decrypt(self.posts[-1], self.browser, self.secret))

    def test_turning_on_sends_one(self):
        self.assertEqual(self.on().json(), {"ok": True, "sent": True})
        self.assertEqual(self.last()["title"], "Alerts are on")
        self.client.post(reverse("push_unsubscribe"), json.dumps({"endpoint": self.sub["endpoint"]}), content_type="application/json")
        self.assertFalse(self.u.devices.exists())

    def test_only_real_push_services(self):
        for url in ("https://evil.example/x", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.example/", "http://db:5432/", "https://fcm.googleapis.com:8443/", "https://fcm.googleapis.com/a b", "https://fcm.googleapis.com/a\r\nX: y"):
            self.assertEqual(self.on(endpoint=url).status_code, 400, url)
        for bad in ({"keys": None}, {"keys": {"p256dh": "x", "auth": "y"}}, {"keys": {"p256dh": "é" * 88, "auth": "y"}}):
            self.assertEqual(self.on(**bad).status_code, 400, bad)
        self.assertFalse(self.posts)

    def test_morning_news_once_and_without_amounts(self):
        self.u.alerts.create(key="old", tone="warn", title="Old news")
        self.on()
        self.u.alerts.create(key="short:1", tone="warn", title="Rent needs ₹12,000 tomorrow", body="You're at ₹3,400.50.", link="/money/regular/")
        self.u.alerts.create(key="story:1", tone="info", title="Last month's story")
        self.assertEqual(devices.tell(self.u), 1)
        self.assertEqual(self.last(), {"title": "Rent needs ••• tomorrow", "body": "You're at •••.", "url": "/money/regular/", "tag": "kosha-morning"})
        self.assertEqual(devices.tell(self.u), 0)

    def test_a_gone_browser_is_forgotten(self):
        self.on()
        self.status = 410
        self.u.alerts.create(key="x", tone="warn", title="x")
        devices.tell(self.u)
        self.assertFalse(self.u.devices.exists())

    def test_alerts_end_with_the_sign_in(self):
        self.on()
        self.assertContains(self.client.get(reverse("you")), "data-on")
        self.client.post(reverse("logout"))
        self.assertFalse(self.u.devices.exists())

    def test_signing_out_other_devices_keeps_only_this_one(self):
        self.u.devices.create(endpoint="https://fcm.googleapis.com/lost-phone", p256dh="x", auth="y")
        self.on()
        self.client.post(reverse("sign_out_others"))
        self.assertEqual(self.u.devices.get().endpoint, self.sub["endpoint"])

    def test_a_new_password_silences_a_lost_phone(self):
        self.u.set_password("pass-word-9")
        self.u.save()
        self.client.force_login(self.u)
        self.u.devices.create(endpoint="https://fcm.googleapis.com/lost-phone", p256dh="x", auth="y")
        self.on()
        self.client.post(reverse("password_change"), {"old_password": "pass-word-9", "new_password1": "chai-and-samosa", "new_password2": "chai-and-samosa"})
        self.assertEqual(self.u.devices.get().endpoint, self.sub["endpoint"])
        self.assertEqual(self.client.get(reverse("you")).status_code, 200)

    def test_the_next_person_here_doesnt_get_them(self):
        self.on()
        del self.client.cookies["kosha_session"]            # the first person's session simply ran out
        b = person("b@example.com")
        self.client.post(reverse("login"), {"email": b.email, "password": "pass-word-9"})
        self.assertFalse(self.u.devices.exists())
        b.onboarded_at = timezone.now()
        b.save()
        self.assertNotContains(self.client.get(reverse("you")), "data-on")

    def test_proving_an_email_silences_whoever_made_the_account(self):
        self.on()
        self.u.prove_email()
        self.assertFalse(self.u.devices.exists())

    def test_the_morning_check_does_it(self):
        self.on()
        self.u.alerts.create(key="x", tone="warn", title="Something")
        tasks.look_after(self.u.id)
        self.assertGreaterEqual(len(self.posts), 2)
