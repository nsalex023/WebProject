from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking
from bookings.services import cancel
from catalog.models import Item

from .models import Loan


class DeskTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_school", demo=True, stdout=StringIO())
        cls.reader = User.objects.create_user("student", last_name="Школьников")
        cls.staff = User.objects.create_user("operator")
        cls.staff.groups.add(Group.objects.get(name="Сотрудники"))
        cls.item = Item.objects.get(number="К-001")
        now = timezone.now()
        hour = timedelta(hours=1)
        cls.future = Booking.objects.create(
            user=cls.reader, item=cls.item, start=now + hour, end=now + 2 * hour
        )
        cls.late = Booking.objects.create(
            user=cls.reader, item=cls.item, start=now - 2 * hour, end=now - hour
        )
        Loan.objects.create(booking=cls.late, issued_by=cls.staff, issued_at=cls.late.start)

    def test_desk_search_and_overdue(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            "/desk/", {"q": "шКОЛ", "status": "overdue"}, HTTP_HX_REQUEST="true"
        )
        self.assertNotContains(response, "<html")
        self.assertContains(response, "Принять возврат")
        self.assertEqual(list(response.context["page"]), [self.late])
        response = self.client.get("/desk/?status=future")
        self.assertContains(response, 'method="post" hx-post="/desk/"')
        self.assertEqual(list(response.context["page"]), [self.future])
        self.assertNotContains(response, "Принять возврат")

    def test_personal_history_and_permissions(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post("/desk/", HTTP_HX_REQUEST="true").status_code, 403)
        self.assertEqual(self.client.post(f"/actions/receive/{self.late.pk}/").status_code, 403)
        self.assertNotContains(self.client.get("/mine/?status=overdue"), "Принять возврат")
        self.assertNotContains(self.client.get("/mine/"), "Школьников")
        self.assertNotContains(self.client.get("/books/?available=1&q=К-001"), "Свободно 2 из 2")

    def test_cancellation_record(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Booking.objects.filter(pk=self.future.pk).update(
                cancelled_at=timezone.now(), cancelled_by=self.staff
            )
        cancel(self.staff, self.future.pk, "Проверка фонда")
        self.client.force_login(self.reader)
        response = self.client.get("/mine/?status=closed")
        self.assertContains(response, "Проверка фонда")
        self.assertEqual(list(response.context["page"]), [self.future])
