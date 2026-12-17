import os
from datetime import timedelta
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env()
env.read_env(os.environ.get("SCHOOL_ENV_FILE", BASE_DIR / ".env"))
SECRET_KEY = env("SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured("Укажите непустой SECRET_KEY.")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "catalog"
LOGOUT_REDIRECT_URL = "login"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "axes",
    "accounts",
    "catalog",
    "books",
    "equipment",
    "bookings",
    "circulation",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "accounts.middleware.BrowserPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "accounts.middleware.TemporaryPasswordMiddleware",
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.views.reminders",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


database = env("SCHOOL_DB", default="postgresql")
LOCAL_POSTGRES = database == "postgresql" and "SCHOOL_DB_HOST" not in os.environ
if database == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            "OPTIONS": {"transaction_mode": "IMMEDIATE"},
            "TEST": {"NAME": BASE_DIR / "test.sqlite3"},
        }
    }
elif database == "postgresql":
    socket_dir = str(BASE_DIR / ".postgres" / "run")
    host = env("SCHOOL_DB_HOST", default="127.0.0.1" if os.name == "nt" else socket_dir)
    password = env("SCHOOL_DB_PASSWORD", default="")
    if LOCAL_POSTGRES and os.name == "nt":
        password_file = BASE_DIR / ".postgres" / "app.password"
        # Первый запуск создаёт файл до старта Django.
        if password_file.is_file():
            password = password_file.read_text(encoding="ascii").strip()
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("SCHOOL_DB_NAME", default="school"),
            "USER": env("SCHOOL_DB_USER", default="school_app"),
            "PASSWORD": password,
            "HOST": host,
            "PORT": env.int("SCHOOL_DB_PORT", default=55432 if LOCAL_POSTGRES else 5432),
        }
    }
else:
    raise ImproperlyConfigured("SCHOOL_DB должен быть sqlite или postgresql.")

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


LANGUAGE_CODE = "ru"

TIME_ZONE = "Europe/Moscow"

USE_I18N = True

USE_TZ = True


STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

SCHOOL_BOOKING_LIMIT = env.int("SCHOOL_BOOKING_LIMIT", default=3)
SCHOOL_REMINDER_HOURS = env.int("SCHOOL_REMINDER_HOURS", default=24)
if min(SCHOOL_BOOKING_LIMIT, SCHOOL_REMINDER_HOURS) < 1:
    raise ImproperlyConfigured("Лимит броней и срок напоминания должны быть положительными.")

SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = env.bool("SCHOOL_HTTPS", default=False)

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False
AXES_DISABLE_ACCESS_LOG = True
AXES_ENABLE_ADMIN = False
AXES_VERBOSE = False
AXES_USERNAME_CALLABLE = "accounts.middleware.login_key"
AXES_SENSITIVE_PARAMETERS = ["username", "ip_address", "csrfmiddlewaretoken", "password", "next"]
AXES_LOCKOUT_TEMPLATE = "registration/locked.html"
