from django import forms


class IntervalForm(forms.Form):
    start = forms.DateTimeField(
        label="Начало",
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )
    end = forms.DateTimeField(
        label="Возврат до",
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["end"] <= data["start"]:
            raise forms.ValidationError("Конец должен быть позже начала.")
        return data


class ExtendForm(forms.Form):
    end = forms.DateTimeField(label="Новый срок возврата")
