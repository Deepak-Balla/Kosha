from django.contrib import admin

from .models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    """Who has an account. Deliberately shows nobody's money."""
    list_display = ("email", "country", "is_demo", "joined_at", "onboarded_at", "last_checked")
    list_filter = ("country", "is_demo", "is_staff")
    search_fields = ("email",)
    fields = ("email", "is_active", "is_staff", "is_superuser", "joined_at", "last_login")
    readonly_fields = ("email", "joined_at", "last_login")

    def has_add_permission(self, request):
        return False
