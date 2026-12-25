"""Every way in and out, and the app lock. Nothing here talks to a real service."""
import base64
import json
import re
import time
import uuid
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.sessions.backends.base import UpdateError
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ledger.tests import person

from . import google, security, supabase
from .models import Code, User

SUPA = dict(SUPABASE_URL="https://x.supabase.co", SUPABASE_PUBLISHABLE_KEY="sb_publishable_x", SUPABASE_SECRET_KEY="sb_secret_x")
GOOGLE = dict(GOOGLE_CLIENT_ID="me.apps.googleusercontent.com", GOOGLE_CLIENT_SECRET="hush")
SMS = dict(TWILIO_SID="AC1", TWILIO_TOKEN="t", TWILIO_FROM="+15550001111")
TOKEN = "t" * 40


class Doors(TestCase):
    def setUp(self):
        cache.clear()

    def me(self):
        """Who this browser is signed in as."""
        pk = self.client.session.get("_auth_user_id")
        return User.objects.get(pk=pk) if pk else None

    def just_signed_in(self, seconds_ago=5):
        s = self.client.session
        s["entered"] = int(time.time()) - seconds_ago
        s.save()

    def post(self, name, follow=False, **data):
        return self.client.post(reverse(name), data, follow=follow)


class Passwords(Doors):
    def test_signup_needs_a_yes(self):
        r = self.post("signup", email="a@example.com", password="chai-and-samosa")
        self.assertContains(r, "Please tick the box first")
        self.assertFalse(User.objects.exists())
        page = self.post("signup", follow=True, email="A@Example.com", password="chai-and-samosa", agree="1")
        self.assertEqual(page.redirect_chain[-1][0], reverse("hello"))          # straight to the first questions
        self.assertEqual((self.me().email, self.me().email_verified, bool(self.me().consent_at)), ("a@example.com", False, True))

    def test_sign_in_and_next(self):
        u = person()
        u.onboarded_at = timezone.now()
        u.save()
        self.assertRedirects(self.post("login", email=u.email.upper(), password="pass-word-9", next="/plan/"), "/plan/", fetch_redirect_response=False)
        self.client.logout()
        for evil in ("https://evil.example/", "//evil.example", "javascript:alert(1)", "/\\evil.example"):
            self.assertRedirects(self.post("login", email=u.email, password="pass-word-9", next=evil), "/", fetch_redirect_response=False)
            self.client.logout()

    def test_wrong_password_says_nothing_extra(self):
        person()
        known, unknown = (self.post("login", email=e, password="nope").content.decode() for e in (User.objects.get().email, "nobody@example.com"))
        strip = lambda html: re.sub(r'value="[^"]*"', "", html)
        self.assertEqual(strip(known), strip(unknown))

    def test_admins_come_through_the_same_door(self):
        User.objects.create_superuser("boss@example.com", "chai-and-samosa")
        self.assertRedirects(self.client.get("/admin/login/?next=/admin/people/user/"), "/login/?next=/admin/people/user/")
        self.assertRedirects(self.post("login", email="boss@example.com", password="chai-and-samosa", next="/admin/people/user/"), "/admin/people/user/")
        self.client.force_login(person())
        self.assertRedirects(self.client.get("/admin/login/"), "/", fetch_redirect_response=False)

    def test_reset_link_proves_the_email_and_signs_others_out(self):
        u = User.objects.create_user("m@example.com", "chai-and-samosa", phone="+919999900000")
        other = self.client_class()
        other.force_login(u)
        self.post("password_reset", email="m@example.com")
        link = re.search(r"/password/new/\S+", mail.outbox[0].body)[0]
        page = self.client.get(link, follow=True)
        self.client.post(page.redirect_chain[-1][0], {"new_password1": "new-chai-and-bun", "new_password2": "new-chai-and-bun"})
        u.refresh_from_db()
        self.assertTrue(u.check_password("new-chai-and-bun") and u.email_verified)
        self.assertIsNone(u.phone)          # added before anyone proved the email was theirs
        self.assertEqual(other.get(reverse("hello")).status_code, 302)

    def test_first_password_and_changing_it(self):
        u = User.objects.create_user("g@example.com", None, email_verified=True, onboarded_at=timezone.now())
        self.client.force_login(u)
        self.just_signed_in(seconds_ago=3600)
        self.assertRedirects(self.client.get(reverse("password_change")), reverse("you"), fetch_redirect_response=False)     # not from a page left open
        self.just_signed_in()
        self.post("password_change", new_password1="first-chai-cup", new_password2="first-chai-cup")
        u.refresh_from_db()
        self.assertTrue(u.check_password("first-chai-cup"))
        self.assertEqual(self.me(), u)
        self.post("password_change", old_password="wrong", new_password1="second-chai-cup", new_password2="second-chai-cup")
        u.refresh_from_db()
        self.assertFalse(u.check_password("second-chai-cup"))

    def test_sign_out_other_devices(self):
        u, other = person(), self.client_class()
        u.onboarded_at = timezone.now()
        u.save()
        self.client.force_login(u)
        other.force_login(u)
        self.assertEqual(other.get(reverse("you")).status_code, 200)
        self.post("sign_out_others")
        self.assertEqual((self.client.get(reverse("you")).status_code, other.get(reverse("you")).status_code), (200, 302))

    def test_cookies_dont_clash_with_ballava(self):
        self.post("signup", email="a@example.com", password="chai-and-samosa", agree="1")
        self.assertIn("kosha_session", self.client.cookies)
        self.assertNotIn("sessionid", self.client.cookies)


