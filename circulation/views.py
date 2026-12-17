from datetime import timedelta

from django.contrib.auth.decorators import login_required, permission_required
from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone

from bookings.models import Booking
from bookings.queries import outstanding
from bookings.views import history_page

from .models import Loan


@login_required
def desk(request):
    return history_page(request, desk=True)


@login_required
@permission_required("circulation.manage_loans", raise_exception=True)
def statistics(request):
    now = timezone.now()
    period = request.GET.get("period", "30")
    days = {"7": 7, "30": 30, "90": 90, "all": None}.get(period, 30)
    issued = Loan.objects.all()
    bookings = Booking.objects.filter(cancelled_at=None)
    if days:
        since = now - timedelta(days=days)
        issued = issued.filter(issued_at__gte=since)
        bookings = bookings.filter(created_at__gte=since)
    popular = list(
        issued.values("booking__item__resource_id", "booking__item__resource__title")
        .annotate(uses=Count("pk"))
        .order_by("-uses", "booking__item__resource_id")[:10]
    )
    return render(
        request,
        "statistics.html",
        {
            "period": period,
            "issued": issued.count(),
            "bookings": bookings.count(),
            "on_loan": outstanding().count(),
            "overdue": outstanding().filter(end__lte=now).count(),
            "popular": popular,
            "maximum": popular[0]["uses"] if popular else 1,
            "categories": issued.values(
                "booking__item__resource__category__name", "booking__item__resource__category__kind"
            )
            .annotate(uses=Count("pk"))
            .order_by("-uses"),
        },
    )
