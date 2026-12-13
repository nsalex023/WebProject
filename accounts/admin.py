from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class SchoolUserAdmin(UserAdmin):
    def has_delete_permission(self, request, obj=None):
        # Учетные записи деактивируем, чтобы сохранить историю операций.
        return False


admin.site.site_title = "Школьный фонд"
admin.site.index_title = "Управление школой"
admin.site.site_header = "Школьный фонд"