class EmailCodes(Doors):
    def code(self):
        return re.search(r"\d{6}", mail.outbox[-1].subject)[0]

    def test_a_new_address_agrees_first(self):
        self.assertRedirects(self.post("email_code", email="New@example.com"), reverse("check_code"))
        self.assertRedirects(self.post("check_code", code=self.code()), reverse("agree"))
        self.assertFalse(User.objects.exists())
        self.assertContains(self.post("agree"), "Please tick the box first")
        self.post("agree", agree="1")
        self.assertEqual((self.me().email, self.me().email_verified, self.me().has_usable_password()), ("new@example.com", True, False))

    def test_wrong_codes_run_out(self):
        self.post("email_code", email="a@example.com")
        right = self.code()
        wrong = "111111" if right != "111111" else "222222"
        for _ in range(5):
            self.assertContains(self.post("check_code", code=wrong), "isn&#x27;t right")
        self.assertContains(self.post("check_code", code=right), "Too many wrong tries")
        self.assertFalse(Code.objects.exists())

    def test_codes_expire_and_work_once(self):
        self.post("email_code", email="a@example.com")
        Code.objects.update(expires_at=timezone.now() - timezone.timedelta(seconds=1))
        self.assertContains(self.post("check_code", code=self.code()), "expired")
        security.send_email_code("b@example.com", "9.9.9.9")
        security.check_code("b@example.com", self.code())
        with self.assertRaises(security.Problem):
            security.check_code("b@example.com", self.code())

    def test_not_too_many_emails(self):
        for _ in range(8):
            r = self.post("email_code", email="a@example.com")
        self.assertContains(r, "lot of codes")
        self.assertEqual(len(mail.outbox), 5)

    def test_someone_elses_account_on_my_address(self):
        """An attacker signs up with my email and their password. When I prove the address is mine, they're out."""
        attacker = self.client_class()
        attacker.post(reverse("signup"), {"email": "me@example.com", "password": "attackers-pass-1", "agree": "1"})
        self.post("email_code", email="me@example.com")
        self.post("check_code", code=self.code())
        u = self.me()
        self.assertEqual(u.email, "me@example.com")
        self.assertFalse(u.has_usable_password())
        self.assertRedirects(attacker.get(reverse("hello")), "/login/?next=/hello/")

    def test_a_proven_person_keeps_their_password(self):
        u = User.objects.create_user("me@example.com", "chai-and-samosa", email_verified=True)
        self.post("email_code", email="me@example.com")
        self.post("check_code", code=self.code())
        u.refresh_from_db()
        self.assertTrue(u.check_password("chai-and-samosa"))
        self.assertEqual(self.me(), u)

    def test_admins_cant_use_a_code(self):
        User.objects.create_superuser("boss@example.com", "chai-and-samosa")
        self.post("email_code", email="boss@example.com")
        self.assertContains(self.post("check_code", code=self.code()), "Admins use their email and password")
        self.assertIsNone(self.me())


