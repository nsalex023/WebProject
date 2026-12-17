from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from accounts.models import SchoolClass, StaffEvent, User
from bookings.models import Booking
from bookings.services import cancel, reserve
from catalog.models import Item
from circulation.services import extend, issue, receive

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

    def test_class_filter_and_csrf(self):
        group = SchoolClass.objects.create(name="10Б")
        self.reader.school_class = group
        self.reader.save()
        other = SchoolClass.objects.create(name="11А")
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        self.assertContains(client.get("/desk/"), "Все классы")
        self.assertEqual(client.post("/desk/", HTTP_HX_REQUEST="true").status_code, 403)
        token = client.cookies["csrftoken"].value
        response = client.post(
            "/desk/",
            {"school_class": group.pk, "csrfmiddlewaretoken": token},
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(response, "10Б класс")
        self.assertNotContains(response, "11А")
        response = client.post("/desk/", {"school_class": other.pk, "csrfmiddlewaretoken": token})
        self.assertEqual(response.context["page"].paginator.count, 0)
        client.force_login(self.reader)
        self.assertContains(client.get("/profile/"), "10Б класс")
        self.assertContains(client.get("/mine/?status=outstanding"), "Просрочено")
        self.assertNotContains(client.get("/mine/"), "11А")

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


class ExtensionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_school", demo=True, stdout=StringIO())
        cls.staff = User.objects.create_user("worker")
        cls.staff.groups.add(Group.objects.get(name="Сотрудники"))
        cls.reader = User.objects.create_user("reader")
        cls.item = Item.objects.get(number="К-001")
        now = timezone.now()
        cls.booking = Booking.objects.create(
            user=cls.reader,
            item=cls.item,
            start=now - timedelta(minutes=2),
            end=now + timedelta(hours=1),
        )
        issue(cls.staff, cls.booking.pk)

    def test_staff_extension_and_notifications(self):
        url = f"/actions/extend/{self.booking.pk}/"
        new = self.booking.end + timedelta(days=2)
        self.client.force_login(self.reader)
        self.assertContains(self.client.get("/profile/"), "Скоро вернуть")
        self.assertEqual(self.client.post(url, {"end": new.isoformat()}).status_code, 403)
        self.assertEqual(self.client.get("/desk/statistics/").status_code, 403)
        self.client.force_login(self.staff)
        self.assertRedirects(self.client.post(url, {"end": new.isoformat()}), "/desk/")
        self.assertContains(self.client.get("/desk/statistics/"), self.item.resource.title)
        self.assertEqual(StaffEvent.objects.get(kind="extend").previous_end, self.booking.end)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.end, new)
        self.client.force_login(self.reader)
        self.assertNotContains(self.client.get("/profile/"), "Скоро вернуть")
        receive(self.staff, self.booking.pk)
        with self.assertRaises(ValidationError):
            extend(self.staff, self.booking.pk, new + timedelta(hours=1))
        self.assertEqual(StaffEvent.objects.count(), 3)

    def test_next_booking_blocks_extension(self):
        end = self.booking.end
        reserve(self.staff, self.item.pk, end, end + timedelta(hours=2))
        with self.assertRaises(ValidationError):
            extend(self.staff, self.booking.pk, end + timedelta(minutes=1))
        self.assertFalse(StaffEvent.objects.filter(kind="extend").exists())

    @override_settings(SCHOOL_BOOKING_LIMIT=2)
    def test_adjacent_windows_and_peak_limit(self):
        end = self.booking.end
        hour = timedelta(hours=1)
        second = Item.objects.get(number="К-002")
        third = Item.objects.get(number="Н-001")
        reserve(self.reader, second.pk, end, end + hour)
        reserve(self.reader, second.pk, end + hour, end + hour * 2)
        reserve(self.reader, third.pk, end, end + hour * 2)
        with self.assertRaises(ValidationError):
            extend(self.staff, self.booking.pk, end + hour)
