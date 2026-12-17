"""Обмен инвентарными карточками. Существующие экземпляры не перезаписываются."""

from io import BytesIO
from zipfile import ZipFile

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from accounts.models import StaffEvent
from books.models import Book
from equipment.models import Equipment

from .models import Category, Item

HEADERS = (
    "Тип",
    "Категория",
    "Название",
    "Номер",
    "Место",
    "Авторы",
    "ISBN",
    "Издательство",
    "Год",
    "Производитель",
    "Модель",
    "Характеристики",
    "Серийный номер",
    "Описание",
    "Состояние",
)
PERMISSIONS = [
    "catalog.view_item",
    "catalog.add_item",
    "catalog.add_category",
    "books.add_book",
    "equipment.add_equipment",
]
MAX_ROWS = 1000


def export_inventory(user, blank=False):
    if not user.has_perm("catalog.view_item"):
        raise PermissionDenied
    book = Workbook()
    sheet = book.active
    sheet.title = "Инвентарь"
    sheet.freeze_panes = "D2"
    sheet.append(HEADERS)
    for i, cell in enumerate(sheet[1], 1):
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="18584E")
        sheet.column_dimensions[get_column_letter(i)].width = 28 if i in (3, 6, 12, 14) else 19
    if not blank:
        rows = Item.objects.select_related(
            "resource__category", "resource__book", "resource__equipment"
        )
        for index, item in enumerate(rows.order_by("number").iterator(), start=2):
            card = item.resource
            fields = [
                card.category.get_kind_display(),
                card.category.name,
                card.title,
                item.number,
                item.location,
            ]
            if card.category.kind == Category.Kind.BOOK:
                fields += [
                    card.book.authors,
                    card.book.isbn,
                    card.book.publisher,
                    card.book.year,
                    "",
                    "",
                    "",
                ]
            else:
                fields += [
                    "",
                    "",
                    "",
                    "",
                    card.equipment.manufacturer,
                    card.equipment.model,
                    card.equipment.specs,
                ]
            fields += [item.serial, card.description, item.get_state_display()]
            for column, value in enumerate(fields, 1):
                cell = sheet.cell(row=index, column=column, value=value)
                if isinstance(cell.value, str):
                    cell.data_type = "s"
    sheet.auto_filter.ref = sheet.dimensions
    data = BytesIO()
    book.save(data)
    if not blank:
        StaffEvent.record(user, StaffEvent.Kind.EXPORT, f"Экземпляров — {sheet.max_row - 1}")
    return data.getvalue()


def read_rows(upload):
    if not upload.name.lower().endswith(".xlsx") or upload.size > 5 * 1024 * 1024:
        raise ValidationError("Выберите .xlsx до 5 МБ.")
    try:
        with ZipFile(upload) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 25 * 1024 * 1024:
                raise ValidationError("Слишком большой объём распакованных данных.")
        upload.seek(0)
        book = load_workbook(upload, read_only=True, keep_links=False)
        try:
            if len(book.worksheets) != 1:
                raise ValidationError("Оставьте один лист с инвентарём.")
            sheet = book.worksheets[0]
            if sheet.max_column and sheet.max_column > len(HEADERS):
                raise ValidationError("Лишние столбцы. Используйте шаблон.")
            sheet.reset_dimensions()
            rows = sheet.iter_rows(max_col=len(HEADERS))
            if tuple(c.value for c in next(rows)) != HEADERS:
                raise ValidationError("Заголовки не совпадают с шаблоном.")
            result = []
            for n, row in enumerate(rows, 2):
                if n > MAX_ROWS + 1:
                    raise ValidationError(f"Допустимо до {MAX_ROWS} строк за раз.")
                if any(c.data_type in ("f", "e") for c in row):
                    raise ValidationError(f"Строка {n}. Формулы и ошибочные значения запрещены.")
                values = [str(c.value).strip() if c.value is not None else "" for c in row]
                if any(values):
                    result.append((n, values))
        finally:
            book.close()
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError("Не удалось прочитать книгу Excel. Проверьте формат файла.") from exc
    if not result:
        raise ValidationError("В файле нет экземпляров.")
    return result


def import_row(values):
    (
        kind,
        category,
        title,
        number,
        location,
        authors,
        isbn,
        publisher,
        year,
        brand,
        model,
        specs,
        serial,
        description,
        state,
    ) = values
    types = {v.label: v.value for v in Category.Kind}
    states = {v.label: v.value for v in Item.State}
    if kind not in types or (state and state not in states):
        raise ValidationError("Неизвестный тип или состояние.")
    if not all([category, title, number, location]):
        raise ValidationError("Нужны категория, название, номер и место хранения.")
    if kind == "Книги":
        if (
            not authors
            or any((brand, model, specs))
            or (year and not (year.isdecimal() and len(year) <= 4))
        ):
            raise ValidationError("Проверьте авторов и год. Поля техники оставьте пустыми.")
        cls = Book
        fields = dict(
            authors=authors, isbn=isbn, publisher=publisher, year=int(year) if year else None
        )
    else:
        if not brand or not model or any((authors, isbn, publisher, year)):
            raise ValidationError("Проверьте производителя и модель. Поля книги оставьте пустыми.")
        cls = Equipment
        fields = dict(manufacturer=brand, model=model, specs=specs)
    cat = Category.objects.filter(kind=types[kind], name=category).first()
    if not cat:
        cat = Category(kind=types[kind], name=category)
        cat.full_clean()
        cat.save()
    fields.update(title=title, category=cat, description=description)
    card = cls.objects.filter(**fields).order_by("pk").first()
    if not card:
        card = cls(**fields)
        card.full_clean()
        card.save()
    item = Item(
        resource=card,
        number=number,
        location=location,
        serial=serial,
        state=states.get(state, Item.State.ACTIVE),
    )
    item.full_clean()
    item.save()


def import_inventory(user, upload):
    if not user.has_perms(PERMISSIONS):
        raise PermissionDenied
    rows = read_rows(upload)
    with transaction.atomic():
        for n, values in rows:
            try:
                import_row(values)
            except ValidationError as exc:
                raise ValidationError(f"Строка {n}. {exc.messages[0]} Импорт отменён.") from exc
            except IntegrityError as exc:
                raise ValidationError(f"Строка {n}. Конфликт данных. Импорт отменён.") from exc
        StaffEvent.record(user, StaffEvent.Kind.IMPORT, f"Добавлено экземпляров — {len(rows)}")
    return len(rows)
