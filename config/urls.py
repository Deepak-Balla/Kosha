from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path, reverse_lazy

from companion import views as c
from companion.web import slow_down
from ledger import views as l
from people import views as p


def front_door(request):
    return c.home(request) if request.user.is_authenticated and request.user.onboarded_at else p.welcome(request)


login = slow_down("login", 12, 600)(auth.LoginView.as_view(template_name="people/login.html"))
reset = slow_down("reset", 6, 3600)(auth.PasswordResetView.as_view(
    template_name="people/reset.html", email_template_name="people/reset_email.txt", subject_template_name="people/reset_subject.txt"))

urlpatterns = [
    path("", front_door, name="home"),
    path("welcome/", p.welcome, name="welcome"),
    path("signup/", p.signup, name="signup"),
    path("login/", login, name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("try/", p.try_demo, name="try_demo"),
    path("password/forgot/", reset, name="password_reset"),
    path("password/sent/", auth.PasswordResetDoneView.as_view(template_name="people/reset_sent.html"), name="password_reset_done"),
    path("password/new/<uidb64>/<token>/", auth.PasswordResetConfirmView.as_view(template_name="people/reset_new.html"), name="password_reset_confirm"),
    path("password/ready/", auth.PasswordResetCompleteView.as_view(template_name="people/reset_done.html"), name="password_reset_complete"),
    path("password/change/", auth.PasswordChangeView.as_view(template_name="people/reset_new.html", success_url=reverse_lazy("you")), name="password_change"),
    path("hello/", p.hello, name="hello"),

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
    path("you/switch/", p.switches, name="switches"),
    path("you/taste/", p.taste, name="taste"),
    path("you/export/", p.download, name="download"),
    path("you/delete/", p.delete_me, name="delete_me"),

    path("health/", c.health, name="health"),
    path("manifest.webmanifest", c.manifest, name="manifest"),
    path("sw.js", c.service_worker, name="service_worker"),
    path("offline/", c.offline, name="offline"),
    path("admin/", admin.site.urls),
]
