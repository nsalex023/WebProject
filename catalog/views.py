from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.vary import vary_on_headers

from bookings.forms import IntervalForm
from bookings.queries import busy, conflicts

from .models import Category, Item, Resource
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
def detail(request, pk):
    resource = get_object_or_404(
        Resource.objects.select_related("book", "equipment", "category"), pk=pk
    )
    now = timezone.now()
    start = now.replace(second=0, microsecond=0) + timedelta(minutes=5)
    form = IntervalForm(
        request.GET or None,
        initial={
            "start": start,
            "end": start + timedelta(hours=1),
        },
    )
    items = resource.items.filter(state=Item.State.ACTIVE).order_by("number")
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
            "items": items,
            "form": form,
            "interval": interval,
            "now": now,
        },
    )
