from datetime import date, datetime, time, timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Prefetch
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.vary import vary_on_headers

from bookings.forms import IntervalForm
from bookings.queries import busy, conflicts

from .models import Category, Item, Resource, ResourcePhoto
from .queries import catalog_cards


@login_required
@vary_on_headers("HX-Request")
def catalog(request, kind=None):
    query = request.GET.get("q", "").strip()[:100]
    categories = Category.objects.order_by("name")
    if kind:
        categories = categories.filter(kind=kind)
    selected = request.GET.get("category", "")
    category = next((c.pk for c in categories if str(c.pk) == selected), None)
    available = request.GET.get("available") == "1"
    cards = catalog_cards(kind, category, query, available)
    page = Paginator(cards, 12).get_page(request.GET.get("page"))
    fragment = request.headers.get("HX-Request") == "true"
    return render(
        request,
        "results.html" if fragment else "catalog.html",
        {
            "page": page,
            "query": query,
            "kind": kind,
            "categories": categories,
            "kinds": Category.Kind.choices,
            "category": category,
            "available": available,
        },
    )


@login_required
@vary_on_headers("HX-Request")
def detail(request, pk=None, item_id=None):
    item = None
    if item_id is not None:
        item = get_object_or_404(Item, pk=item_id)
        pk = item.resource_id
    resource = get_object_or_404(
        Resource.objects.select_related("book", "equipment", "category").annotate(
            has_photo=Exists(ResourcePhoto.objects.filter(resource_id=OuterRef("pk")))
        ),
        pk=pk,
    )
    now = timezone.now()
    start = timezone.localtime(now).replace(second=0, microsecond=0) + timedelta(minutes=5)
    if "date" in request.GET:
        try:
            day = date.fromisoformat(request.GET["date"])
            if timezone.localdate() < day and day.year < 9999:
                start = timezone.make_aware(datetime.combine(day, time(9)))
        except ValueError:
            pass
    form = IntervalForm(
        request.GET if "start" in request.GET or "end" in request.GET else None,
        initial={
            "start": start,
            "end": start + timedelta(hours=1),
        },
    )
    items = resource.items.filter(state=Item.State.ACTIVE).order_by("number")
    if item:
        items = items.filter(pk=item.pk)
    interval = None
    if form.is_valid():
        interval = form.cleaned_data
        if interval["start"] < now.replace(second=0, microsecond=0):
            form.add_error("start", "Начало уже прошло.")
            interval = None
        else:
            occupied = conflicts(interval["start"], interval["end"], now)
            items = items.exclude(pk__in=occupied.values("item_id"))
    items = items.prefetch_related(Prefetch("bookings", queryset=busy(now), to_attr="slots"))
    fragment = request.headers.get("HX-Request") == "true"
    return render(
        request,
        "schedule.html" if fragment else "detail.html",
        {
            "resource": resource,
            "selected_item": item,
            "items": items,
            "form": form,
            "interval": interval,
            "now": now,
        },
    )
