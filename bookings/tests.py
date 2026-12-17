from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from catalog.forms import ItemForm
from catalog.models import Item
from circulation.models import Loan
from circulation.services import extend, issue, receive

from .models import Booking
from .services import cancel, reserve


class SchoolTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_school", demo=True)
        cls.reader = User.objects.create_user("reader", password="Example.test93")
        cls.other = User.objects.create_user("other")
        cls.staff = User.objects.create_user("operator", is_staff=True)
        cls.staff.groups.add(Group.objects.get(name="Сотрудники"))
        cls.item = Item.objects.get(number="К-001")

    def setUp(self):
        self.client.force_login(self.reader)
        self.start = timezone.now() + timedelta(hours=1)
        self.end = self.start + timedelta(hours=1)

    def active_booking(self, item=None):
        return Booking.objects.create(
            user=self.reader,
            item=item or self.item,
            start=timezone.now() - timedelta(minutes=10),
            end=self.end,
        )

    def test_login_and_permissions(self):
        self.client.logout()
        self.assertRedirects(self.client.get("/"), "/login/?next=/")
        self.assertContains(self.client.get("/login/"), "Вход в систему")
        self.assertRedirects(
            self.client.post(
                "/login/",
                {
                    "username": "reader",
                    "password": "Example.test93",
                },
            ),
            "/",
        )
        self.assertEqual(self.client.get("/desk/").status_code, 403)
        self.assertEqual(self.client.get("/actions/cancel/1/").status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.reader)
        self.assertEqual(client.post("/actions/cancel/1/").status_code, 403)

    def test_search_and_fragment(self):
        response = self.client.get("/books/", {"q": "пУшКиН"}, HTTP_HX_REQUEST="true")
        self.assertContains(response, "Капитанская дочка")
        self.assertNotContains(response, "<html")
        self.assertNotContains(response, "Ноутбук")
        self.assertContains(self.client.get("/equipment/?q=ideapad"), "Ноутбук")

    def test_available_copy_and_privacy(self):
        booking = reserve(self.other, self.item.pk, self.start, self.end)
        url = reverse("detail", args=[self.item.resource_id])
        response = self.client.get(url)
        self.assertContains(response, "Занято")
        self.assertNotContains(response, self.other.username)
        data = {"start": self.start.isoformat(), "end": self.end.isoformat()}
        response = self.client.get(url, data)
        self.assertContains(response, "К-002")
        self.assertNotContains(response, "К-001")
        self.assertNotContains(self.client.get("/mine/"), "К-001")
        self.assertEqual(self.client.post(f"/actions/cancel/{booking.pk}/").status_code, 403)
        self.assertEqual(self.client.post(f"/actions/issue/{booking.pk}/").status_code, 403)
        item = Item.objects.get(number="К-002")
        self.assertRedirects(self.client.post(f"/actions/reserve/{item.pk}/", data), "/mine/")
        self.assertTrue(Booking.objects.filter(user=self.reader, item=item).exists())

    def test_overlap_cancel_and_boundaries(self):
        booking = reserve(self.reader, self.item.pk, self.start, self.end)
        with self.assertRaises(ValidationError):
            reserve(self.other, self.item.pk, self.start, self.end)
        with self.assertRaises(ValidationError):
            reserve(self.other, self.item.pk, self.end, self.end)
        reserve(self.other, self.item.pk, self.end, self.end + timedelta(hours=1))
        with self.assertRaises(ValidationError):
            cancel(self.staff, booking.pk)
        cancel(self.reader, booking.pk)
        reserve(self.other, self.item.pk, self.start, self.end)

    def test_lifecycle(self):
        self.client.force_login(self.staff)
        for item in (self.item, Item.objects.get(number="Н-001")):
            booking = self.active_booking(item)
            self.assertContains(self.client.get("/desk/"), "Выдать")
            self.assertRedirects(self.client.post(f"/actions/issue/{booking.pk}/"), "/desk/")
            self.assertTrue(Loan.objects.filter(booking=booking).exists())
            with self.assertRaises(ValidationError):
                issue(self.staff, booking.pk)
            with self.assertRaises(ValidationError):
                cancel(self.reader, booking.pk)
            self.assertRedirects(self.client.post(f"/actions/receive/{booking.pk}/"), "/desk/")
            with self.assertRaises(ValidationError):
                receive(self.staff, booking.pk)
            reserve(self.reader, item.pk, self.start, self.end)

    def test_overdue_blocks_issue_and_reservation(self):
        previous = self.active_booking()
        now = timezone.now()
        previous.start = now - timedelta(days=2)
        previous.end = now - timedelta(days=1)
        previous.save()
        Loan.objects.create(booking=previous, issued_by=self.staff, issued_at=previous.start)
        following = self.active_booking()
        with self.assertRaises(ValidationError):
            issue(self.staff, following.pk)
        with self.assertRaises(ValidationError):
            reserve(self.reader, self.item.pk, self.end, self.end + timedelta(hours=1))
        self.client.force_login(self.staff)
        self.assertContains(self.client.get("/desk/"), "Конфликт")
        receive(self.staff, previous.pk)
        issue(self.staff, following.pk)

    def test_inventory(self):
        self.active_booking()
        form = ItemForm(
            instance=self.item,
            data={
                "state": "repair",
                "number": self.item.number,
                "location": "Зал",
                "resource": self.item.resource_id,
            },
        )
        self.assertIn("state", form.errors)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Item.objects.create(number=self.item.number, resource=self.item.resource)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get("/admin/books/book/add/").status_code, 200)
        self.assertEqual(self.client.get("/admin/accounts/user/").status_code, 403)


