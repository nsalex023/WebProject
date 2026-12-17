from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import StaffEvent
from bookings.queries import conflicts, outstanding
from bookings.services import check_limit, locked_booking
from catalog.models import Item

from .models import Loan


@transaction.atomic
def issue(user, pk):
    if not user.has_perm("circulation.manage_loans"):
        raise PermissionDenied
    item, booking = locked_booking(pk)
    now = timezone.now()
    if (
        item.state != Item.State.ACTIVE
        or not booking.user.is_active
        or not booking.start <= now < booking.end
        or booking.cancelled_at
        or hasattr(booking, "loan")
        or outstanding().filter(item=item).exists()
    ):
        raise ValidationError("Выдача невозможна. Проверьте срок и доступность экземпляра.")
    StaffEvent.record(user, StaffEvent.Kind.ISSUE, f"Бронь №{pk} · {item.number}")
    return Loan.objects.create(booking=booking, issued_at=now, issued_by=user)


@transaction.atomic
def receive(user, pk):
    if not user.has_perm("circulation.manage_loans"):
        raise PermissionDenied
    item, booking = locked_booking(pk)
    if not hasattr(booking, "loan") or booking.loan.returned_at:
        raise ValidationError("Нет открытой выдачи.")
    loan = booking.loan
    loan.received_by = user
    loan.returned_at = timezone.now()
    loan.save(update_fields=["received_by", "returned_at"])
    StaffEvent.record(user, StaffEvent.Kind.RETURN, f"Бронь №{pk} · {item.number}")


@transaction.atomic
def extend(user, pk, new_end):
    if not user.has_perm("circulation.manage_loans"):
        raise PermissionDenied
    item, booking = locked_booking(pk)
    now = timezone.now()
    if not hasattr(booking, "loan") or booking.loan.returned_at or booking.end <= now:
        raise ValidationError(
            "Продлить можно только действующую выдачу до наступления срока возврата."
        )
    if new_end <= booking.end:
        raise ValidationError("Укажите более поздний срок.")
    if conflicts(booking.end, new_end, now).filter(item=item).exclude(pk=pk).exists():
        raise ValidationError("На это время уже есть другая бронь.")
    check_limit(booking.user_id, booking.end, new_end, now, exclude=pk)
    StaffEvent.record(
        user,
        StaffEvent.Kind.EXTEND,
        f"Бронь №{pk} · {item.number}",
        previous_end=booking.end,
        new_end=new_end,
    )
    booking.end = new_end
    booking.save(update_fields=["end"])
