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

    @skipIf(os.name == "nt", "Ротация серверных копий на Debian")
    def test_server_rotation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with self.settings(BACKUP_DIR=root, BACKUP_KEEP=2, BACKUP_UPDATE_KEEP=2):
                old = [root / f"school-2026010{i}-010203-000000.dump" for i in range(1, 4)]
                for path in old:
                    path.touch()
                unrelated = root / "school-preserve.dump"
                unrelated.touch()
                link = root / "school-20250101-010203-000000.dump"
                link.symlink_to(unrelated)
                call_command("backup_school")
                self.assertEqual([p.exists() for p in old], [False, False, True])
                self.assertTrue(link.is_symlink())
                self.assertTrue(unrelated.exists())
                regular = set(root.glob("school-2*.dump")) - {link}
                self.assertEqual(len(regular), 2)
                for _ in range(3):
                    call_command("backup_school", before_update=True)
                self.assertEqual(len(list(root.glob("school-before-update-*.dump"))), 2)
                self.assertTrue(all(path.exists() for path in regular))
                call_command("backup_school")
                self.assertFalse(old[-1].exists())
                self.assertEqual(len(list(root.glob("school-before-update-*.dump"))), 2)

    @skipIf(os.name == "nt", "Ротация серверных копий на Debian")
    def test_failed_check_keeps_archives(self):
        with (
            TemporaryDirectory() as directory,
            self.settings(BACKUP_DIR=Path(directory), BACKUP_KEEP=2),
        ):
            root = Path(directory)
            existing = {root / f"school-2026010{i}-010203-000000.dump" for i in range(1, 4)}
            for path in existing:
                path.touch()
            with patch(
                "accounts.management.commands.backup_school.subprocess.run",
                side_effect=[None, subprocess.CalledProcessError(1, "pg_restore")],
            ):
                with self.assertRaises(CommandError):
                    call_command("backup_school")
            self.assertEqual(set(root.glob("*.dump")), existing)
            self.assertFalse(list(root.glob("*.part")))
            with self.settings(BACKUP_KEEP=1), self.assertRaises(CommandError):
                call_command("backup_school")
            self.assertEqual(set(root.glob("*.dump")), existing)
