def everywhere(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.onboarded_at:
        return {}
    return {"unread": user.alerts.filter(read=False).count()}
