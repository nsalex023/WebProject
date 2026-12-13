from django import forms
from django.utils import timezone

from bookings.queries import busy

from .models import Item


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = "__all__"

    def clean_state(self):
        state = self.cleaned_data["state"]
        if self.instance.pk and state != Item.State.ACTIVE:
            # Django Admin оборачивает обработку формы изменения в транзакцию.
            item = Item.objects.select_for_update().get(pk=self.instance.pk)
            if busy(timezone.now()).filter(item=item).exists():
                raise forms.ValidationError("Сначала закройте выдачу или отмените брони.")
        return state
