from django.conf import settings
from django.db import models

from bookings.models import Booking


class Loan(models.Model):
    booking = models.OneToOneField(Booking, models.PROTECT)
    issued_at = models.DateTimeField()
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    returned_at = models.DateTimeField(null=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, null=True, related_name="returns"
    )

    class Meta:
        permissions = [("manage_loans", "Оформление выдачи и возврата")]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(returned_at=None, received_by=None)
                    | models.Q(
                        returned_at__isnull=False,
                        received_by__isnull=False,
                        returned_at__gte=models.F("issued_at"),
                    )
                ),
                name="consistent_return",
            )
        ]
