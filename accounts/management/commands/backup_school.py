import os
import re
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


def rotate(current, prefix, keep):
    # Имена старых серверных копий имеют тот же формат. Чужие файлы не трогаем.
    pattern = re.compile(rf"{re.escape(prefix)}-[0-9]{{8}}-[0-9]{{6}}-[0-9]{{6}}\.dump")
    previous = sorted(
        path
        for path in current.parent.iterdir()
        if path != current
        and pattern.fullmatch(path.name)
        and not path.is_symlink()
        and path.is_file()
    )
    excess = max(0, len(previous) + 1 - keep)
    for path in previous[:excess]:
        path.unlink()
    return excess


class Command(BaseCommand):
    help = "Создать и проверить резервную копию PostgreSQL или SQLite"

    def add_arguments(self, parser):
        parser.add_argument("--before-update", action="store_true", help="Копия перед обновлением")

    def handle(self, *args, **options):
        before_update = options["before_update"]
        prefix = "school-before-update" if before_update else "school"
        key = "BACKUP_UPDATE_KEEP" if before_update else "BACKUP_KEEP"
        keep = getattr(settings, key, None)
        if keep is not None and keep < 2:
            raise CommandError("Лимит хранения должен быть не меньше двух копий.")
        connection.ensure_connection()
        directory = getattr(settings, "BACKUP_DIR", settings.BASE_DIR / "backups")
        directory.mkdir(mode=0o700, exist_ok=True)
        if keep is None:
            self.create_backup(directory, prefix)
            return

        # На Debian таймер и ручной запуск могут совпасть по времени.
        import fcntl

        with (directory / ".rotation.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            path = self.create_backup(directory, prefix)
            try:
                deleted = rotate(path, prefix, keep)
            except OSError as exc:
                raise CommandError(f"Копия сохранена, но очистка не завершена. {exc}") from exc
            self.stdout.write(f"Лимит копий — {keep}. Удалено старых архивов — {deleted}.")

    def create_backup(self, directory, prefix):
        suffix = "dump" if connection.vendor == "postgresql" else "sqlite3"
        path = directory / f"{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}.{suffix}"
        pending = path.with_suffix(".part")
        pending.touch(mode=0o600, exist_ok=False)
        try:
            if connection.vendor == "postgresql":
                backup_postgres(pending, connection.settings_dict)
            else:
                backup_sqlite(pending)
            # До завершения проверки файл не участвует в ротации.
            if path.exists():
                raise CommandError("Копия с таким именем уже существует.")
            pending.rename(path)
        finally:
            pending.unlink(missing_ok=True)
        self.stdout.write(f"Копия проверена и сохранена в {path}")
        return path
