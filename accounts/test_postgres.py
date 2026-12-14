import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipIf, skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase

from accounts.management.commands.backup_school import backup_postgres
from config import local_postgres


class LocalPostgresTests(SimpleTestCase):
    def test_external_database_is_not_managed(self):
        for db in ({}, {"HOST": "127.0.0.1"}):
            with (
                patch.object(local_postgres, "DATABASES", {"default": db}),
                patch.object(local_postgres, "LOCAL_POSTGRES", False),
                patch.object(local_postgres, "binary") as binary,
            ):
                local_postgres.manage("start")
                local_postgres.manage("stop")
                binary.assert_not_called()

    def test_do_not_shadow_existing_sqlite(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "db.sqlite3").touch()
            with patch.object(local_postgres, "BASE_DIR", base):
                with self.assertRaisesRegex(SystemExit, "SQLite"):
                    local_postgres.initialize("tester")

    @skipIf(os.name == "nt", "Проверка Unix-сокета")
    def test_local_cluster_uses_private_socket(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            data.mkdir()
            (data / "PG_VERSION").write_text("18")
            config = {
                "NAME": "school",
                "USER": "school_app",
                "PORT": 55432,
                "HOST": str(root / "run"),
            }
            with (
                patch.multiple(
                    local_postgres,
                    LOCAL_POSTGRES=True,
                    ROOT=root,
                    DATA=data,
                    SOCKET=root / "run",
                    DATABASES={"default": config},
                ),
                patch.object(local_postgres, "binary", return_value="pg_ctl"),
                patch("config.local_postgres.os.umask"),
                patch("config.local_postgres.subprocess.run") as run,
            ):
                run.return_value.returncode = 3
                local_postgres.manage("start")
                args = run.call_args.args[0]
                self.assertEqual(args[-1], "start")
                self.assertIn("listen_addresses= ", args[-2])
                self.assertIn(str(root / "run"), args[-2])
                run.return_value.returncode = 0
                run.reset_mock()
                local_postgres.manage("start")
                self.assertEqual(run.call_count, 1)

    def test_backup_failure(self):
        config = {
            "NAME": "demo",
            "USER": "school_app",
            "PORT": 55432,
            "HOST": "/tmp",
            "PASSWORD": "",
        }
        with (
            TemporaryDirectory() as directory,
            patch(
                "accounts.management.commands.backup_school.binary", side_effect=lambda name: name
            ),
            patch("accounts.management.commands.backup_school.subprocess.run") as run,
        ):
            run.side_effect = subprocess.CalledProcessError(1, "pg_dump")
            with self.assertRaises(CommandError):
                backup_postgres(Path(directory) / "example.dump", config)


@skipUnless(connection.vendor == "postgresql", "Требуется PostgreSQL")
class PostgreSQLBackupTests(TransactionTestCase):
    def test_dump_can_be_read(self):
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            call_command("backup_school")
            (path,) = (Path(directory) / "backups").glob("*.dump")
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o077, 0)
            with path.open("rb") as stream:
                self.assertEqual(stream.read(5), b"PGDMP")
