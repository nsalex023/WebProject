import re

from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from bookings.queries import busy

from .models import Item, Resource, ResourcePhoto


def catalog_cards(kind, category, query, available):
    cards = Resource.objects.select_related("category", "book", "equipment")
    if kind:
        cards = cards.filter(category__kind=kind)
    if category:
        cards = cards.filter(category_id=category)
    if query:
        # В SQLite регистронезависимый LIKE не учитывает кириллицу.
        pattern = re.escape(query)
        inventory = Item.objects.filter(number__iregex=pattern).values("resource_id")
        cards = cards.filter(
            Q(title__iregex=pattern)
            | Q(book__authors__iregex=pattern)
            | Q(book__isbn__iregex=pattern)
            | Q(equipment__manufacturer__iregex=pattern)
            | Q(equipment__model__iregex=pattern)
            | Q(pk__in=inventory)
        )
    now = timezone.now()
    occupied = busy(now).filter(start__lte=now).order_by().values("item_id")
    active = Q(items__state=Item.State.ACTIVE)
    cards = cards.annotate(
        has_photo=Exists(ResourcePhoto.objects.filter(resource_id=OuterRef("pk"))),
        total=Count("items", filter=active),
        free=Count("items", filter=active & ~Q(items__pk__in=occupied)),
    )
    if available:
        cards = cards.filter(free__gt=0)
    return cards.order_by("title", "pk")