class Phones(Doors):
    def test_numbers(self):
        for raw, clean in (("98765 43210", "+919876543210"), ("+91-98765-43210", "+919876543210"), ("09876543210", "+919876543210"), ("0044 7911 123456", "+447911123456"),
                           ("12345", None), ("", None), ("٩٨٧٦٥٤٣٢١٠", None), ("+0123456789", None)):
            self.assertEqual(security.clean_phone(raw), clean, raw)

    def test_off_until_set_up(self):
        self.assertNotContains(self.client.get(reverse("login")), "Mobile number")
        self.assertContains(self.post("phone_code", phone="9876543210"), "set up here yet")

    @override_settings(OTP_DEV_MODE=True)
    def test_test_mode_shows_the_code(self):
        self.assertContains(self.client.get(reverse("login") + "?way=phone"), "Test mode")
        page = self.post("phone_code", follow=True, phone="98765 43210", channel="test")
        code = re.search(r"<b>(\d{6})</b>", page.content.decode())[1]
        self.assertNotContains(page, "9876543210")
        self.post("check_code", code=code)
        self.post("agree", agree="1")
        u = self.me()
        self.assertEqual((u.phone, u.email, str(u)), ("+919876543210", None, "+919876543210"))
        self.assertContains(self.client.get(reverse("hello")), "Kosha")
        # a second phone-only person, to be sure two empty emails can live together
        self.client.logout()
        page = self.post("phone_code", follow=True, phone="98765 43211")
        self.post("check_code", code=re.search(r"<b>(\d{6})</b>", page.content.decode())[1])
        self.post("agree", agree="1")
        self.assertEqual(User.objects.count(), 2)

    def by_phone(self, number="9876543210"):
        page = self.post("phone_code", follow=True, phone=number)
        return self.post("check_code", code=re.search(r"<b>(\d{6})</b>", page.content.decode())[1])

    @override_settings(OTP_DEV_MODE=True)
    def test_adding_an_email_without_a_mail_server(self):
        person()
        with patch("people.doors.email_codes", return_value=False):
            self.by_phone()
            self.post("agree", agree="1")
            User.objects.update(onboarded_at=timezone.now())
            me = self.me()
            for bad in ({"email": User.objects.exclude(pk=me.pk).get().email, "password": "chai-and-samosa"}, {"email": "new@example.com", "password": "12345678"}, {"email": "nope", "password": "chai-and-samosa"}):
                self.post("my_email", **bad)
                self.assertIsNone(self.me().email, bad)
            self.post("my_email", email="New@example.com", password="chai-and-samosa")
            self.assertEqual((self.me().pk, self.me().email, self.me().email_verified, self.me().phone), (me.pk, "new@example.com", False, None))
            self.post("my_email", email="again@example.com", password="chai-and-samosa")
            self.assertEqual(self.me().email, "new@example.com")            # adding, never swapping
            self.client.logout()
            self.post("login", email="new@example.com", password="chai-and-samosa")
            self.assertEqual(self.me().pk, me.pk)

    @override_settings(OTP_DEV_MODE=True)
    def test_a_test_code_cant_open_an_older_account_with_an_email(self):
        u = person()
        User.objects.filter(pk=u.pk).update(phone="+919876543210")          # added while real SMS was on
        self.assertContains(self.by_phone(), "On-screen test codes can")
        self.assertIsNone(self.me())

    @override_settings(**SMS)
    def test_adding_an_email_with_a_code(self):
        u = User.objects.create_user(phone="+919876543210", consent_at=timezone.now(), onboarded_at=timezone.now())
        self.client.force_login(u)
        self.just_signed_in(seconds_ago=3600)
        self.assertRedirects(self.post("my_email", email="new@example.com"), reverse("you"))       # an open page isn't enough
        self.assertContains(self.client.get(reverse("you")), "Sign in again")
        self.just_signed_in()
        self.assertRedirects(self.post("my_email", email="new@example.com"), reverse("check_code"))
        self.assertIsNone(self.me().email)
        self.post("check_code", code="000000")
        self.assertIsNone(self.me().email)
        self.post("check_code", code=re.search(r"\d{6}", mail.outbox[-1].subject)[0])
        self.assertEqual((self.me().email, self.me().email_verified, self.me().phone), ("new@example.com", True, "+919876543210"))

    @override_settings(OTP_DEV_MODE=True)
    def test_test_codes_never_open_an_account_with_a_password(self):
        u = person()
        self.client.force_login(u)
        self.post("my_phone", phone="9876543210")
        u.refresh_from_db()
        self.assertIsNone(u.phone)
        self.assertFalse(Code.objects.exists())

    @override_settings(**SMS)
    def test_adding_a_number_then_using_it(self):
        u = person()
        u.onboarded_at = timezone.now()
        u.save()
        self.client.force_login(u)
        with patch.object(security, "_post") as sent:
            for wrong in ({}, {"password_now": "guess"}):
                self.post("my_phone", phone="9876543210", channel="sms", **wrong)
            self.assertFalse(sent.called)
            self.post("my_phone", phone="9876543210", channel="sms", password_now="pass-word-9")
            code = parse_qs(sent.call_args[0][1].decode())["Body"][0][19:25]
            self.assertRedirects(self.post("check_code", code=code), reverse("you"))
            self.assertIn("mobile number was added", mail.outbox[-1].body)
            self.client.logout()
            self.post("phone_code", phone="+91 98765 43210", channel="sms")
            code = parse_qs(sent.call_args[0][1].decode())["Body"][0][19:25]
            self.post("check_code", code=code)
        self.assertEqual(self.me(), u)
        # someone else can't take the number
        self.client.force_login(other := User.objects.create_user("o@example.com", "chai-and-samosa", onboarded_at=timezone.now()))
        with patch.object(security, "_post") as sent:
            self.post("my_phone", phone="9876543210", channel="sms", password_now="chai-and-samosa")
            self.assertContains(self.post("check_code", code=parse_qs(sent.call_args[0][1].decode())["Body"][0][19:25]), "already uses this number")
        other.refresh_from_db()
        self.assertIsNone(other.phone)

    @override_settings(**SMS)
    def test_no_codes_abroad(self):
        self.assertContains(self.post("phone_code", phone="+447911123456"), "in that country yet")

    @override_settings(**SMS)
    def test_a_code_for_one_number_is_no_use_for_another(self):
        with patch.object(security, "_post") as sent:
            self.post("phone_code", phone="9876543210")
            code = parse_qs(sent.call_args[0][1].decode())["Body"][0][19:25]
            self.post("phone_code", phone="9876543211")
            if parse_qs(sent.call_args[0][1].decode())["Body"][0][19:25] == code:
                self.skipTest("one in 900,000: both codes are the same")
        self.assertContains(self.post("check_code", code=code), "isn&#x27;t right")

    @override_settings(**SMS)
    def test_a_code_belongs_to_the_browser_that_asked(self):
        other = self.client_class()
        with patch.object(security, "_post") as sent:
            self.post("phone_code", phone="9876543210")
            code = parse_qs(sent.call_args[0][1].decode())["Body"][0][19:25]
            other.post(reverse("phone_code"), {"phone": "9876543210"})
        for _ in range(6):                  # wrong guesses, or the right code, in another browser
            other.post(reverse("check_code"), {"code": code})
        self.assertNotIn("newcomer", other.session)
        self.assertRedirects(self.post("check_code", code=code), reverse("agree"))

    @override_settings(**SMS)
    def test_strangers_cant_use_up_your_codes(self):
        u = User.objects.create_user(phone="+919876543210", onboarded_at=timezone.now())
        with patch.object(security, "_post") as sent:
            self.post("phone_code", phone="9876543210")
            self.post("check_code", code=parse_qs(sent.call_args[0][1].decode())["Body"][0][19:25])
            self.assertEqual(self.me(), u)
            self.client.post(reverse("logout"))
            stranger = self.client_class(REMOTE_ADDR="7.7.7.7")
            for _ in range(9):
                r = stranger.post(reverse("phone_code"), {"phone": "9876543210"})
            self.assertContains(r, "a lot of codes")
            self.assertRedirects(self.post("phone_code", phone="9876543210"), reverse("check_code"))      # this browser has been in before

    def test_one_home_is_one_address(self):
        ask = lambda ip: security.client_ip(type("R", (), {"META": {"REMOTE_ADDR": ip}, "headers": {}}))
        self.assertEqual(ask("2001:db8:1:2::5"), ask("2001:db8:1:2:ffff::9"))
        self.assertNotEqual(ask("2001:db8:1:2::5"), ask("2001:db8:1:3::5"))
        self.assertEqual((ask("::ffff:9.8.7.6"), ask("9.8.7.6"), ask("nonsense")), ("9.8.7.6", "9.8.7.6", "?"))

    def test_phone_only_people_can_leave(self):
        u = User.objects.create_user(phone="+919876543210", onboarded_at=timezone.now())
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("you")).status_code, 200)
        self.assertEqual(self.client.get(reverse("download")).status_code, 200)
        self.post("my_phone", do="remove")
        u.refresh_from_db()
        self.assertTrue(u.phone)
        self.post("delete_me", sure="no")
        self.assertTrue(User.objects.exists())
        self.post("delete_me", sure="delete")
        self.assertFalse(User.objects.exists())


