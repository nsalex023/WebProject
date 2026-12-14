import os
import sqlite3
from contextlib import closing
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, TransactionTestCase

from .models import User


class SetupTests(TestCase):
    def test_setup_respects_revoked_permissions(self):
        call_command("setup_school", stdout=StringIO())
        staff = Group.objects.get(name="Сотрудники")
        self.assertTrue(staff.permissions.filter(codename="manage_loans").exists())
        staff.permissions.clear()
        call_command("setup_school", stdout=StringIO())
        self.assertFalse(staff.permissions.exists())

    def test_users_are_deactivated(self):
        administrator = User.objects.create_superuser("admin")
        reader = User.objects.create_user("reader")
        self.client.force_login(administrator)
        response = self.client.post(f"/admin/accounts/user/{reader.pk}/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(User.objects.filter(pk=reader.pk).exists())


@skipUnless(connection.vendor == "sqlite", "Копирование доступно для SQLite")
class BackupTests(TransactionTestCase):
    def test_backup_is_private_and_contains_committed_items(self):
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            call_command("setup_school", demo=True, stdout=StringIO())
            call_command("backup_school", stdout=StringIO())
            (path,) = (Path(directory) / "backups").glob("*.sqlite3")
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o077, 0)
            with closing(sqlite3.connect(path)) as copy:
                self.assertEqual(copy.execute("SELECT COUNT(*) FROM catalog_item").fetchone(), (3,))
