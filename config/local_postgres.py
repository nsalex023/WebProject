"""Управление только кластером разработки в .postgres/, без системных служб."""

import argparse
import os
import re
import secrets
import shlex
import shutil
import subprocess
from pathlib import Path

import psycopg

from .settings import BASE_DIR, DATABASES, LOCAL_POSTGRES

WINDOWS = os.name == "nt"

ROOT = BASE_DIR / ".postgres"
DATA = ROOT / "data"
SOCKET = ROOT / "run"
PORT = 55432


def binary(name):
    """Найти утилиту PostgreSQL даже при установке вне PATH."""
    major = DATA / "PG_VERSION"
    if WINDOWS:
        directory = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PostgreSQL"
        versions = [major.read_text().strip()] if major.exists() else ["18", "17", "16"]
        for version in versions:
            path = directory / version / "bin" / f"{name}.exe"
            if path.is_file():
                return str(path)
        path = shutil.which(f"{name}.exe")
        if path:
            return path
        raise SystemExit(f"Нет {name}. Установите PostgreSQL 16–18 и добавьте папку bin в PATH.")
    if major.exists():
        path = Path("/usr/lib/postgresql") / major.read_text().strip() / "bin" / name
        if path.is_file():
            return str(path)
    if shutil.which("pg_config"):
        directory = subprocess.check_output(["pg_config", "--bindir"], text=True).strip()
        if (Path(directory) / name).is_file():
            return str(Path(directory) / name)
    if shutil.which(name):
        return name
    raise SystemExit(f"Нет {name}. Установите сервер PostgreSQL и его клиентские утилиты.")


def initialize(owner):
    if (BASE_DIR / "db.sqlite3").exists():
        raise SystemExit(
            "Найдена прежняя SQLite без локального кластера. "
            "Проверьте расположение данных до создания новой базы."
        )
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", owner) or owner == "school_app":
        raise SystemExit("Для этого имени пользователя настройте внешний PostgreSQL.")
    command = [binary("initdb"), "-D", DATA, "--encoding=UTF8"]
    if WINDOWS:
        for name in ("owner.password", "app.password"):
            path = ROOT / name
            if not path.exists():
                with path.open("x", encoding="ascii") as file:
                    file.write(secrets.token_urlsafe(48) + "\n")
        command += [
            "--locale=C",
            "--locale-provider=icu",
            "--icu-locale=ru",
            "--auth=scram-sha-256",
            f"--username={owner}",
            f"--pwfile={ROOT / 'owner.password'}",
        ]
    else:
        command += ["--locale=C.UTF-8", "--auth-local=peer", "--auth-host=scram-sha-256"]
    subprocess.run(command, check=True)
    if not WINDOWS:
        (DATA / "pg_ident.conf").write_text(f"school_local {owner} school_app\n")
        (DATA / "pg_hba.conf").write_text(
            "local all school_app peer map=school_local\nlocal all all peer\n"
        )
    (ROOT / "initializing").touch()


def create_databases(owner):
    # От имени владельца кластера выполняется только начальная настройка.
    params = {"host": str(SOCKET)}
    if WINDOWS:
        params = {
            "host": "127.0.0.1",
            "password": (ROOT / "owner.password").read_text(encoding="ascii").strip(),
        }
    with psycopg.connect(port=PORT, dbname="postgres", user=owner, autocommit=True, **params) as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='school_app'").fetchone():
            db.execute("CREATE ROLE school_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE")
        if WINDOWS:
            password = (ROOT / "app.password").read_bytes().strip()
            verifier = db.pgconn.encrypt_password(password, b"school_app", b"scram-sha-256")
            db.execute(
                psycopg.sql.SQL("ALTER ROLE school_app PASSWORD {}").format(
                    psycopg.sql.Literal(verifier.decode("ascii"))
                )
            )
        for name in ("school", "test_school"):
            if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", [name]).fetchone():
                db.execute(
                    psycopg.sql.SQL(
                        "CREATE DATABASE {} OWNER school_app TEMPLATE template0"
                    ).format(psycopg.sql.Identifier(name))
                )
    (ROOT / "initializing").unlink()


def manage(action):
    config = DATABASES["default"]
    if not LOCAL_POSTGRES or config.get("HOST") != ("127.0.0.1" if WINDOWS else str(SOCKET)):
        return  # SQLite и внешний PostgreSQL запускаются независимо.
    if (config["NAME"], config["USER"], int(config["PORT"])) != ("school", "school_app", PORT):
        raise SystemExit("Для внешнего кластера укажите SCHOOL_DB_HOST.")
    if WINDOWS:
        owner = "school_owner"
    else:
        import pwd

        owner = pwd.getpwuid(os.getuid()).pw_name
        os.umask(0o077)
    if action == "stop" and not DATA.exists():
        return
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if not WINDOWS:
        SOCKET.mkdir(mode=0o700, exist_ok=True)
    if not DATA.exists():
        initialize(owner)
    if not (DATA / "PG_VERSION").is_file():
        raise SystemExit("Не найден PG_VERSION. Проверьте каталог .postgres/data.")
    if WINDOWS and action == "start" and not (ROOT / "app.password").is_file():
        raise SystemExit("Нет пароля локальной базы. Проверьте .postgres и резервную копию.")
    ctl = [binary("pg_ctl"), "-D", DATA]
    status = subprocess.run([*ctl, "status"], stdout=subprocess.DEVNULL).returncode
    if status not in (0, 3):
        raise SystemExit("Не удалось определить состояние PostgreSQL.")
    if action == "stop":
        if status == 0:
            subprocess.run([*ctl, "-w", "-m", "fast", "stop"], check=True)
        return
    if status == 3:
        if WINDOWS:
            options = f"-h 127.0.0.1 -p {PORT}"
        else:
            options = shlex.join(["-c", "listen_addresses=", "-k", str(SOCKET), "-p", str(PORT)])
        subprocess.run([*ctl, "-w", "-l", ROOT / "server.log", "-o", options, "start"], check=True)
    if (ROOT / "initializing").exists():
        create_databases(owner)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop"])
    try:
        manage(parser.parse_args().action)
    except (subprocess.CalledProcessError, psycopg.Error) as exc:
        raise SystemExit(f"Ошибка локального PostgreSQL. Проверьте .postgres/server.log. {exc}")