class FakeSupabase:
    """Answers like Supabase Auth does, for one project with one person in it."""
    def __init__(self, email="s@example.com", provider="email", confirm=True, **more):
        self.id, self.email, self.provider, self.confirm, self.more, self.calls = str(uuid.uuid4()), email, provider, confirm, more, []

    def __call__(self, path, body=None, method="POST", token=None, secret=False, timeout=12):
        path = path.split("?redirect_to")[0]
        self.calls.append((method, path, body, secret))
        if path in self.more:
            return self.more[path]
        if path == "/settings":
            return 200, {"external": {"google": True}, "mailer_autoconfirm": not self.confirm}
        if path == "/user" and method == "GET":
            if token != TOKEN:
                return 401, {}
            return 200, {"id": self.id, "email": self.email, "email_confirmed_at": "2026-01-01", "user_metadata": {"full_name": "Sita Rao"},
                         "identities": [{"provider": self.provider, "identity_data": {"email": self.email, "email_verified": True}}]}
        if path.startswith("/token") or path == "/verify":
            wrong = body.get("password") == "wrong-pass" or body.get("token") == "000000"
            return (400, {"error_code": "invalid_credentials" if "password" in body else "otp_expired"}) if wrong else (200, {"access_token": TOKEN})
        if path == "/signup":
            return 200, {"id": self.id, "identities": [{}]}
        return 200, {}


