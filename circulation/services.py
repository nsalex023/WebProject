from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from bookings.queries import outstanding
from bookings.services import locked_booking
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
    return Loan.objects.create(booking=booking, issued_at=now, issued_by=user)


@transaction.atomic
def receive(user, pk):
    if not user.has_perm("circulation.manage_loans"):
        raise PermissionDenied
    _, booking = locked_booking(pk)
    if not hasattr(booking, "loan") or booking.loan.returned_at:
        raise ValidationError("Нет открытой выдачи.")
    loan = booking.loan
    loan.received_by = user
    loan.returned_at = timezone.now()
    loan.save(update_fields=["received_by", "returned_at"])
