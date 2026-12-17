from datetime import timedelta
from io import BytesIO, StringIO

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from PIL import Image

from accounts.models import StaffEvent, User
from bookings.services import reserve
from books.models import Book

from .models import Item, ResourcePhoto
from .workbook import HEADERS


def table(rows):
    buffer = BytesIO()
    book = Workbook()
    sheet = book.active
    sheet.append(HEADERS)
    for row in rows:
        sheet.append(row)
    book.save(buffer)
    return SimpleUploadedFile("inventory.xlsx", buffer.getvalue())


class CatalogFeatureTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_school", demo=True, stdout=StringIO())
        cls.staff = User.objects.create_user("operator", is_staff=True)
        cls.staff.groups.add(Group.objects.get(name="Сотрудники"))
        cls.reader = User.objects.create_user("reader")
        cls.book = Book.objects.get()
        cls.item = Item.objects.get(number="К-001")
        cls.row = ["Книги", "Литература", "Стихотворения", "К-004", "Зал", "А. А. Блок"]

    def setUp(self):
        self.client.force_login(self.staff)

    def test_excel(self):
        self.assertContains(self.client.get("/inventory/"), "Добавить из Excel")
        upload = table(
            [
                self.row,
                [
                    "Оборудование",
                    "Камеры",
                    "Камера",
                    "Ф-01",
                    "Кабинет 1",
                    "",
                    "",
                    "",
                    "",
                    "Пример",
                    "М",
                ],
            ]
        )
        self.assertRedirects(self.client.post("/inventory/", {"file": upload}), "/inventory/")
        self.assertEqual(Item.objects.count(), 5)
        self.assertTrue(StaffEvent.objects.filter(kind="import", actor=self.staff).exists())
        Item.objects.filter(pk=self.item.pk).update(location="=Название")
        response = self.client.post("/inventory/download/")
        sheet = load_workbook(BytesIO(response.content)).active
        self.assertEqual(sheet.max_row, 6)
        self.assertTrue(
            any(cell.value == "=Название" and cell.data_type == "s" for cell in sheet["E"])
        )
        self.assertEqual(StaffEvent.objects.filter(kind="export").count(), 1)
        template = self.client.post("/inventory/download/", {"template": "1"})
        self.assertEqual(load_workbook(BytesIO(template.content)).active.max_row, 1)
        self.assertEqual(self.client.get("/inventory/download/").status_code, 405)

    def test_atomic_import(self):
        for other in [self.row, ["Книги", "Книги", "=Название", "К-005", "Зал", "Тест"]]:
            response = self.client.post("/inventory/", {"file": table([self.row, other])})
            self.assertContains(response, "Строка 3")
            self.assertEqual(Item.objects.count(), 3)
            self.assertEqual(Book.objects.count(), 1)
        response = self.client.post("/inventory/", {"file": SimpleUploadedFile("bad.xlsx", b"bad")})
        self.assertContains(response, "Не удалось прочитать")
        self.assertFalse(StaffEvent.objects.filter(kind="import").exists())

    def test_photo(self):
        stream = BytesIO()
        Image.new("RGB", (1024, 500), "blue").save(stream, "PNG")
        data = {
            "title": self.book.title,
            "authors": self.book.authors,
            "category": self.book.category_id,
        }
        url = f"/admin/books/book/{self.book.pk}/change/"
        response = self.client.post(
            url, {**data, "image": SimpleUploadedFile("test.png", stream.getvalue())}
        )
        self.assertEqual(response.status_code, 302)
        path = f"/resources/{self.book.pk}/photo/"
        self.assertContains(self.client.get("/books/"), path)
        with Image.open(BytesIO(self.client.get(path).content)) as img:
            self.assertEqual(img.format, "JPEG")
            self.assertLessEqual(img.width, 960)
        self.client.post(url, {**data, "image": SimpleUploadedFile("bad.png", b"bad")})
        self.assertTrue(ResourcePhoto.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(path).status_code, 302)
        self.client.force_login(self.staff)
        self.client.post(url, {**data, "remove_image": "on"})
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_qr_and_permissions(self):
        url = f"/inventory/qr/{self.item.pk}/"
        self.assertEqual(self.client.get(url).content[:8], b"\x89PNG\r\n\x1a\n")
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(url).status_code, 403)
        response = self.client.get(f"/items/{self.item.pk}/")
        self.assertContains(response, "К-001")
        self.assertNotContains(response, "К-002")
        self.assertEqual(self.client.post("/inventory/download/").status_code, 403)
        self.assertEqual(
            self.client.post("/inventory/", {"file": table([self.row])}).status_code, 403
        )

    def test_calendar(self):
        start = timezone.localtime() + timedelta(days=2)
        reserve(self.reader, self.item.pk, start, start + timedelta(hours=1))
        path = f"/resources/{self.book.pk}/calendar/"
        params = {"date": start.date().isoformat()}
        for fragment in (False, True):
            response = self.client.get(path, params, HTTP_HX_REQUEST=str(fragment).lower())
            self.assertContains(response, self.item.number)
            self.assertNotContains(response, self.reader.username)
            self.assertEqual(b"<html" in response.content, not fragment)
        self.assertContains(
            self.client.get(f"/resources/{self.book.pk}/", params), params["date"] + "T09:00"
        )
        self.client.logout()
        self.assertEqual(self.client.get(path).status_code, 302)
