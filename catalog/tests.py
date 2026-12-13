from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking
from books.models import Book

from .models import Item


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_school", demo=True, stdout=StringIO())
        cls.reader = User.objects.create_user("student")
        cls.book = Book.objects.get()
        cls.first = Item.objects.get(number="К-001")
        cls.second = Item.objects.get(number="К-002")

    def setUp(self):
        self.client.force_login(self.reader)

    def test_availability_includes_future_reservations_only_when_due(self):
        now = timezone.now()
        hour = timedelta(hours=1)
        Booking.objects.create(user=self.reader, item=self.first, start=now - hour, end=now + hour)
        Booking.objects.create(
            user=self.reader, item=self.second, start=now + hour, end=now + 2 * hour
        )
        response = self.client.get("/", {"q": "к-001", "category": self.book.category_id})
        self.assertContains(response, "Свободно 1 из 2")
        self.assertNotContains(response, "Ноутбук для занятий")
        self.second.state = Item.State.REPAIR
        self.second.save()
        self.assertContains(self.client.get("/books/"), "Свободно 0 из 1")
        fragment = self.client.get("/", {"available": "1"}, HTTP_HX_REQUEST="true")
        self.assertNotContains(fragment, self.book.title)
        self.assertContains(fragment, "Ноутбук для занятий")

    def test_pagination_carries_filter_and_does_not_repeat_results(self):
        for number in range(13):
            Book.objects.create(
                title=f"Учебник {number}", authors="Автор", category=self.book.category
            )
        page = self.client.get("/books/", {"q": "Учебник"})
        self.assertEqual(len(page.context["page"]), 12)
        self.assertContains(page, "page=2")
        more = self.client.get("/books/", {"q": "Учебник", "page": "2"})
        self.assertEqual(len(more.context["page"]), 1)
        self.assertNotIn(more.context["page"][0], page.context["page"])

    def test_schedule_fragment_and_reservation(self):
        start = timezone.localtime() + timedelta(hours=1)
        data = {
            "start": start.strftime("%Y-%m-%dT%H:%M"),
            "end": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
        }
        url = reverse("detail", args=[self.book.pk])
        response = self.client.get(url, data, HTTP_HX_REQUEST="true")
        self.assertNotContains(response, "<html")
        self.assertContains(response, "Забронировать", count=2)
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, 'value="' + data["start"] + '"')
        action = reverse("action", args=["reserve", self.first.pk])
        self.assertRedirects(self.client.post(action, data), "/mine/")
        self.assertRedirects(self.client.post(action, data), url)
        self.assertEqual(Booking.objects.count(), 1)
        bad = self.client.get(url, {**data, "end": data["start"]}, HTTP_HX_REQUEST="true")
        self.assertContains(bad, "Конец должен быть позже начала")
        self.assertNotContains(bad, "Забронировать")

    def test_wrong_category_and_unavailable_item(self):
        self.client.force_login(User.objects.create_superuser("manager"))
        response = self.client.post(
            "/admin/books/book/add/",
            {
                "category": Item.objects.get(number="Н-001").resource.category_id,
                "title": "Учебник",
                "authors": "Автор",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Book.objects.count(), 1)
        self.first.state = Item.State.RETIRED
        self.first.save()
        url = reverse("detail", args=[self.book.pk])
        self.assertNotContains(self.client.get(url), self.first.number)
        self.assertEqual(
            self.client.post(f"/admin/catalog/item/{self.first.pk}/delete/").status_code, 403
        )
