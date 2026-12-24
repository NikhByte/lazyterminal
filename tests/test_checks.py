"""Checks before a project command runs: each one warning, and each one staying quiet."""

from __future__ import annotations

import io
import json
import os
import socket
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import checks
from smartsh.checks import find_warnings

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve() / "app"
        self.dir.mkdir()
        p = patch.dict(os.environ)
        p.start()
        self.addCleanup(p.stop)
        for name in ("VIRTUAL_ENV", "CONDA_DEFAULT_ENV"):
            os.environ.pop(name, None)

    def package(self, folder: Path | None = None, **extra) -> None:
        scripts = {"start": "node a.js", "dev": "next dev -p 4321", "test": "jest", "db": "psql -p 4321"}
        data = {"scripts": scripts, "dependencies": {"a": "1"}, **extra}
        ((folder or self.dir) / "package.json").write_text(json.dumps(data), encoding="utf-8")

    def venv(self, *tools: str) -> None:
        (self.dir / ".venv" / "bin").mkdir(parents=True)
        for tool in ("python", "python3", *tools):
            (self.dir / ".venv" / "bin" / tool).touch()

    def warned(self, line: str, folder: Path | None = None) -> str:
        return "\n".join(find_warnings(line, str(folder or self.dir), set()))

    def test_node_modules_missing(self) -> None:
        self.package()
        for line in ("npm start", "npm run dev", "npm t", "pnpm dev", "yarn test", "bun run dev", "CI=1 npm test", "ls; npm start"):
            self.assertIn("node_modules is missing", self.warned(line), line)
        (self.dir / "src").mkdir()
        self.assertIn("node_modules is missing", self.warned("npm start", self.dir / "src"))
        (self.dir / "pnpm-lock.yaml").touch()
        self.assertIn("Install first: pnpm install", self.warned("pnpm dev"))

    def test_node_modules_quiet(self) -> None:
        self.assertEqual(self.warned("npm start"), "")  # no package.json
        self.package()
        for line in ("npm install", "npm ci", "npm run nope", "npm run", "npm --version", "yarn add x", "pnpm install", "node a.js",
                     "npm --prefix ../x start", "cd x && npm start", "bun test", "npm", ""):
            self.assertEqual(self.warned(line), "", line)
        inner = self.dir / "packages" / "web"
        inner.mkdir(parents=True)
        self.package(inner)
        (self.dir / "node_modules").mkdir()  # shared by a workspace
        self.assertEqual(self.warned("npm start"), "")
        self.assertEqual(self.warned("npm start", inner), "")

    def test_node_modules_quiet_without_dependencies_or_with_a_damaged_file(self) -> None:
        self.package(dependencies={})
        self.assertEqual(self.warned("npm start"), "")
        for text in ("{", "[]", '{"scripts": 3, "dependencies": 3}'):
            (self.dir / "package.json").write_text(text, encoding="utf-8")
            self.assertEqual(self.warned("npm start"), "", text)

    def test_env_missing_and_quiet(self) -> None:
        self.package(dependencies={})
        self.assertEqual(self.warned("npm start"), "")  # no example either
        (self.dir / ".env.example").touch()
        for line in ("npm start", "python3 app.py", "docker compose up -d", "make", "uv run app.py"):
            self.assertIn("cp .env.example .env", self.warned(line), line)
        for line in ("npm install", "python3 --version", "python3", "docker compose down", "make --help", "ls", "git status"):
            self.assertEqual(self.warned(line), "", line)
        (self.dir / ".env").touch()
        self.assertEqual(self.warned("npm start"), "")

    def test_venv_not_active(self) -> None:
        self.venv("pytest")
        for line, use in (("python3 app.py", "python3"), ("pytest -q", "pytest"), ("python -m pytest", "python")):
            self.assertIn(f"To use the project's: .venv/bin/{use}", self.warned(line), line)

    def test_venv_quiet(self) -> None:
        self.assertEqual(self.warned("python3 app.py"), "")
        self.venv()
        for line in (".venv/bin/python app.py", "python3 -m venv .venv", "python3 --version", "pytest", "ls",
                     "source .venv/bin/activate && python app.py"):
            self.assertEqual(self.warned(line), "", line)
        with patch.dict(os.environ, {"VIRTUAL_ENV": str(self.dir / ".venv")}):
            self.assertEqual(self.warned("python3 app.py"), "")
        with patch.dict(os.environ, {"CONDA_DEFAULT_ENV": "mine"}):
            self.assertEqual(self.warned("python3 app.py"), "")

    def test_which_ports_are_known(self) -> None:
        self.package(dependencies={})
        asked: list[int] = []
        with patch.object(checks, "port_in_use", side_effect=lambda port: bool(asked.append(port))):
            for line, port in (
                ("npm run dev", 4321), ("npm run dev -- --port 5000", 5000), ("PORT=5001 npm start", 5001),
                ("vite --port=5002", 5002), ("npx next dev -p 5003", 5003), ("uvicorn a:b --port 5004", 5004),
                ("python3 -m http.server", 8000), ("python3 -m http.server 5005", 5005), ("python manage.py runserver", 8000),
                ("python manage.py runserver 0.0.0.0:5006", 5006), ("flask run -p 5007", 5007),
            ):
                asked.clear()
                self.warned(line)
                self.assertEqual(asked, [port], line)
            for line in ("npm start", "vite", "ssh -p 2222 host", "psql -p 5432", "mkdir -p 2024", "npm run db", "vite --port 99999"):
                asked.clear()
                self.warned(line)
                self.assertEqual(asked, [], line)

    def test_a_port_that_is_taken_and_one_that_is_free(self) -> None:
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            port = server.getsockname()[1]
            self.assertIn(f"port {port} is already in use", self.warned(f"vite --port {port}"))
        self.assertEqual(self.warned(f"vite --port {port}"), "")

    def test_each_warning_once_per_folder_and_quickly(self) -> None:
        self.package()
        (self.dir / ".env.example").touch()
        shown: set[tuple[str, str]] = set()
        start = time.perf_counter()
        self.assertEqual(len(find_warnings("npm run dev", str(self.dir), shown)), 2)
        self.assertLess(time.perf_counter() - start, 0.1)
        self.assertEqual(find_warnings("npm start", str(self.dir), shown), [])
        other = self.dir / "other"
        other.mkdir()
        self.package(other)
        self.assertEqual(len(find_warnings("npm start", str(other), shown)), 1)

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_the_shell_warns_and_still_runs_it(self) -> None:
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        (self.dir / ".env.example").touch()
        for enabled in (True, False):
            with patch.object(shell_mod, "HISTORY_PATH", self.dir / "history"):
                shell = shell_mod.SmartShell(overrides={"project_checks_enabled": enabled, "learning_enabled": False})
            out = io.StringIO()
            with redirect_stdout(out), patch.object(shell_mod.subprocess, "run") as run:
                run.return_value.returncode = 0
                shell._run_external("python3 app.py")
                shell._run_external("python3 app.py")
            self.assertEqual(out.getvalue().count("Heads up: .env is missing"), int(enabled))
            self.assertEqual(run.call_count, 2)


if __name__ == "__main__":
    unittest.main()
