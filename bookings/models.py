from django.conf import settings
from django.db import models
from django.utils import timezone

from catalog.models import Item


class Booking(models.Model):
    item = models.ForeignKey(Item, models.PROTECT, related_name="bookings")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    start = models.DateTimeField()
    end = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, null=True, related_name="cancellations"
    )
    reason = models.CharField(max_length=250, blank=True)

    class Meta:
        indexes = [models.Index(fields=["item", "start"]), models.Index(fields=["user", "start"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end__gt=models.F("start")), name="positive_booking_duration"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(cancelled_at=None, cancelled_by=None, reason="")
                    | (
                        models.Q(cancelled_at__isnull=False, cancelled_by__isnull=False)
                        & (models.Q(cancelled_by=models.F("user")) | ~models.Q(reason=""))
                    )
                ),
                name="consistent_cancellation",
            ),
        ]

    @property
    def status(self):
        now = timezone.now()
        if self.cancelled_at:
            return "Отменено"
        if hasattr(self, "loan"):
            if self.loan.returned_at:
                return "Возвращено"
            return "Просрочено" if self.end <= now else "Выдано"
        if self.end <= now:
            return "Истекло"
        return "Можно получить" if self.start <= now else "Забронировано"

    @property
    def can_cancel(self):
        return not self.cancelled_at and not hasattr(self, "loan") and self.end > timezone.now()
