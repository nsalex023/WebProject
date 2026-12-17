from io import BytesIO

import qrcode
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from .models import Item, ResourcePhoto
from .workbook import PERMISSIONS, export_inventory, import_inventory


class UploadForm(forms.Form):
    file = forms.FileField(label="Таблица Excel", widget=forms.FileInput(attrs={"accept": ".xlsx"}))


@login_required
@permission_required("catalog.view_item", raise_exception=True)
def inventory(request):
    form = UploadForm()
    if request.method == "POST":
        if not request.user.has_perms(PERMISSIONS):
            raise PermissionDenied
        form = UploadForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                total = import_inventory(request.user, form.cleaned_data["file"])
            except ValidationError as exc:
                form.add_error("file", exc)
            else:
                messages.success(request, f"Добавлено экземпляров — {total}.")
                return redirect("inventory")
    rows = Item.objects.select_related("resource").order_by("number")
    query = request.GET.get("q", "").strip()[:60]
    if query:
        rows = rows.filter(number__icontains=query)
    return render(
        request,
        "inventory.html",
        {
            "form": form,
            "can_import": request.user.has_perms(PERMISSIONS),
            "page": Paginator(rows, 12).get_page(request.GET.get("page")),
            "query": query,
        },
    )


@login_required
@permission_required("catalog.view_item", raise_exception=True)
@require_POST
def download(request):
    blank = request.POST.get("template") == "1"
    result = HttpResponse(
        export_inventory(request.user, blank),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    name = "template" if blank else "inventory"
    result["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
    return result


@login_required
@require_safe
def picture(request, pk):
    photo = get_object_or_404(ResourcePhoto, pk=pk)
    return HttpResponse(bytes(photo.jpeg), content_type="image/jpeg")


@login_required
@permission_required("catalog.view_item", raise_exception=True)
@require_safe
def qr(request, pk):
    item = get_object_or_404(Item, pk=pk)
    url = request.build_absolute_uri(reverse("item", args=[item.pk]))
    out = BytesIO()
    qrcode.make(url, box_size=6, border=4).save(out, format="PNG")
    return HttpResponse(out.getvalue(), content_type="image/png")
