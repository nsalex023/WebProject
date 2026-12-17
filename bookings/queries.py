import re

from django.db.models import Exists, OuterRef, Q

from .models import Booking


def outstanding():
    return Booking.objects.filter(loan__isnull=False, loan__returned_at=None)


def busy(now):
    return Booking.objects.filter(
        Q(cancelled_at=None, loan__isnull=True, end__gt=now)
        | Q(loan__isnull=False, loan__returned_at=None)
    ).order_by("start")


def conflicts(start, end, now):
    return busy(now).filter(Q(start__lt=end, end__gt=start) | Q(end__lte=now))


def history(user, desk, query, status, now):
    rows = Booking.objects.select_related("item__resource", "loan")
    if desk:
        rows = rows.select_related(
            "user__school_class", "loan__issued_by", "loan__received_by", "cancelled_by"
        ).annotate(blocked=Exists(outstanding().filter(item_id=OuterRef("item_id"))))
    else:
        rows = rows.filter(user=user)
    if query:
        pattern = re.escape(query)
        match = Q(item__resource__title__iregex=pattern) | Q(item__number__iregex=pattern)
        if desk:
            match |= (
                Q(user__username__iregex=pattern)
                | Q(user__school_class__name__iregex=pattern)
                | Q(user__first_name__iregex=pattern)
                | Q(user__last_name__iregex=pattern)
            )
        rows = rows.filter(match)

    waiting = Q(cancelled_at=None, loan__isnull=True, end__gt=now)
    issued = Q(loan__isnull=False, loan__returned_at=None)
    filters = {
        "ready": waiting & Q(start__lte=now),
        "future": waiting & Q(start__gt=now),
        "outstanding": issued,
        "issued": issued & Q(end__gt=now),
        "overdue": issued & Q(end__lte=now),
        "closed": ~(waiting | issued),
    }
    if status in filters:
        rows = rows.filter(filters[status])
    if status in ("ready", "future", "outstanding", "issued", "overdue"):
        return rows.order_by("start" if status == "future" else "end", "pk")
    return rows.order_by("-start", "-pk")
