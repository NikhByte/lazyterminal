from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from smartsh.project import ProjectCache, detect_project

try:
    from smartsh.shell import SmartShell
except ModuleNotFoundError:
    SmartShell = None


class DetectProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "my-app"
        self.dir.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_empty_folder_has_no_suggestions(self) -> None:
        ctx = detect_project(self.dir)
        self.assertEqual(ctx.commands, {})
        self.assertEqual(ctx.kinds, [])

    def test_a_branch_name_that_is_not_utf8(self) -> None:
        (self.dir / ".git").mkdir()
        (self.dir / ".git" / "HEAD").write_bytes(b"ref: refs/heads/caf\xe9\n")
        self.assertEqual(detect_project(self.dir).kinds, ["git repository"])

    def test_package_json_scripts_use_the_right_package_manager(self) -> None:
        (self.dir / "package.json").write_text(json.dumps({"scripts": {"dev": "vite", "build": "vite build", "bad name": "x"}}))
        ctx = detect_project(self.dir)
        self.assertIn("npm run dev", ctx.commands)
        self.assertIn("npm run build", ctx.commands)
        self.assertNotIn("npm run bad name", ctx.commands)
        self.assertEqual(ctx.commands["npm run dev"], "package.json")
        (self.dir / "pnpm-lock.yaml").write_text("")
        self.assertIn("pnpm run dev", detect_project(self.dir).commands)

    def test_broken_package_json_does_not_crash(self) -> None:
        (self.dir / "package.json").write_text("{ not json")
        ctx = detect_project(self.dir)
        self.assertIn("npm install", ctx.commands)

    def test_makefile_targets(self) -> None:
        (self.dir / "Makefile").write_text(".PHONY: test\nbuild:\n\tcc main.c\ntest: build\n\t./run\nVAR := 1\n%.o: %.c\n")
        ctx = detect_project(self.dir)
        self.assertIn("make build", ctx.commands)
        self.assertIn("make test", ctx.commands)
        self.assertNotIn("make VAR", ctx.commands)
        self.assertNotIn("make .PHONY", ctx.commands)

    def test_python_project(self) -> None:
        (self.dir / "pyproject.toml").write_text("[project]\nname='x'\n")
        (self.dir / "tests").mkdir()
        ctx = detect_project(self.dir)
        self.assertIn("python3 -m pytest", ctx.commands)
        self.assertIn("python3 -m pip install -e .", ctx.commands)
        self.assertIn("python3 -m venv .venv", ctx.commands)
        (self.dir / ".venv" / "bin").mkdir(parents=True)
        (self.dir / ".venv" / "bin" / "python").write_text("")
        commands = detect_project(self.dir).commands
        self.assertIn(".venv/bin/python -m pytest", commands)
        self.assertNotIn("python3 -m venv .venv", commands)

    def test_uv_poetry_and_pipenv(self) -> None:
        (self.dir / "pyproject.toml").write_text("")
        (self.dir / "tests").mkdir()
        for marker, run, install in (
            ("Pipfile", "pipenv run pytest", "pipenv install"),
            ("poetry.lock", "poetry run pytest", "poetry install"),
            ("uv.lock", "uv run pytest", "uv sync"),
        ):
            (self.dir / marker).write_text("")
            commands = detect_project(self.dir).commands
            self.assertIn(run, commands)
            self.assertIn(install, commands)
            self.assertNotIn("python3 -m pip install -e .", commands)

    def test_env_file_node_version_and_terraform(self) -> None:
        (self.dir / ".env.example").write_text("")
        (self.dir / ".nvmrc").write_text("20\n")
        (self.dir / "main.tf").write_text("")
        ctx = detect_project(self.dir)
        self.assertIn("cp .env.example .env", ctx.commands)
        self.assertIn("terraform plan", ctx.commands)
        self.assertIn("wants Node.js 20 (.nvmrc)", ctx.kinds)
        (self.dir / ".env").write_text("")
        self.assertNotIn("cp .env.example .env", detect_project(self.dir).commands)

    def test_git_repo_found_from_a_subfolder_with_branch(self) -> None:
        git = self.dir / ".git"
        git.mkdir()
        (git / "HEAD").write_text("ref: refs/heads/feature-x\n")
        sub = self.dir / "src" / "lib"
        sub.mkdir(parents=True)
        ctx = detect_project(sub)
        self.assertIn("git status", ctx.commands)
        self.assertIn("git push -u origin feature-x", ctx.commands)

    def test_other_tools(self) -> None:
        (self.dir / "Cargo.toml").write_text("")
        (self.dir / "go.mod").write_text("")
        (self.dir / "compose.yaml").write_text("")
        (self.dir / "Dockerfile").write_text("")
        ctx = detect_project(self.dir)
        for cmd in ("cargo test", "go test ./...", "docker compose up -d", "docker build -t my-app ."):
            self.assertIn(cmd, ctx.commands)

    def test_cache_reuses_result_then_refreshes(self) -> None:
        cache = ProjectCache(ttl=60)
        self.assertEqual(cache.get(str(self.dir)).commands, {})
        (self.dir / "go.mod").write_text("")
        self.assertEqual(cache.get(str(self.dir)).commands, {})  # still cached
        cache.ttl = 0
        self.assertIn("go test ./...", cache.get(str(self.dir)).commands)


@unittest.skipIf(SmartShell is None, "prompt_toolkit not installed")
class ShellFolderSuggestionTests(unittest.TestCase):
    def test_folder_commands_come_first_and_filter_by_query(self) -> None:
        shell = SmartShell()
        shell.project_cache.ttl = 0
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "package.json").write_text(json.dumps({"scripts": {"dev": "vite", "test": "vitest"}}))
            current = os.getcwd()
            try:
                os.chdir(tmp)
                everything = shell.rank_candidates("")
                self.assertEqual(everything[:2], ["npm run dev", "npm run test"])
                self.assertEqual(shell.suggestion_source("npm run dev"), "package.json")
                self.assertEqual(shell.rank_candidates("npm run t")[0], "npm run test")
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertTrue(shell._run_builtin("smartsh here"))
                self.assertIn("Node.js project (npm)", out.getvalue())
                self.assertIn("npm run dev", out.getvalue())
                shell.cfg["folder_suggestions_enabled"] = False
                self.assertNotIn("npm run dev", shell.rank_candidates(""))
            finally:
                os.chdir(current)


if __name__ == "__main__":
    unittest.main()
