"""Управление только кластером разработки в .postgres/, без системных служб."""

import argparse
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import psycopg

from .settings import BASE_DIR, DATABASES

ROOT = BASE_DIR / ".postgres"
DATA = ROOT / "data"
SOCKET = ROOT / "run"
PORT = 55432


def binary(name):
    """На Ubuntu утилиты сервера находятся вне PATH."""
    major = DATA / "PG_VERSION"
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
    subprocess.run(
        [
            binary("initdb"),
            "-D",
            DATA,
            "--encoding=UTF8",
            "--locale=C.UTF-8",
            "--auth-local=peer",
            "--auth-host=scram-sha-256",
        ],
        check=True,
    )
    (DATA / "pg_ident.conf").write_text(f"school_local {owner} school_app\n")
    (DATA / "pg_hba.conf").write_text(
        "local all school_app peer map=school_local\nlocal all all peer\n"
    )
    (ROOT / "initializing").touch()


def create_databases(owner):
    # От имени владельца кластера выполняется только начальная настройка.
    with psycopg.connect(
        host=str(SOCKET), port=PORT, dbname="postgres", user=owner, autocommit=True
    ) as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='school_app'").fetchone():
            db.execute("CREATE ROLE school_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE")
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
    if config.get("HOST") != str(SOCKET):
        return  # SQLite и внешний PostgreSQL запускаются независимо.
    if (config["NAME"], config["USER"], int(config["PORT"])) != ("school", "school_app", PORT):
        raise SystemExit("Для внешнего кластера укажите SCHOOL_DB_HOST.")
    import pwd

    owner = pwd.getpwuid(os.getuid()).pw_name
    os.umask(0o077)
    if action == "stop" and not DATA.exists():
        return
    ROOT.mkdir(mode=0o700, exist_ok=True)
    SOCKET.mkdir(mode=0o700, exist_ok=True)
    if not DATA.exists():
        initialize(owner)
    if not (DATA / "PG_VERSION").is_file():
        raise SystemExit("Не найден PG_VERSION. Проверьте каталог .postgres/data.")
    ctl = [binary("pg_ctl"), "-D", DATA]
    status = subprocess.run([*ctl, "status"], stdout=subprocess.DEVNULL).returncode
    if status not in (0, 3):
        raise SystemExit("Не удалось определить состояние PostgreSQL.")
    if action == "stop":
        if status == 0:
            subprocess.run([*ctl, "-w", "-m", "fast", "stop"], check=True)
        return
    if status == 3:
        # Только приватный Unix-сокет. Не занимать системный порт PostgreSQL.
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
