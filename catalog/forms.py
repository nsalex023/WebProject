from io import BytesIO

from django import forms
from django.utils import timezone
from PIL import Image, ImageOps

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


class ResourceForm(forms.ModelForm):
    image = forms.ImageField(
        label="Фотография или обложка", required=False, help_text="JPEG, PNG или WebP до 5 МБ."
    )
    remove_image = forms.BooleanField(label="Удалить фотографию", required=False)

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if not image:
            return None
        if image.size > 5 * 1024 * 1024 or image.image.format not in {"JPEG", "PNG", "WEBP"}:
            raise forms.ValidationError("Выберите JPEG, PNG или WebP размером до 5 МБ.")
        if image.image.width * image.image.height > 16_000_000:
            raise forms.ValidationError("Слишком большое разрешение. Допустимо до 16 мегапикселей.")
        try:
            with Image.open(image) as uploaded:
                uploaded.thumbnail((960, 960))
                photo = ImageOps.exif_transpose(uploaded).convert("RGB")
                out = BytesIO()
                photo.save(out, format="JPEG", quality=85)
                return out.getvalue()
        except (OSError, ValueError) as exc:
            raise forms.ValidationError("Не удалось обработать изображение.") from exc

    def clean(self):
        data = super().clean()
        if data.get("image") and data.get("remove_image"):
            raise forms.ValidationError("Выберите одно действие с фотографией.")
        return data
