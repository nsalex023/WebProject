import os
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from config.local_postgres import binary


def backup_postgres(path, config):
    # Пароль не передаём в аргументах процесса.
    env = {
        **os.environ,
        "PGDATABASE": config["NAME"],
        "PGUSER": config["USER"],
        "PGHOST": config["HOST"],
        "PGPORT": str(config["PORT"]),
    }
    if config["PASSWORD"]:
        env["PGPASSWORD"] = config["PASSWORD"]
    try:
        with path.open("wb") as stream:
            subprocess.run(
                [binary("pg_dump"), "--no-password", "--format=custom"],
                stdout=stream,
                env=env,
                check=True,
            )
        # Прочитать архив целиком, не выполняя восстановление поверх базы.
        subprocess.run(
            [binary("pg_restore"), "--exit-on-error", "--file", os.devnull, path],
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise CommandError("Не удалось создать или проверить архив PostgreSQL.") from exc


def backup_sqlite(path):
    with closing(sqlite3.connect(path)) as copy:
        connection.connection.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise CommandError("Копия не прошла проверку целостности.")
        if copy.execute("PRAGMA foreign_key_check").fetchone():
            raise CommandError("В копии обнаружены нарушенные связи.")


class Command(BaseCommand):
    help = "Создать и проверить резервную копию PostgreSQL или SQLite"

    def handle(self, *args, **options):
        connection.ensure_connection()
        directory = getattr(settings, "BACKUP_DIR", settings.BASE_DIR / "backups")
        directory.mkdir(mode=0o700, exist_ok=True)
        suffix = "dump" if connection.vendor == "postgresql" else "sqlite3"
        path = directory / f"school-{datetime.now():%Y%m%d-%H%M%S-%f}.{suffix}"
        path.touch(mode=0o600, exist_ok=False)
        complete = False
        try:
            if connection.vendor == "postgresql":
                backup_postgres(path, connection.settings_dict)
            else:
                backup_sqlite(path)
            complete = True
        finally:
            if not complete:
                path.unlink(missing_ok=True)
        self.stdout.write(f"Копия проверена и сохранена в {path}")
