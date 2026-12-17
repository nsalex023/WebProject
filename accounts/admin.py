from django.contrib import admin
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminPasswordChangeForm
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import SchoolClass, StaffEvent, User


class TemporaryPasswordForm(AdminPasswordChangeForm):
    def save(self, commit=True):
        self.user.must_change_password = True
        return super().save(commit)


@admin.register(SchoolClass)
class SchoolClassAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(User)
class SchoolUserAdmin(UserAdmin):
    change_password_form = TemporaryPasswordForm
    fieldsets = UserAdmin.fieldsets + (
        (
            "Школа",
            {"fields": ("school_class", "must_change_password")},
        ),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (("Школа", {"fields": ("school_class",)}),)
    list_display = (
        "username",
        "first_name",
        "last_name",
        "school_class",
        "is_active",
    )
    list_select_related = ("school_class",)
    list_filter = (*UserAdmin.list_filter, "school_class")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.must_change_password = True
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StaffEvent)
class EventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "kind", "target", "previous_end", "new_end")
    list_filter = ("kind", "created_at", "actor")
    search_fields = ("target",)
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@receiver(pre_save, sender=LogEntry)
def anonymize_user_entry(sender, instance, **kwargs):
    if instance.content_type and instance.content_type.model_class() is User:
        instance.object_repr = f"Пользователь №{instance.object_id}"


@receiver(post_save, sender=LogEntry)
def record_admin_action(sender, instance, created, **kwargs):
    if created and instance.content_type:
        kind = {
            ADDITION: StaffEvent.Kind.CREATE,
            CHANGE: StaffEvent.Kind.EDIT,
            DELETION: StaffEvent.Kind.DELETE,
        }
        StaffEvent.record(
            instance.user,
            kind[instance.action_flag],
            f"{instance.content_type.name} №{instance.object_id}",
        )


admin.site.disable_action("delete_selected")
admin.site.site_title = "Школьный фонд"
admin.site.index_title = "Управление школой"
admin.site.site_header = "Школьный фонд"
