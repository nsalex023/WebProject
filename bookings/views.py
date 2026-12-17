from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import OperationalError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.decorators.vary import vary_on_headers

from accounts.models import SchoolClass
from catalog.models import Item
from circulation.services import extend, issue, receive

from .forms import ExtendForm, IntervalForm
from .models import Booking
from .queries import history
from .services import cancel, reserve


@vary_on_headers("HX-Request")
def history_page(request, *, desk=False):
    if desk and not request.user.has_perm("circulation.manage_loans"):
        raise PermissionDenied
    statuses = {
        "ready": "Можно получить",
        "future": "Забронировано",
        "outstanding": "Все на руках",
        "issued": "Выдано",
        "overdue": "Просрочено",
        "closed": "Завершено",
    }
    # Имя получателя не должно попадать в URL и журнал запросов сервера.
    params = request.POST if desk and request.method == "POST" else request.GET
    status = params.get("status", "")
    query = params.get("q", "").strip()[:100]
    rows = history(request.user, desk, query, status, timezone.now())
    classes = SchoolClass.objects.all() if desk else []
    selected_class = params.get("school_class", "") if desk else ""
    if selected_class:
        class_id = next((c.pk for c in classes if str(c.pk) == selected_class), None)
        rows = rows.filter(user__school_class_id=class_id) if class_id else rows.none()
    page = Paginator(rows, 15).get_page(params.get("page"))
    fragment = request.headers.get("HX-Request") == "true"
    return render(
        request,
        "records.html" if fragment else "history.html",
        {
            "page": page,
            "desk": desk,
            "classes": classes,
            "selected_class": selected_class,
            "statuses": statuses,
            "status": status,
            "query": query,
        },
    )


@login_required
def mine(request):
    return history_page(request)


@login_required
@require_POST
def action(request, pk, operation):
    target = "mine"
    try:
        if operation == "reserve":
            resource = Item.objects.values_list("resource_id", flat=True).get(pk=pk)
            target = reverse("detail", args=[resource])
            form = IntervalForm(request.POST)
            if not form.is_valid():
                raise ValidationError("Проверьте даты бронирования.")
            reserve(request.user, pk, **form.cleaned_data)
            target = "mine"
            messages.success(request, "Бронь создана.")
        elif operation == "cancel":
            if request.POST.get("desk") and request.user.has_perm("circulation.manage_loans"):
                target = "desk"
            cancel(request.user, pk, request.POST.get("reason", ""))
            messages.success(request, "Бронь отменена.")
        elif operation == "extend":
            target = "desk"
            if not request.user.has_perm("circulation.manage_loans"):
                raise PermissionDenied
            form = ExtendForm(request.POST)
            if not form.is_valid():
                raise ValidationError("Укажите новый срок возврата.")
            extend(request.user, pk, form.cleaned_data["end"])
            messages.success(request, "Срок возврата продлён.")
        elif operation in ("issue", "receive"):
            target = "desk"
            if operation == "issue":
                issue(request.user, pk)
                messages.success(request, "Выдача оформлена.")
            else:
                receive(request.user, pk)
                messages.success(request, "Возврат оформлен.")
        else:
            raise Http404
    except (Booking.DoesNotExist, Item.DoesNotExist) as exc:
        raise Http404 from exc
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    except OperationalError as exc:
        if "locked" not in str(exc):
            raise
        messages.error(request, "База занята. Повторите попытку через несколько секунд.")
    return redirect(target)
