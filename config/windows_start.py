"""Общий сценарий запуска из PowerShell и cmd. На входе доступна только стандартная библиотека."""

import argparse
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PYTHON = BASE / ".venv" / "Scripts" / "python.exe"


def run(*command):
    subprocess.run(command, check=True)


def prepare_python():
    if not (3, 12) <= sys.version_info[:2] <= (3, 14):
        raise SystemExit("Для запуска установите Python 3.12–3.14.")
    if not PYTHON.is_file():
        run(sys.executable, "-m", "venv", ".venv")
    probe = subprocess.run(
        [
            PYTHON,
            "-c",
            "import django, environ, psycopg, axes, openpyxl, defusedxml, qrcode, PIL; assert (5,2,8) <= django.VERSION[:3] < (5,3,0)",
        ],
        stderr=subprocess.DEVNULL,
    )
    if probe.returncode:
        run(PYTHON, "-m", "pip", "install", "-r", "requirements.txt")


def prepare_assets():
    npm = shutil.which("npm.cmd")
    if not npm or not shutil.which("node.exe"):
        raise SystemExit("Установите Node.js 22 с npm и откройте новый терминал.")
    installed = Path("node_modules/.package-lock.json")
    if (
        not Path("node_modules/.bin/tailwindcss.cmd").is_file()
        or not Path("node_modules/htmx.org/dist/htmx.min.js").is_file()
        or not installed.is_file()
        or any(
            Path(name).stat().st_mtime > installed.stat().st_mtime
            for name in ("package.json", "package-lock.json")
        )
    ):
        run(npm, "ci")
    run(npm, "run", "build")


def main():
    parser = argparse.ArgumentParser(description="Запуск школьного каталога на Windows")
    parser.add_argument("--demo", "-Demo", action="store_true", help="Добавить примеры в каталог")
    args = parser.parse_args()
    os.chdir(BASE)
    prepare_python()
    prepare_assets()
    if not Path(".env").exists() and not os.getenv("SECRET_KEY"):
        with Path(".env").open("x", encoding="ascii") as file:
            file.write(f"SECRET_KEY={secrets.token_urlsafe(64)}\n")
    os.environ["DEBUG"] = "1"
    run(PYTHON, "-m", "config.local_postgres", "start")
    run(PYTHON, "manage.py", "check")
    run(PYTHON, "manage.py", "migrate")
    run(PYTHON, "manage.py", "clearsessions")
    run(PYTHON, "manage.py", "setup_school", *(["--demo"] if args.demo else []))
    run(
        PYTHON,
        "manage.py",
        "shell",
        "-c",
        "from accounts.models import User; from django.core.management import call_command; "
        "User.objects.filter(is_superuser=True, is_active=True).exists() or call_command('createsuperuser')",
    )
    run(PYTHON, "manage.py", "runserver", "127.0.0.1:8000")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode)
    except OSError as exc:
        raise SystemExit(f"Ошибка запуска. {exc}")
