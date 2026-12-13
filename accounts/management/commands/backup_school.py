import sqlite3
from contextlib import closing
from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Создать и проверить резервную копию SQLite"

    def handle(self, *args, **options):
        if connection.vendor != "sqlite":
            raise CommandError(
                "Эта команда предназначена для SQLite. Для PostgreSQL используйте pg_dump."
            )
        directory = settings.BASE_DIR / "backups"
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / f"school-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3"
        connection.ensure_connection()
        path.touch(mode=0o600, exist_ok=False)
        try:
            with closing(sqlite3.connect(path)) as copy:
                connection.connection.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise CommandError("Копия не прошла проверку целостности.")
                if copy.execute("PRAGMA foreign_key_check").fetchone():
                    raise CommandError("В копии обнаружены нарушенные связи.")
        except Exception:
            path.unlink(missing_ok=True)
            raise
        self.stdout.write(f"Копия проверена и сохранена в {path}")
