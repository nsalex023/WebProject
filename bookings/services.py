from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from catalog.models import Item

from .models import Booking
from .queries import conflicts


def locked_booking(pk):
    # Все операции сначала блокируют экземпляр, затем читают актуальную бронь.
    item_id = Booking.objects.values_list("item_id", flat=True).get(pk=pk)
    item = Item.objects.select_for_update().get(pk=item_id)
    return item, Booking.objects.get(pk=pk)


@transaction.atomic
def reserve(user, item_id, start, end):
    if not user.is_authenticated or not user.is_active:
        raise PermissionDenied
    item = Item.objects.select_for_update().get(pk=item_id)
    now = timezone.now()
    if start < now.replace(second=0, microsecond=0) or end <= max(start, now):
        raise ValidationError("Проверьте начало и конец бронирования.")
    if item.state != Item.State.ACTIVE or conflicts(start, end, now).filter(item=item).exists():
        raise ValidationError("Экземпляр недоступен. Выберите другой экземпляр или время.")
    return Booking.objects.create(user=user, item=item, start=start, end=end)


@transaction.atomic
def cancel(user, pk, reason=""):
    _, booking = locked_booking(pk)
    if user.pk != booking.user_id:
        if not user.has_perm("circulation.manage_loans"):
            raise PermissionDenied
        if not reason.strip():
            raise ValidationError("Укажите причину отмены.")
    if not booking.can_cancel or len(reason) > 250:
        raise ValidationError("Отмена невозможна. Проверьте бронь и длину причины.")
    booking.cancelled_at = timezone.now()
    booking.cancelled_by = user
    booking.reason = reason.strip()
    booking.save(update_fields=["cancelled_at", "cancelled_by", "reason"])