@override_settings(**SUPA)
class WithSupabase(Doors):
    def fake(self, **kw):
        f = FakeSupabase(**kw)
        p = patch.object(supabase, "_call", f)
        p.start()
        self.addCleanup(p.stop)
        return f

    def test_adding_an_email_to_a_mobile_account(self):
        f = self.fake()
        u = User.objects.create_user(phone="+919876543210", consent_at=timezone.now(), onboarded_at=timezone.now())
        self.client.force_login(u)
        self.just_signed_in()
        self.post("my_email", email="s@example.com")
        self.assertIn("/otp", [c[1] for c in f.calls])
        self.post("check_code", code="123456")
        self.assertEqual((self.me().pk, self.me().email, str(self.me().supabase_id)), (u.pk, "s@example.com", f.id))

    def test_signup_with_an_emailed_code(self):
        f = self.fake()
        self.assertNotContains(self.client.get(reverse("signup")), 'name="password"')
        self.assertRedirects(self.post("signup", email="s@example.com", agree="1"), reverse("check_code"))
        self.assertContains(self.post("check_code", code="000000", password="chai-and-samosa"), "isn&#x27;t right")
        self.post("check_code", code="123456", password="chai-and-samosa")
        self.assertIn(("PUT", "/user", {"password": "chai-and-samosa"}, False), f.calls)
        u = self.me()
        self.assertEqual((u.email, str(u.supabase_id), u.has_usable_password(), u.email_verified), ("s@example.com", f.id, False, True))

    def test_password(self):
        f = self.fake()
        self.assertContains(self.post("login", email="s@example.com", password="wrong-pass"), "match. Try again")
        u = User.objects.create_user("old-address@example.com", None, supabase_id=f.id)
        self.post("login", email="s@example.com", password="right-pass")
        self.assertEqual(self.me(), u)

    def test_taken_address(self):
        self.fake()
        User.objects.create_user("s@example.com", "chai-and-samosa")
        self.assertContains(self.post("signup", email="s@example.com", agree="1"), "already an account")

    def test_a_password_planted_first_stops_working(self):
        """Someone signed up at Supabase with this address before its owner came."""
        f = self.fake()
        self.assertRedirects(self.post("login", email="s@example.com", password="planted-pass"), reverse("check_code"))     # they'd need the emailed code
        self.assertIsNone(self.me())
        self.assertFalse(User.objects.exists())
        self.client.logout()
        self.post("email_code", email="s@example.com")
        self.post("check_code", code="123456")
        self.assertRedirects(self.post("agree", agree="1"), "/", fetch_redirect_response=False)
        changed = [c[2]["password"] for c in f.calls if c[:2] == ("PUT", "/user")]
        self.assertEqual(len(changed), 1)
        self.assertGreater(len(changed[0]), 40)
        f.calls.clear()
        self.client.logout()
        self.post("email_code", email="s@example.com")
        self.post("check_code", code="123456")
        self.assertIsNotNone(self.me())
        self.assertNotIn(("PUT", "/user"), [c[:2] for c in f.calls])         # only the very first time

    def test_guesses_stop_here_too(self):
        f = self.fake()
        self.post("email_code", email="s@example.com")
        for _ in range(8):
            r = self.post("check_code", code="000000")
        self.assertContains(r, "Too many wrong tries")
        self.assertEqual([c[1] for c in f.calls].count("/verify"), 5)

    def test_a_new_password_ends_other_sessions(self):
        f = self.fake()
        u = User.objects.create_user("s@example.com", None, supabase_id=f.id, onboarded_at=timezone.now())
        thief = self.client_class()
        thief.force_login(u)
        self.assertEqual(thief.get(reverse("you")).status_code, 200)
        self.post("password_reset", email="s@example.com")
        self.post("check_code", code="123456", password="new-chai-and-bun")
        self.assertEqual(self.me(), u)
        self.assertEqual(thief.get(reverse("you")).status_code, 302)

    def test_a_forgotten_password_from_before_supabase(self):
        f = self.fake()
        u = User.objects.create_user("s@example.com", "chai-and-samosa", email_verified=True)
        self.post("password_reset", email="s@example.com")
        self.assertIn("/otp", [c[1] for c in f.calls])
        self.post("check_code", code="123456", password="new-chai-and-bun")
        self.assertEqual((self.me(), str(self.me().supabase_id)), (u, f.id))

    def test_someone_from_before_supabase_still_gets_in(self):
        self.fake()
        u = User.objects.create_user("before@example.com", "chai-and-samosa")
        self.post("login", email="before@example.com", password="chai-and-samosa")
        self.assertEqual(self.me(), u)

    def test_only_a_typed_code_proves_an_address_when_supabase_doesnt_check(self):
        self.fake(confirm=False)
        u = User.objects.create_user("s@example.com", None, onboarded_at=timezone.now())
        self.post("email_code", email="s@example.com")
        self.assertContains(self.post("from_link", token=TOKEN), "already an account")          # a token alone could be anyone's
        self.assertIsNone(self.me())
        self.post("email_code", email="s@example.com")
        self.post("check_code", code="123456")
        self.assertEqual(self.me(), u)
        self.assertTrue(self.me().email_verified)

    def test_new_password_with_a_code(self):
        f = self.fake()
        u = User.objects.create_user("s@example.com", None, supabase_id=f.id)
        self.post("password_reset", email="s@example.com")
        self.assertContains(self.post("check_code", code="123456", password="123"), "too short")
        self.assertNotIn("/verify", [c[1] for c in f.calls])        # a weak password doesn't use the code up
        self.post("check_code", code="123456", password="new-chai-and-bun")
        self.assertIn(("PUT", "/user", {"password": "new-chai-and-bun"}, False), f.calls)
        self.assertEqual(self.me(), u)

    def test_links_only_work_where_they_were_asked_for(self):
        f = self.fake()
        User.objects.create_user("s@example.com", None, supabase_id=f.id)
        self.post("from_link", token=TOKEN)
        self.assertIsNone(self.me())
        self.post("email_code", email="s@example.com")
        self.post("from_link", token=TOKEN)
        self.assertEqual(self.me().email, "s@example.com")

    def test_google_through_supabase(self):
        f = self.fake(provider="google")
        there = urlsplit(self.client.get(reverse("google"))["Location"])
        self.assertEqual((there.netloc, parse_qs(there.query)["provider"]), ("x.supabase.co", ["google"]))
        self.assertRedirects(self.client.get(reverse("google_back") + "?code=abc"), reverse("agree"))
        self.assertContains(self.client.get(reverse("agree")), "Sita Rao")
        self.post("agree", agree="1")
        self.assertEqual((self.me().name, str(self.me().supabase_id)), ("Sita Rao", f.id))
        self.post("delete_me", sure="DELETE")
        self.assertIn(("DELETE", f"/admin/users/{f.id}", None, True), f.calls)

    def test_supabase_down(self):
        with patch("urllib.request.urlopen", side_effect=OSError):
            self.assertContains(self.post("login", email="s@example.com", password="x"), "be reached")
            self.assertEqual(self.client.get(reverse("login")).status_code, 200)


