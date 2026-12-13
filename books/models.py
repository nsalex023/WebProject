from django.db import models

from catalog.models import Resource


class Book(Resource):
    authors = models.CharField("авторы", max_length=250)
    isbn = models.CharField("ISBN", max_length=20, blank=True)
    publisher = models.CharField("издательство", max_length=120, blank=True)
    year = models.PositiveSmallIntegerField("год", null=True, blank=True)

    class Meta:
        verbose_name = "книга"
        verbose_name_plural = "книги"
