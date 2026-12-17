from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .models import SchoolClass, StaffEvent, User


class AccountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("director")
        cls.reader = User.objects.create_user(
            "test-reader", password="Tmp.Edu2026!", must_change_password=True
        )

    def test_temporary_password_and_session(self):
        self.client.force_login(self.reader)
        self.assertRedirects(self.client.get("/"), "/profile/password/")
        self.assertRedirects(self.client.post("/actions/reserve/1/"), "/profile/password/")
        self.assertEqual(
            self.client.get("/mine/", HTTP_HX_REQUEST="true")["HX-Redirect"], "/profile/password/"
        )
        unchanged = {
            "old_password": "Tmp.Edu2026!",
            "new_password1": "Tmp.Edu2026!",
            "new_password2": "Tmp.Edu2026!",
        }
        self.assertContains(self.client.post("/profile/password/", unchanged), "должен отличаться")
        changed = {
            **unchanged,
            "new_password1": "New.Team.School77",
            "new_password2": "New.Team.School77",
        }
        self.assertRedirects(self.client.post("/profile/password/", changed), "/profile/")
        self.reader.refresh_from_db()
        self.assertFalse(self.reader.must_change_password)
        self.assertTrue(self.reader.check_password(changed["new_password1"]))
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.assertEqual(self.client.session.get_expiry_age(), 1800)
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))
        self.assertRedirects(self.client.get("/profile/"), "/login/?next=/profile/")

    def test_session_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.reader)
        response = client.get("/profile/password/")
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])
        self.assertEqual(client.post("/profile/password/").status_code, 403)
        self.assertEqual(client.post("/logout/").status_code, 403)
        self.assertEqual(
            client.post(
                "/logout/", {"csrfmiddlewaretoken": client.cookies["csrftoken"].value}
            ).status_code,
            302,
        )

    @override_settings(AXES_FAILURE_LIMIT=1)
    def test_lockout(self):
        response = self.client.post("/login/", {"username": "test-reader", "password": "incorrect"})
        self.assertContains(response, "Вход временно ограничен", status_code=429)

    def test_class_and_admin_history(self):
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.post("/admin/accounts/schoolclass/add/", {"name": "10 а"}).status_code, 302
        )
        school_class = SchoolClass.objects.get()
        self.assertEqual(school_class.name, "10А")
        url = "/admin/accounts/user/add/"
        response = self.client.post(
            url,
            {
                "username": "example",
                "password1": "Strong.Test.7722",
                "password2": "Strong.Test.7722",
                "usable_password": "true",
                "school_class": school_class.pk,
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="example")
        self.assertTrue(user.must_change_password)
        self.assertEqual(user.school_class, school_class)
        self.assertEqual(LogEntry.objects.latest("pk").object_repr, f"Пользователь №{user.pk}")
        with self.assertRaises(ValidationError):
            SchoolClass(name="10а").full_clean()
        self.assertTrue(StaffEvent.objects.filter(actor=self.admin, kind="create").exists())
        self.assertEqual(self.client.get("/admin/accounts/staffevent/").status_code, 200)
        self.assertEqual(self.client.get("/admin/accounts/staffevent/add/").status_code, 403)
        self.client.force_login(User.objects.create_user("guest", is_staff=True))
        self.assertEqual(self.client.get("/admin/accounts/staffevent/").status_code, 403)

    def test_admin_password_reset(self):
        user = User.objects.create_user("test-pupil")
        self.client.force_login(self.admin)
        password = "Tmp.School.7722"
        response = self.client.post(
            f"/admin/accounts/user/{user.pk}/password/",
            {"password1": password, "password2": password, "usable_password": "true"},
        )
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.must_change_password)
        self.assertTrue(user.check_password(password))
        self.assertTrue(StaffEvent.objects.filter(kind="edit", actor=self.admin).exists())
        self.client.logout()
        self.assertRedirects(
            self.client.post(
                "/login/", {"username": user.username, "password": password}, follow=True
            ),
            "/profile/password/",
        )
