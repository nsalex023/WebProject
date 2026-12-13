from django.db import models

from catalog.models import Resource


class Equipment(Resource):
    manufacturer = models.CharField("производитель", max_length=120)
    model = models.CharField("модель", max_length=120)
    specs = models.TextField("характеристики", blank=True)

    class Meta:
        verbose_name = "оборудование"
        verbose_name_plural = "оборудование"
