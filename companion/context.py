from django.utils.functional import SimpleLazyObject

from .balance import purse


def everywhere(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.onboarded_at:
        return {}
    return {"unread": user.alerts.filter(read=False).count(), "purse": SimpleLazyObject(lambda: purse(user))}
