from django.contrib import admin, messages

from .models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    """Who has an account. Deliberately shows nobody's money."""
    list_display = ("__str__", "country", "is_demo", "joined_at", "onboarded_at", "last_checked")
    list_filter = ("country", "is_demo", "is_staff")
    search_fields = ("email", "phone")
    fields = ("email", "phone", "email_verified", "is_active", "is_staff", "is_superuser", "joined_at", "last_login")
    readonly_fields = ("email", "phone", "email_verified", "joined_at", "last_login")

    def has_add_permission(self, request):
        return False

    def get_deleted_objects(self, objs, request):
        """The "are you sure?" page usually lists everything that goes, payments and all. Here it only counts them."""
        _, counts, perms, protected = super().get_deleted_objects(objs, request)
        return [str(o) for o in objs], counts, perms, protected

    def save_model(self, request, obj, form, change):
        """Admins sign in with a password of their own. Any change of rights ends their sessions, so they start with exactly that."""
        if (obj.is_staff or obj.is_superuser) and not (obj.email and obj.has_usable_password()):
            obj.is_staff = obj.is_superuser = False
            self.message_user(request, "They need an email and a password of their own before they can be an admin.", messages.ERROR)
        super().save_model(request, obj, form, change)
        if obj.pk != request.user.pk and {"is_staff", "is_superuser", "is_active"} & set(form.changed_data):
            obj.sign_out_everywhere()
