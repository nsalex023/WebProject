from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import StaffEvent, User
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
    check_limit(user.pk, start, end, now)
    return Booking.objects.create(user=user, item=item, start=start, end=end)


@transaction.atomic
def cancel(user, pk, reason=""):
    _, booking = locked_booking(pk)
    if not user.is_authenticated or not user.is_active:
        raise PermissionDenied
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
    if user.has_perm("circulation.manage_loans"):
        StaffEvent.record(user, StaffEvent.Kind.CANCEL, f"Бронь №{booking.pk}")


def check_limit(user_id, start, end, now, exclude=None):
    # Под блокировкой получателя считаем пик одновременных броней.
    User.objects.select_for_update().get(pk=user_id)
    rows = conflicts(start, end, now).filter(user_id=user_id).exclude(pk=exclude)
    events = []
    for left, right in rows.values_list("start", "end"):
        events.append((max(left, start), 1))
        events.append((min(right, end) if right > now else end, -1))
    count = 0
    # Для смежных интервалов конец (-1) обрабатывается раньше начала (+1).
    for _, delta in sorted(events):
        count += delta
        if count >= settings.SCHOOL_BOOKING_LIMIT:
            raise ValidationError(
                f"Превышен лимит одновременных броней ({settings.SCHOOL_BOOKING_LIMIT})."
            )