class RaceTests(TransactionTestCase):
    def setUp(self):
        call_command("setup_school", demo=True)
        self.item = Item.objects.get(number="К-001")
        self.users = [User.objects.create_user(name) for name in ("first", "second")]

    def assert_one_winner(self, operation):
        barrier = Barrier(2)

        def compete(user):
            try:
                barrier.wait(timeout=5)
                operation(user)
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(compete, self.users), [True, False])

    def test_only_one_reservation_wins(self):
        start = timezone.now() + timedelta(minutes=5)
        self.assert_one_winner(
            lambda user: reserve(user, self.item.pk, start, start + timedelta(hours=1))
        )
        self.assertEqual(Booking.objects.count(), 1)

    def test_extension_and_new_booking_compete_for_same_period(self):
        staff, reader = self.users
        staff.groups.add(Group.objects.get(name="Сотрудники"))
        now = timezone.now()
        end = now + timedelta(hours=1)
        later = end + timedelta(hours=1)
        current = Booking.objects.create(
            item=self.item, user=reader, start=now - timedelta(minutes=5), end=end
        )
        issue(staff, current.pk)

        def compete(user):
            if user.pk == staff.pk:
                extend(user, current.pk, later)
            else:
                reserve(user, self.item.pk, end, later)

        self.assert_one_winner(compete)
        self.assertEqual(Booking.objects.filter(item=self.item, end=later).count(), 1)

    def test_simultaneous_issue_and_return(self):
        staff = Group.objects.get(name="Сотрудники")
        for user in self.users:
            user.groups.add(staff)
        now = timezone.now()
        booking = Booking.objects.create(
            item=self.item,
            user=User.objects.create_user("reader"),
            start=now - timedelta(minutes=2),
            end=now + timedelta(hours=1),
        )
        self.assert_one_winner(lambda user: issue(user, booking.pk))
        self.assertEqual(Loan.objects.count(), 1)
        self.assert_one_winner(lambda user: receive(user, booking.pk))
        self.assertIsNotNone(Loan.objects.get().returned_at)


@override_settings(SCHOOL_BOOKING_LIMIT=1)
class LimitRaceTests(TransactionTestCase):
    def test_same_user_different_copies(self):
        call_command("setup_school", demo=True)
        reader = User.objects.create_user("reader")
        items = list(Item.objects.values_list("pk", flat=True)[:2])
        start = timezone.now() + timedelta(minutes=10)
        barrier = Barrier(2)

        def compete(item):
            try:
                barrier.wait(timeout=5)
                reserve(reader, item, start, start + timedelta(hours=1))
                return True
            except ValidationError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(compete, items), [True, False])
        self.assertEqual(Booking.objects.count(), 1)