@override_settings(**GOOGLE)
class WithGoogle(Doors):
    @override_settings(**SUPA)
    def test_a_squatters_supabase_sign_in_goes_too(self):
        u = User.objects.create_user("sita@example.com", None, supabase_id=uuid.uuid4(), phone="+919876543210")       # never proven
        with patch.object(supabase, "_call", return_value=(200, {})):
            self.come_back()
        u.refresh_from_db()
        self.assertEqual((self.me(), u.supabase_id, u.phone, u.google_id, u.email_verified), (u, None, None, "g-1", True))

    def come_back(self, state=None, **changes):
        q = parse_qs(urlsplit(self.client.get(reverse("google"))["Location"]).query)
        claims = {"iss": "https://accounts.google.com", "aud": GOOGLE["GOOGLE_CLIENT_ID"], "exp": time.time() + 600, "nonce": q["nonce"][0], "sub": "g-1", "email": "Sita@example.com",
                  "email_verified": True, "given_name": "Sita", **changes}
        token = "h." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".s"
        with patch.object(google, "_exchange", return_value=token):
            return self.client.get(reverse("google_back"), {"code": "abc", "state": state or q["state"][0]}, follow=True)

    def test_new_then_returning(self):
        self.assertContains(self.client.get(reverse("login")), "Continue with Google")
        self.assertContains(self.come_back(), "Nice to meet you, Sita")
        self.post("agree", agree="1")
        u = self.me()
        self.assertEqual((u.email, u.google_id, u.email_verified), ("sita@example.com", "g-1", True))
        self.client.logout()
        self.come_back(email="new-address@example.com")         # Google's id is what counts, not the address
        self.assertEqual(self.me(), u)

    def test_forged_answers(self):
        for bad in ({"state": "nope"}, {"nonce": "x"}, {"aud": "other"}, {"iss": "https://evil.example"}, {"exp": 1}, {"email_verified": False}):
            r = self.come_back(**bad)
            self.assertIsNone(self.me(), bad)
            self.assertNotContains(r, "Nice to meet you")
        self.client.get(reverse("google_back") + "?code=abc&state=x")        # never started here
        self.assertIsNone(self.me())


