from django.contrib import admin
from django.contrib.auth import views as auth
from django.shortcuts import redirect
from django.urls import path

from companion import devices as v
from companion import views as c
from ledger import views as l
from people import doors as d
from people import views as p


def front_door(request):
    if not request.user.is_authenticated:
        return p.welcome(request)
    return c.home(request) if request.user.onboarded_at else redirect("hello")      # new here, or left halfway through the first questions


urlpatterns = [
    path("", front_door, name="home"),
    path("welcome/", p.welcome, name="welcome"),
    path("privacy/", d.privacy, name="privacy"),
    path("terms/", d.terms, name="terms"),

    # ways in and out
    path("signup/", d.sign_up, name="signup"),
    path("login/", d.sign_in, name="login"),
    path("login/phone/", d.phone_code, name="phone_code"),
    path("login/email/", d.email_code, name="email_code"),
    path("login/code/", d.check_code, name="check_code"),
    path("login/agree/", d.agree, name="agree"),
    path("login/link/", d.from_link, name="from_link"),
    path("login/google/", d.google_start, name="google"),
    path("login/google/back/", d.google_back, name="google_back"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("unlock/", d.unlock, name="unlock"),
    path("lock/", d.lock_now, name="lock_now"),
    path("api/awake/", d.awake, name="awake"),
    path("try/", p.try_demo, name="try_demo"),
    path("password/forgot/", d.forgot, name="password_reset"),
    path("password/sent/", auth.PasswordResetDoneView.as_view(template_name="people/reset_sent.html"), name="password_reset_done"),
    path("password/new/<uidb64>/<token>/", d.NewPassword.as_view(), name="password_reset_confirm"),
    path("password/ready/", auth.PasswordResetCompleteView.as_view(template_name="people/reset_done.html"), name="password_reset_complete"),
    path("hello/", p.hello, name="hello"),

    path("widget/", c.widget, name="widget"),
    path("api/live/", c.live, name="live"),
    path("api/push/on/", v.subscribe, name="push_subscribe"),
    path("api/push/off/", v.unsubscribe, name="push_unsubscribe"),
    path("move/", c.answer_move, name="answer_move"),
    path("quick/", l.quick_add, name="quick_add"),
    path("money/", l.activity, name="activity"),
    path("money/add/", l.add_payment, name="add_payment"),
    path("money/payment/<int:pk>/", l.change_payment, name="change_payment"),
    path("money/add-statement/", l.add_statement, name="add_statement"),
    path("money/statement/<int:pk>/", l.check_statement, name="check_statement"),
    path("money/statement/<int:pk>/undo/", l.undo_statement, name="undo_statement"),
    path("money/regular/", l.regular, name="regular"),
    path("money/regular/<int:pk>/", l.change_regular, name="change_regular"),
    path("money/accounts/", l.accounts, name="accounts"),
    path("money/accounts/<int:pk>/", l.change_account, name="change_account"),

    path("money/accounts/<int:pk>/check/", l.check_balance, name="check_balance"),

    path("plan/", c.plan, name="plan"),
    path("plan/cushion/", c.cushion, name="cushion"),
    path("plan/debts/", c.debts, name="debts"),
    path("plan/debts/<int:pk>/", c.change_debt, name="change_debt"),
    path("plan/leaks/", c.leaks, name="leaks"),
    path("plan/goals/", c.goals, name="goals"),
    path("plan/goals/<int:pk>/", c.change_goal, name="change_goal"),
    path("plan/calendar/", c.calendar, name="calendar"),
    path("plan/calendar/<int:pk>/", c.change_plan, name="change_plan"),

    path("what-if/", c.what_if, name="what_if"),
    path("ask/", c.ask, name="ask"),
    path("ask/clear/", c.clear_chat, name="clear_chat"),
    path("story/", c.month_story, name="story"),
    path("notices/", c.notices, name="notices"),
    path("you/", p.you, name="you"),
    path("you/password/", d.my_password, name="password_change"),
    path("you/phone/", d.my_phone, name="my_phone"),
    path("you/email/", d.my_email, name="my_email"),
    path("you/lock/", d.set_lock, name="set_lock"),
    path("you/sign-out-others/", d.sign_out_others, name="sign_out_others"),
    path("you/switch/", p.switches, name="switches"),
    path("you/taste/", p.taste, name="taste"),
    path("you/export/", p.download, name="download"),
    path("you/delete/", p.delete_me, name="delete_me"),

    path("health/", c.health, name="health"),
    path("manifest.webmanifest", c.manifest, name="manifest"),
    path("sw.js", c.service_worker, name="service_worker"),
    path("offline/", c.offline, name="offline"),
    path("admin/login/", d.admin_door),
    path("admin/", admin.site.urls),
]
