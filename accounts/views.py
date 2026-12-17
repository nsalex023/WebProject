from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import ValidationError
from django.shortcuts import render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.functional import SimpleLazyObject

from bookings.queries import busy, outstanding


def reminders(request):
    if not request.user.is_authenticated:
        return {}

    def count():
        deadline = timezone.now() + timedelta(hours=settings.SCHOOL_REMINDER_HOURS)
        return outstanding().filter(user=request.user, end__lte=deadline).count()

    return {"reminders_count": SimpleLazyObject(count)}


class ChangeForm(PasswordChangeForm):
    def clean_new_password2(self):
        password = self.cleaned_data["new_password2"]
        if self.user.check_password(password):
            raise ValidationError("Новый пароль должен отличаться от текущего.")
        return password

    def save(self, commit=True):
        self.user.must_change_password = False
        return super().save(commit)


class ChangePassword(PasswordChangeView):
    form_class = ChangeForm
    template_name = "registration/change.html"
    success_url = reverse_lazy("profile")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Пароль изменён.")
        return response


@login_required
def profile(request):
    now = timezone.now()
    rows = outstanding().filter(user=request.user).select_related("item__resource").order_by("end")
    return render(
        request,
        "profile.html",
        {
            "active": busy(now).filter(user=request.user).count(),
            "issued": rows.count(),
            "due": rows.filter(end__lte=now + timedelta(hours=settings.SCHOOL_REMINDER_HOURS)),
            "limit": settings.SCHOOL_BOOKING_LIMIT,
            "now": now,
        },
    )
