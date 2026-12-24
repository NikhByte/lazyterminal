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
        (self.dir / ".venv" / "bin" / "activate").write_text("")
        self.assertIn("source .venv/bin/activate", detect_project(self.dir).commands)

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
