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

from . import alerts, balance, devices, push, tasks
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
