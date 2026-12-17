from calendar import Calendar
from datetime import date, datetime, time, timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.vary import vary_on_headers

from catalog.models import Item, Resource

from .queries import busy


@login_required
@vary_on_headers("HX-Request")
def schedule_calendar(request, pk):
    resource = get_object_or_404(Resource, pk=pk)
    now = timezone.localtime()
    today = now.date()
    try:
        selected = date.fromisoformat(request.GET.get("date", ""))
        if not 1900 <= selected.year <= 9998:
            raise ValueError
    except ValueError:
        selected = today
    first = selected.replace(day=1)
    following = (first + timedelta(days=32)).replace(day=1)

    def midnight(day):
        return timezone.make_aware(datetime.combine(day, time.min))

    slots = list(
        busy(now)
        .filter(
            item__resource=resource, item__state=Item.State.ACTIVE, start__lt=midnight(following)
        )
        .select_related("item")
    )
    days = []
    agenda = []
    for day in Calendar().itermonthdates(first.year, first.month):
        start = midnight(day)
        end = start + timedelta(days=1)
        entries = [
            slot for slot in slots if slot.start < end and (slot.end > start or slot.end <= now)
        ]
        if day == selected and day >= today:
            agenda = entries
        days.append((day, len(entries) if day >= today else 0))
    fragment = request.headers.get("HX-Request") == "true"
    return render(
        request,
        "month.html" if fragment else "calendar.html",
        {
            "resource": resource,
            "selected": selected,
            "today": today,
            "now": now,
            "previous": first - timedelta(days=1),
            "following": following,
            "days": days,
            "agenda": agenda,
            "weekdays": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"],
        },
    )
