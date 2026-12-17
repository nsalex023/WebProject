"""Настройки для school.nslana.tech за локальным Nginx."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

os.environ.setdefault("SCHOOL_ENV_FILE", str(Path(__file__).resolve().parents[2] / ".env"))

from .settings import *  # noqa: E402,F403
from .settings import DATABASES, LOCAL_POSTGRES, SECRET_KEY, env  # noqa: E402

if LOCAL_POSTGRES or DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("Для сервера укажите отдельную PostgreSQL в SCHOOL_DB_HOST.")
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5 or SECRET_KEY.startswith("django-insecure-"):
    raise ImproperlyConfigured("Создайте новый секретный ключ для сервера.")

DEBUG = False
ALLOWED_HOSTS = ["school.nslana.tech"]
STATIC_URL = "/static/"
STATIC_ROOT = Path("/var/www/webproject-static")
BACKUP_DIR = Path("/var/backups/webproject")
BACKUP_KEEP = env.int("SCHOOL_BACKUP_KEEP", default=7)
BACKUP_UPDATE_KEEP = env.int("SCHOOL_BACKUP_UPDATE_KEEP", default=3)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 3600
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SESSION_COOKIE_NAME = "__Host-school-session"
CSRF_COOKIE_NAME = "__Host-school-csrf"
AXES_CLIENT_IP_CALLABLE = "accounts.middleware.proxy_ip"
