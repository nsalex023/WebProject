import os
import subprocess
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase

from config import local_postgres as pg
from config import windows_start as launcher


class WindowsLauncherTests(SimpleTestCase):
    def test_setup_and_repeat_launch(self):
        with (
            TemporaryDirectory(prefix="school start ") as directory,
            chdir(directory),
            patch.dict(os.environ),
        ):
            base = Path(directory)
            os.environ.pop("SECRET_KEY", None)
            python = base / ".venv" / "Scripts" / "python.exe"
            with (
                patch.multiple(launcher, BASE=base, PYTHON=python),
                patch.object(launcher.shutil, "which", side_effect=lambda name: name),
                patch.object(launcher.subprocess, "run") as run,
                patch("sys.argv", ["local.ps1", "-Demo"]),
            ):
                run.return_value.returncode = 1
                launcher.main()
                commands = [call.args[0] for call in run.call_args_list]
                self.assertIn((python, "-m", "pip", "install", "-r", "requirements.txt"), commands)
                self.assertIn(("npm.cmd", "ci"), commands)
                self.assertIn((python, "manage.py", "clearsessions"), commands)
                self.assertIn((python, "manage.py", "setup_school", "--demo"), commands)
                self.assertEqual(commands[-1][-2:], ("runserver", "127.0.0.1:8000"))
                env = (base / ".env").read_text()
                self.assertTrue(env.startswith("SECRET_KEY="))
                for file in (
                    python,
                    Path("package.json"),
                    Path("package-lock.json"),
                    Path("node_modules/.bin/tailwindcss.cmd"),
                    Path("node_modules/htmx.org/dist/htmx.min.js"),
                    Path("node_modules/.package-lock.json"),
                ):
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.touch()
                run.reset_mock()
                run.return_value.returncode = 0
                with patch("sys.argv", ["local.bat"]):
                    launcher.main()
                commands = [call.args[0] for call in run.call_args_list]
                self.assertNotIn(("npm.cmd", "ci"), commands)
                self.assertFalse(any("pip" in cmd for cmd in commands))
                self.assertIn((python, "manage.py", "setup_school"), commands)
                self.assertEqual((base / ".env").read_text(), env)

    def test_missing_node(self):
        with patch.object(launcher.shutil, "which", return_value=None):
            with self.assertRaisesRegex(SystemExit, "Node.js"):
                launcher.prepare_assets()

    def test_windows_postgres(self):
        with TemporaryDirectory(prefix="school db ") as directory:
            base = Path(directory)
            root = base / ".postgres"
            data = root / "data"
            root.mkdir()
            config = {"NAME": "school", "USER": "school_app", "PORT": 55432, "HOST": "127.0.0.1"}
            with (
                patch.multiple(
                    pg,
                    BASE_DIR=base,
                    ROOT=root,
                    DATA=data,
                    WINDOWS=True,
                    LOCAL_POSTGRES=True,
                    DATABASES={"default": config},
                ),
                patch.object(pg, "binary", side_effect=lambda name: name + ".exe"),
                patch.object(pg.subprocess, "run") as run,
                patch.object(pg.psycopg, "connect") as connect,
            ):
                pg.initialize("school_owner")
                command = run.call_args.args[0]
                self.assertIn("--auth=scram-sha-256", command)
                self.assertIn(f"--pwfile={root / 'owner.password'}", command)
                app_password = (root / "app.password").read_bytes().strip()
                owner_password = (root / "owner.password").read_bytes().strip()
                self.assertNotEqual(app_password, owner_password)
                data.mkdir()
                (data / "PG_VERSION").write_text("18")
                run.return_value.returncode = 3
                db = connect.return_value.__enter__.return_value
                db.execute.return_value.fetchone.return_value = None
                db.pgconn.encrypt_password.return_value = b"verifier"
                pg.manage("start")
                self.assertEqual(run.call_args.args[0][-2], "-h 127.0.0.1 -p 55432")
                self.assertEqual(connect.call_args.kwargs["host"], "127.0.0.1")
                db.pgconn.encrypt_password.assert_called_once_with(
                    app_password, b"school_app", b"scram-sha-256"
                )
                self.assertFalse((root / "initializing").exists())
                run.return_value.returncode = 0
                pg.manage("start")
                connect.assert_called_once()
                pg.manage("stop")
                self.assertEqual(run.call_args.args[0][-1], "stop")

    def test_failure_does_not_start_django(self):
        with (
            patch("sys.argv", ["local.bat"]),
            patch.object(launcher.os, "chdir"),
            patch.object(launcher, "prepare_python"),
            patch.object(launcher, "prepare_assets"),
            patch.dict(os.environ, SECRET_KEY="test"),
            patch.object(
                launcher, "run", side_effect=subprocess.CalledProcessError(1, "start")
            ) as run,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                launcher.main()
            run.assert_called_once_with(launcher.PYTHON, "-m", "config.local_postgres", "start")
