from django.core.exceptions import ValidationError
from django.db import models


class Category(models.Model):
    class Kind(models.TextChoices):
        BOOK = "book", "Книги"
        EQUIPMENT = "equipment", "Оборудование"

    name = models.CharField("название", max_length=100)
    kind = models.CharField("тип", max_length=12, choices=Kind.choices)

    class Meta:
        verbose_name = "категория"
        verbose_name_plural = "категории"
        constraints = [models.UniqueConstraint(fields=["name", "kind"], name="unique_category")]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.name}"


class Resource(models.Model):
    title = models.CharField("название", max_length=180)
    description = models.TextField("описание", blank=True)
    category = models.ForeignKey(Category, models.PROTECT, verbose_name="категория")

    def clean(self):
        if self.category_id and self.category.kind != self._meta.model_name:
            raise ValidationError({"category": "Выберите категорию нужного типа."})

    def __str__(self):
        return self.title


class Item(models.Model):
    class State(models.TextChoices):
        ACTIVE = "active", "В эксплуатации"
        REPAIR = "repair", "На ремонте"
        RETIRED = "retired", "Списан"

    resource = models.ForeignKey(
        Resource, models.PROTECT, related_name="items", verbose_name="карточка"
    )
    number = models.CharField("инвентарный номер", unique=True, max_length=60)
    location = models.CharField("место хранения", max_length=120)
    serial = models.CharField("серийный номер", max_length=100, blank=True)
    state = models.CharField(
        "состояние", max_length=12, choices=State.choices, default=State.ACTIVE
    )

    class Meta:
        verbose_name = "экземпляр"
        verbose_name_plural = "экземпляры"

    def __str__(self):
        return f"{self.number} · {self.resource}"


class ResourcePhoto(models.Model):
    resource = models.OneToOneField(
        Resource, models.CASCADE, primary_key=True, related_name="photo"
    )
    jpeg = models.BinaryField()
