from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction

from books.models import Book
from catalog.models import Category, Item
from equipment.models import Equipment


class Command(BaseCommand):
    help = "Создать группы школы и по желанию добавить примеры в каталог"

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        for name in ("Ученики", "Учителя"):
            Group.objects.get_or_create(name=name)
        staff, created = Group.objects.get_or_create(name="Сотрудники")
        # Не возвращаем отозванные администратором права при перезапуске.
        if created:
            self.grant_staff_permissions(staff)
        if options["demo"]:
            self.add_examples()
        self.stdout.write("Группы школы готовы.")

    def grant_staff_permissions(self, staff):
        staff.permissions.add(
            Permission.objects.get(content_type__app_label="circulation", codename="manage_loans")
        )
        for model in (Category, Item, Book, Equipment):
            staff.permissions.add(
                *Permission.objects.filter(
                    content_type__app_label=model._meta.app_label,
                    codename__in=[
                        f"{action}_{model._meta.model_name}" for action in ("view", "add", "change")
                    ],
                )
            )

    def add_examples(self):
        fiction, _ = Category.objects.get_or_create(kind="book", name="Литература")
        tech, _ = Category.objects.get_or_create(kind="equipment", name="Ноутбуки")
        book, _ = Book.objects.get_or_create(
            category=fiction, title="Капитанская дочка", authors="А. С. Пушкин"
        )
        device, _ = Equipment.objects.get_or_create(
            category=tech, title="Ноутбук для занятий", manufacturer="Lenovo", model="IdeaPad"
        )
        for resource, number, room in [
            (book, "К-001", "Библиотека"),
            (book, "К-002", "Библиотека"),
            (device, "Н-001", "Кабинет 203"),
        ]:
            Item.objects.get_or_create(
                number=number,
                defaults={
                    "resource": resource,
                    "location": room,
                },
            )
