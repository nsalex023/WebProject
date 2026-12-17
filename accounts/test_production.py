import os
import secrets
import subprocess
import sys
from pathlib import Path
from unittest import TestCase

from django.test import RequestFactory

from accounts.middleware import proxy_ip


class ProductionTests(TestCase):
    def test_proxy_address(self):
        factory = RequestFactory()
        self.assertEqual(proxy_ip(factory.get("/", HTTP_X_REAL_IP="192.0.2.1")), "192.0.2.1")
        direct = factory.get("/", REMOTE_ADDR="192.0.2.2", HTTP_X_REAL_IP="192.0.2.1")
        self.assertEqual(proxy_ip(direct), "192.0.2.2")

    def test_server_settings(self):
        root = Path(__file__).resolve().parents[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SCHOOL_", "DJANGO_"))}
        env.update(
            SCHOOL_ENV_FILE=str(root / ".env.production.example"),
            SECRET_KEY=secrets.token_urlsafe(64),
            DEBUG="1",
            DJANGO_SETTINGS_MODULE="config.production",
        )
        program = """
import django
django.setup()
from django.conf import settings
from django.test import Client
assert not settings.DEBUG
assert settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE
assert settings.DATABASES['default']['NAME'] == 'webproject'
client = Client(HTTP_HOST='school.nslana.tech')
assert client.get('/login/').status_code == 301
page = client.get('/login/', HTTP_X_FORWARDED_PROTO='https')
assert page.status_code == 200 and page.cookies['__Host-school-csrf']['secure']
"""
        subprocess.run([sys.executable, "-c", program], cwd=root, env=env, check=True)
        for key, value in (("SECRET_KEY", ""), ("SCHOOL_DB", "sqlite")):
            result = subprocess.run(
                [sys.executable, "-c", "import config.production"],
                cwd=root,
                env={**env, key: value},
                capture_output=True,
            )
            self.assertIn(b"ImproperlyConfigured", result.stderr)
