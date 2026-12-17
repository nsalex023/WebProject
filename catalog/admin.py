from django.contrib import admin

from books.models import Book
from equipment.models import Equipment

from .forms import ItemForm, ResourceForm
from .models import Category, Item, ResourcePhoto


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "kind")

    def get_readonly_fields(self, request, obj=None):
        return ("kind",) if obj else ()


@admin.register(Book, Equipment)
class ResourceAdmin(admin.ModelAdmin):
    form = ResourceForm

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if form.cleaned_data["remove_image"]:
            ResourcePhoto.objects.filter(resource=obj).delete()
        elif image := form.cleaned_data["image"]:
            ResourcePhoto.objects.update_or_create(resource=obj, defaults={"jpeg": image})

    list_display = ("title", "category")
    search_fields = ("title",)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "category":
            kwargs["queryset"] = Category.objects.filter(kind=self.model._meta.model_name)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    form = ItemForm

    def has_delete_permission(self, request, obj=None):
        return False

    list_display = ("number", "resource", "location", "state")
    list_filter = ("state", "resource__category")
    search_fields = ("number", "resource__title")

    def get_readonly_fields(self, request, obj=None):
        return ("resource", "number") if obj else ()