class Locking(Doors):
    def setUp(self):
        super().setUp()
        self.u = person()
        self.u.onboarded_at = timezone.now()
        self.u.save()
        self.client.force_login(self.u)

    def away(self, seconds=400):
        s = self.client.session
        s["seen"] = int(time.time()) - seconds
        s.save()

    def test_easy_pins_are_refused(self):
        for pin in ("1234", "0000", "12", "1234567", "abcd", "987654", ""):
            self.post("set_lock", pin=pin)
            self.u.refresh_from_db()
            self.assertEqual(self.u.lock_pin, "", pin)

    def test_locks_and_opens(self):
        self.post("set_lock", pin="4826")
        self.u.refresh_from_db()
        self.assertNotIn("4826", self.u.lock_pin)
        self.assertEqual(self.client.get(reverse("plan")).status_code, 200)
        self.away()
        self.assertRedirects(self.client.get("/plan/?a=1"), "/unlock/?next=%2Fplan%2F%3Fa%3D1")
        self.assertEqual(self.client.get(reverse("live")).status_code, 423)
        self.assertEqual(self.client.post(reverse("quick_add"), {"text": "250 chai"}).status_code, 302)
        self.assertFalse(self.u.transactions.exists())
        self.assertContains(self.post("unlock", pin="1111"), "not your PIN")
        self.assertEqual(self.client.get(reverse("plan")).status_code, 302)
        self.assertRedirects(self.post("unlock", pin="4826", next="/plan/"), "/plan/")

    def test_nothing_changes_while_locked(self):
        self.post("set_lock", pin="4826")
        self.post("lock_now")
        for name, data in (("set_lock", {"do": "off"}), ("delete_me", {"password": "pass-word-9"}), ("password_change", {}), ("sign_out_others", {})):
            self.assertIn("/unlock/", self.client.post(reverse(name), data)["Location"], name)
        self.u.refresh_from_db()
        self.assertTrue(self.u.lock_pin)

    def test_guessing_signs_you_out(self):
        self.post("set_lock", pin="4826")
        self.post("lock_now")
        for _ in range(6):
            self.post("unlock", pin="9999")
        self.assertIsNone(self.me())
        self.post("login", email=self.u.email, password="pass-word-9")      # signing in again is proof enough to start afresh
        self.post("lock_now")
        self.post("unlock", pin="4826")
        self.assertIsNotNone(self.me())
        self.assertEqual(self.client.get(reverse("plan")).status_code, 200)

    def test_patience_doesnt_help_a_guesser(self):
        self.post("set_lock", pin="4826")
        self.post("lock_now")
        with patch("people.doors.limited", side_effect=lambda key, most, seconds: self.windows.append((key.split(":")[0], seconds)) or False):
            self.windows = []
            self.post("unlock", pin="9999")
        self.assertIn(("pin", 86400), self.windows)

    def test_a_slow_page_cant_undo_the_lock(self):
        self.post("set_lock", pin="4826")
        slow = self.client.session          # a page that started before "Lock now", in another tab
        self.assertFalse(slow.get("locked"))
        self.post("lock_now")
        slow["seen"] = int(time.time())
        with self.assertRaises(UpdateError):
            slow.save()
        self.assertIn("/unlock/", self.client.get(reverse("plan"))["Location"])

    def test_the_widget_doesnt_keep_it_open(self):
        self.post("set_lock", pin="4826")
        self.away(200)
        self.client.get(reverse("live"), headers={"X-By-Itself": "1"})
        self.assertLess(self.client.session["seen"], time.time() - 150)
        self.client.get(reverse("awake"))
        self.assertGreater(self.client.session["seen"], time.time() - 5)


