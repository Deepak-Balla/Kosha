from datetime import timedelta
from types import SimpleNamespace as Obj
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from engine import dates
from ledger.services import record, refresh_recurring
from ledger.tests import person
from people.demo import build_ravi
from people.models import User

from . import alerts, chat, moves, tasks
from .models import Debt, Jar
from .snapshot import Snapshot


class WithRavi(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ravi = User.objects.create_user("ravi@example.com", "x")
        build_ravi(cls.ravi)

    def setUp(self):
        cache.clear()
        self.ravi = User.objects.get(id=self.ravi.id)
        self.client.force_login(self.ravi)

    @property
    def s(self):
        return Snapshot(self.ravi)


class Moves(WithRavi):
    def test_borrowing_from_savings_closes_the_gap(self):
        total = self.s.everyday + self.s.savings
        self.client.post(reverse("answer_move"), {"key": "bridge", "reply": "accepted"})
        self.assertNotEqual(self.s.forecast.status, "short")
        self.assertEqual(self.s.everyday + self.s.savings, total)

    def test_never_suggests_cutting_what_he_loves(self):
        keys = [m.key for m in moves.candidates(self.s)]
        self.assertFalse([k for k in keys if k.startswith(("trim:eating_out", "trim:hobbies"))])

    def test_i_love_this_is_remembered(self):
        key = next(m.key for m in moves.candidates(self.s) if m.kind == "trim")
        self.client.post(reverse("answer_move"), {"key": key, "reply": "protected"})
        self.assertEqual(self.s.tastes[key.split(":")[1]], "joy")
        self.assertNotIn(key, [m.key for m in moves.candidates(self.s)])

    def test_cancelling_lowers_the_leak(self):
        before = sum(l.monthly for l in self.s.sure_leaks)
        key = next(m.key for m in moves.candidates(self.s) if m.kind == "leak_double")
        self.client.post(reverse("answer_move"), {"key": key, "reply": "accepted"})
        self.assertEqual(before - sum(l.monthly for l in self.s.sure_leaks), self.s.plugged)
        self.assertGreater(self.s.plugged, 0)

    def test_answers_rest_for_a_while(self):
        self.client.post(reverse("answer_move"), {"key": "bridge", "reply": "later"})
        # The answer gets older, not the forecast: a few days without spending can close the gap by itself.
        for days, back in ((0, False), (2, False), (3, True)):
            self.ravi.moves.update(day=self.s.today - timedelta(days=days))
            self.assertEqual("bridge" in [m.key for m in moves.candidates(self.s)], back, days)

    def test_made_up_moves_do_nothing(self):
        for data in ({"key": "nope", "reply": "accepted"}, {"key": "bridge", "reply": "hack"}, {}):
            self.assertEqual(self.client.post(reverse("answer_move"), data).status_code, 302)
        self.assertEqual(self.ravi.moves.count(), 0)


class Floors(WithRavi):
    def climb(self):
        """Fix one floor after another and watch Ravi climb."""
        reached = [self.s.floor.n]
        self.s.main_account.set_balance(60_000_00)          # comfortable now, and before the last three paydays
        reached.append(self.s.floor.n)
        moves.add_to_jar(moves.ensure_cushion(self.ravi, self.s.monthly_needs), self.s.savings_account, self.s.monthly_needs, self.s.today)
        reached.append(self.s.floor.n)
        Debt.objects.filter(user=self.ravi).update(balance=0)
        reached.append(self.s.floor.n)
        self.ravi.recurring.filter(kind="subscription").update(protected=True)
        self.ravi.transactions.filter(category="fees").delete()
        reached.append(self.s.floor.n)
        return reached

    def test_bottom_up(self):
        self.assertEqual(self.climb(), [1, 2, 3, 4, 5])


class Plans(WithRavi):
    def post(self, name, data, *args):
        return self.client.post(reverse(name, args=args), data, follow=True)

    def test_cushion_in_and_out(self):
        self.s.main_account.set_balance(20_000_00)
        self.post("cushion", {"do": "add", "amount": "5000", "source": self.s.main_account.id})
        self.assertEqual((self.s.cushion_saved, self.s.free, self.s.idle), (5000_00, 15_000_00, 38_000_00))
        self.assertContains(self.post("cushion", {"do": "add", "amount": "999999", "source": self.s.main_account.id}), "only have")
        self.post("cushion", {"do": "take", "amount": "2000"})
        self.assertEqual(self.s.cushion_saved, 3000_00)

    def test_home_never_suggests_a_cushion_out_of_savings(self):
        self.s.main_account.set_balance(60_000_00)
        self.assertEqual(self.s.floor.n, 2)
        self.assertFalse([m for m in moves.candidates(self.s) if "savings" in m.title.lower()])
        key = next(m.key for m in moves.candidates(self.s) if m.kind == "good_day")
        self.client.post(reverse("answer_move"), {"key": key, "reply": "accepted"})
        self.assertEqual((self.s.idle, [a.spendable for a in self.s.accounts if a.in_cushion]), (38_000_00, [True]))

    def test_jar_money_is_not_spendable(self):
        self.s.main_account.set_balance(20_000_00)
        g = Jar.objects.get(user=self.ravi)
        self.post("change_goal", {"do": "add", "amount": "4000", "source": "everyday"}, g.id)
        self.assertEqual((self.s.free, self.s.everyday), (16_000_00, 20_000_00))
        self.post("change_goal", {"do": "done"}, g.id)
        self.assertEqual(self.s.free, 20_000_00)

    def test_jar_gives_back_to_the_account_that_holds_it(self):
        first = self.s.savings_account
        g = Jar.objects.get(user=self.ravi)
        before = {j.id: j.saved for j in self.s.jars}[g.id]
        moves.add_to_jar(g, first, 8000_00, self.s.today)
        big = self.ravi.accounts.create(name="Big", kind="savings", opening=9_00_000_00)
        self.assertEqual(self.s.savings_account, big)
        self.post("change_goal", {"do": "take", "amount": "999999"}, g.id)
        self.assertEqual({j.id: j.saved for j in self.s.jars}[g.id], 0)
        first.delete()
        self.assertEqual({j.id: j.saved for j in self.s.jars}[g.id], 0, before)

    def test_debt_life(self):
        self.post("debts", {"name": "Loan app", "kind": "app", "balance": "5000", "rate": "60", "payment": "500", "due_day": "9"})
        d = Debt.objects.get(user=self.ravi, name="Loan app")
        self.assertEqual((d.rate, self.s.pricey[0].id), (6000, d.id))
        self.assertContains(self.post("change_debt", {"do": "pay", "amount": "9999"}, d.id), "Completely gone")

    def test_linked_debt_is_not_counted_twice(self):
        end = dates.add_months(self.s.today, 1) + timedelta(days=1)          # always holds exactly one 10th that isn't paid yet
        self.assertEqual(len([d for d in self.s.dues_until(end) if d.amount == -920_00]), 1)

    def test_big_day_with_a_jar(self):
        day = self.s.today + timedelta(days=60)
        self.post("calendar", {"name": "Holi", "day": day, "amount": "4000", "icon": "sparkles", "jar": "1"})
        p = self.ravi.plans.get()
        self.assertEqual(p.jar.target, 4000_00)
        self.assertEqual(sum(d.amount for d in self.s.dues_until(day + timedelta(days=1)) if d.kind == "plan"), -4000_00)
        self.post("change_plan", {"do": "paid"}, p.id)
        self.assertEqual(self.s.plans, [])

    def test_a_big_day_that_went_by_waits_for_an_answer(self):
        day = self.s.today - timedelta(days=3)
        jar = Jar.objects.create(user=self.ravi, name="Holi", target=4000_00)
        p = self.ravi.plans.create(name="Holi", day=day, amount=4000_00, jar=jar)
        moves.add_to_jar(jar, self.s.savings_account, 1500_00, day)
        self.assertEqual((self.s.plans, self.s.overdue), ([], [p]))
        self.assertFalse([d for d in self.s.dues_until(self.s.until) if d.kind == "plan"])      # may be paid already, so it isn't counted
        page = self.client.get(reverse("calendar"))
        self.assertContains(page, "Holi: did you pay for it?")
        self.assertContains(page, "₹1,500")
        self.assertContains(self.client.get(reverse("plan")), "1 to answer")
        self.assertContains(self.post("change_plan", {"do": "paid"}, p.id), "paid for")
        self.assertEqual((self.s.overdue, self.s.idle), ([], 38_000_00))                          # its jar let go of the money
        self.assertNotContains(self.client.get(reverse("calendar")), "did you pay")

    def test_a_big_day_that_never_happened(self):
        p = self.ravi.plans.create(name="Trip", day=self.s.today - timedelta(days=1), amount=1000_00, jar=Jar.objects.create(user=self.ravi, name="Trip", target=1))
        self.post("change_plan", {"do": "delete"}, p.id)
        self.assertFalse(self.ravi.plans.exists() or self.ravi.jars.filter(name="Trip").exists())

    def test_todays_big_day_is_not_overdue(self):
        p = self.ravi.plans.create(name="Today", day=self.s.today, amount=1000_00)
        self.assertEqual((self.s.plans, self.s.overdue), ([p], []))

    def test_other_people(self):
        other = person("o@example.com")
        d = Debt.objects.create(user=other, name="x", balance=1, start_balance=1)
        self.assertEqual(self.client.post(reverse("change_debt", args=[d.id]), {"do": "delete"}).status_code, 404)
        g = Jar.objects.create(user=other, name="x", target=1)
        self.client.post(reverse("change_goal", args=[g.id]), {"do": "delete"})
        self.assertTrue(Jar.objects.filter(id=g.id).exists())


class Payday(TestCase):
    def test_late_pay_is_assumed_then_asked_about(self):
        u = person(payday_day=1)
        u.payday_day = u.today().day
        u.onboarded_at -= timedelta(days=40)
        u.save()
        s = Snapshot(u)
        self.assertTrue(s.pay_is_late)
        self.assertEqual(s.forecast.incoming, u.pay_amount)
        self.assertEqual(moves.candidates(s)[0].kind, "pay_check")
        moves.answer(s, moves.candidates(s)[0].key, "accepted")
        after = Snapshot(u)
        self.assertFalse(after.pay_is_late)
        self.assertEqual(after.everyday, 62_000_00)

    def test_irregular_income(self):
        u = person(pay_rhythm="irregular")
        for i in range(10):
            record(u, u.accounts.get(), u.today() - timedelta(days=7 * i), 8_000_00, "CLIENT PAYMENT", category="income")
        s = Snapshot(u)
        self.assertEqual(s.monthly_income, 8_000_00 * 52 // 12)
        self.assertEqual(s.forecast.days_left, 30)
        self.assertIn("30 days", s.headline)


class Alerts(WithRavi):
    def test_one_warning_and_one_email(self):
        tasks.look_after(self.ravi.id)
        tasks.look_after(self.ravi.id)
        self.assertEqual(self.ravi.alerts.filter(key__startswith="short").count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("runs out", mail.outbox[0].subject)

    def test_no_email_when_switched_off(self):
        self.ravi.email_alerts = False
        alerts.check(self.s)
        self.assertEqual(alerts.email(self.ravi), 0)

    def test_old_demos_are_cleared(self):
        d = User.objects.create_user("d@demo.invalid", None, is_demo=True)
        User.objects.filter(id=d.id).update(joined_at=d.joined_at - timedelta(days=2))
        tasks.clear_old_demos()
        self.assertEqual(list(User.objects.all()), [self.ravi])


class Ask(WithRavi):
    def ask(self, q):
        return chat.answer(self.s, q)[0]

    def test_everyday_questions(self):
        for q, want in {
            "How much can I spend today?": "You can spend", "Will I run out of money?": "runs out", "can i afford 2000 shoes": "Not yet", "Can I afford it?": "Tell me the price",
            "How much did I spend on swiggy last month?": "on swiggy last month", "Where did my money go this month?": "Most went to" if self.s.today.day > 1 else "", "what is a cushion?": "bad surprises",
            "what does EMI mean": "every month", "How much do I owe?": "You owe ₹27,000", "any subscriptions I should cancel?": "streaming", "What if I lose my job?": "must-pays",
            "what bills are coming": "", "hi": "Hi Ravi", "qwerty zxcv": "not sure",
        }.items():
            self.assertIn(want, self.ask(q), q)

    def test_the_question_that_was_asked(self):
        for q, want in {
            "can i afford a 1 crore house?": "Not yet", "Can I afford an iPhone 15 for 80000?": "₹80,000", "how much did I spend yesterday?": "yesterday", "how much did i spend last week": "last week",
            "how much did I spend on food in the last 3 months?": "on food in the last 90 days", "how much did I spend on bills last month": "on bills last month", "how much did I earn last month": "₹45,000 came in",
            "how much money do I have?": "in savings", "how much is my rent?": "₹12,000 every month", "how much can I save?": "usual month", "what is my safe to spend today": "You can spend ₹", "what is my cushion": "Your cushion holds",
            "what did i spend in november": "in November", "how much did i spend at swiggy yesterday": "on swiggy yesterday", "what is interest": "price of borrowing",
        }.items():
            self.assertIn(want, self.ask(q), q)

    def test_debts_match_the_debt_page(self):
        page = self.client.get(reverse("debts")).context["now"]
        from engine.dates import span
        self.assertIn(f"gone in {span(page['months'])}", self.ask("how much do I owe?"))

    def test_page_and_json(self):
        r = self.client.post(reverse("ask"), {"question": "hi"}, headers={"accept": "application/json"})
        self.assertIn("Ravi", r.json()["answer"])
        self.assertEqual(self.ravi.chat.count(), 2)
        self.assertEqual(self.client.post(reverse("ask"), {"question": " "}, headers={"accept": "application/json"}).status_code, 400)

    @override_settings(ANTHROPIC_API_KEY="test")
    def test_ai_only_with_consent_and_never_breaks(self):
        with patch("companion.chat.with_ai", return_value="From AI") as ai:
            self.assertEqual(chat.answer(self.s, "hi")[1], False)
            self.ravi.ai_allowed = True
            self.assertEqual(chat.answer(self.s, "hi"), ("From AI", True))
            ai.side_effect = RuntimeError("down")
            self.assertEqual(chat.answer(self.s, "hi")[1], False)

    @override_settings(ANTHROPIC_API_KEY="test")
    def test_ai_tools_run_against_real_numbers(self):
        """Drive the real SDK tool loop with a fake server: Claude asks for a tool, then answers."""
        import json

        import anthropic
        import httpx2
        sent = []

        def server(request):
            body = json.loads(request.content)
            sent.append(body)
            done = len(sent) > 1
            content = [{"type": "text", "text": "You can spend a little."}] if done else [{"type": "tool_use", "id": "t1", "name": "check_if_affordable", "input": {"amount": 500}}]
            return httpx2.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": body["model"], "content": content,
                                              "stop_reason": "end_turn" if done else "tool_use", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
        real = anthropic.Anthropic
        with patch("anthropic.Anthropic", lambda **kw: real(**kw, http_client=httpx2.Client(transport=httpx2.MockTransport(server)))):
            self.assertEqual(chat.with_ai(self.s, "can I buy this?", []), "You can spend a little.")
        self.assertEqual(len(sent[0]["tools"]), 10)
        self.assertIn("₹500", json.dumps(sent[1]["messages"][-1], ensure_ascii=False))
        self.assertNotIn("ravi@example.com", json.dumps(sent))


class Story(WithRavi):
    def test_months_add_up(self):
        first = (self.s.today.replace(day=1) - timedelta(days=1)).replace(day=1)
        r = self.client.get(reverse("story"), {"m": f"{first:%Y-%m}"})
        t = r.context["tale"]
        self.assertEqual(t["kept"], t["in"] - t["out"])
        refresh_recurring(self.ravi)
        self.assertIn("₹45,000", t["opening"])


class Plumbing(TestCase):
    def test_public_bits(self):
        for name in ("welcome", "health", "manifest", "service_worker", "offline", "login", "signup", "password_reset"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 200, name)
            self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
