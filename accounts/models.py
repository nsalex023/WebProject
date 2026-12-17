from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models


class SchoolClass(models.Model):
    name = models.CharField("название", max_length=12, unique=True, help_text="Например, 10А.")

    class Meta:
        ordering = ["name"]
        verbose_name = "класс"
        verbose_name_plural = "классы"

    def clean(self):
        super().clean()
        self.name = "".join(self.name.split()).upper()
        if not self.name or len(self.name) > 12:
            raise ValidationError({"name": "Укажите название класса до 12 символов."})

    def __str__(self):
        return self.name


class User(AbstractUser):
    school_class = models.ForeignKey(
        SchoolClass,
        models.PROTECT,
        null=True,
        blank=True,
        related_name="students",
        verbose_name="класс",
    )
    must_change_password = models.BooleanField("сменить временный пароль при входе", default=False)


class StaffEvent(models.Model):
    class Kind(models.TextChoices):
        ISSUE = "issue", "Выдача"
        RETURN = "return", "Возврат"
        EXTEND = "extend", "Продление"
        CANCEL = "cancel", "Отмена брони"
        IMPORT = "import", "Импорт Excel"
        EXPORT = "export", "Экспорт Excel"
        CREATE = "create", "Добавление в админке"
        EDIT = "edit", "Изменение в админке"
        DELETE = "delete", "Удаление в админке"

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, verbose_name="сотрудник")
    created_at = models.DateTimeField("время", auto_now_add=True, db_index=True)
    kind = models.CharField("операция", max_length=12, choices=Kind.choices)
    target = models.CharField("объект", max_length=120)
    previous_end = models.DateTimeField("прежний срок", null=True)
    new_end = models.DateTimeField("новый срок", null=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        default_permissions = ("view",)
        verbose_name = "действие сотрудника"
        verbose_name_plural = "журнал действий сотрудников"

    @classmethod
    def record(cls, actor, kind, target, **dates):
        return cls.objects.create(actor=actor, kind=kind, target=target, **dates)

    def __str__(self):
        return f"{self.get_kind_display()} · {self.target}"