class PlainPages(Doors):
    def test_they_open_for_everyone(self):
        for path in ("/privacy/", "/terms/", "/healthz", "/health/", "/login/", "/signup/", "/login/email/", "/password/forgot/", "/manifest.webmanifest", "/sw.js"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertEqual(self.client.get("/healthz", headers={"host": "whatever.example"}).status_code, 200)


class Admins(Doors):
    def setUp(self):
        super().setUp()
        self.boss = User.objects.create_superuser("boss@example.com", "chai-and-samosa")
        self.client.force_login(self.boss)
        self.u = person()

    def test_deleting_someone_shows_no_money(self):
        self.u.transactions.create(account=self.u.accounts.first(), date="2026-12-01", amount=-25000, description="Chai", merchant="Secret Chai")
        page = self.client.get(reverse("admin:people_user_delete", args=[self.u.pk]))
        self.assertContains(page, "Are you sure")
        self.assertNotContains(page, "Secret Chai")

    def test_only_people_with_a_password_become_admins(self):
        google = User.objects.create_user("g@example.com", None, google_id="g-9", onboarded_at=timezone.now())
        theirs = self.client_class()
        for who, allowed in ((google, False), (self.u, True)):
            theirs.force_login(who)
            self.client.post(reverse("admin:people_user_change", args=[who.pk]), {"is_active": "on", "is_staff": "on"})
            who.refresh_from_db()
            self.assertEqual(who.is_staff, allowed)
            self.assertIn("/login/", theirs.get("/admin/", follow=True).redirect_chain[-1][0])          # signed out, so the password is asked for


class Limits(Doors):
    def test_signup_doesnt_answer_for_ever(self):
        person()
        for _ in range(41):
            r = self.post("signup", email=User.objects.get().email)
        self.assertEqual(r.status_code, 429)
        self.assertNotContains(r, "already an account", status_code=429)
