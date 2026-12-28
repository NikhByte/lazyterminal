"""What a normal terminal shows after an error, and when it stays silent."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import after, fixes
from smartsh.cli import main
from smartsh.config import default_config


class AfterTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = default_config()
        for p in (patch.object(fixes, "FIXES_PATH", Path(tmp.name) / "fixes.json"), patch.object(after, "ensure_config", side_effect=lambda: self.cfg)):
            p.start()
            self.addCleanup(p.stop)

    def learn(self, failed: str, fix: str, times: int = 1) -> None:
        for _ in range(times):
            tracker = fixes.FixTracker()
            for line, code in ((failed, 1), (fix, 0), (failed, 0)):
                tracker.ran(line, code, "/app", [])

    def said(self, line: str, code: int = 1, folder: str = "/app") -> tuple[str, str]:
        """(message, the command that the key takes)"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", io.StringIO(f"{folder}\0{line}")):
            self.assertEqual(main(["after", str(code), "KEY"]), 0)
        return err.getvalue(), out.getvalue()

    def test_what_fixed_it_before(self) -> None:
        self.learn("npm start", "npm install")
        self.assertEqual(self.said("npm start"), ("x This may help: npm install   KEY\n", "npm install\n"))
        self.learn("npm start", "npm install", 2)
        self.assertEqual(self.said("npm start")[0], "x npm install fixed this here 3 times   KEY\n")
        self.assertEqual(self.said("npm start", folder="/other"), ("", ""))
        self.assertEqual(self.said("npm start", 130), ("", ""))
        self.cfg["fix_memory_enabled"] = False
        self.assertEqual(self.said("npm start"), ("", ""))

    def test_a_risky_fix_comes_with_its_warning(self) -> None:
        self.learn("git pull", "git reset --hard")
        text, fix = self.said("git pull")
        self.assertIn("Careful with that one: this throws away", text)
        self.assertEqual(fix, "git reset --hard\n")

    def test_a_mistyped_subcommand_and_hidden_meanings(self) -> None:
        self.assertEqual(self.said("git stauts -s"), ("x Did you mean: git status -s   KEY\n", "git status -s\n"))
        self.assertIn("ran out of memory", self.said("python3 train.py", 137)[0])
        self.assertIn("not executable", self.said("./run.sh", 126)[0])
        self.assertEqual(self.said("./run.sh", 126)[1], "")

    def test_silent_when_the_command_said_it_already(self) -> None:
        for line, code in (("grep x y", 1), ("ls nope", 2), ("npm test", 1), ("make", 2), ("git push", 1), ("git pull", 128), ("nope", 127), ("curl x", 6), ("false", 1), ("", 1), ("diff a b", 1)):
            self.assertEqual(self.said(line, code), ("", ""), line)

    def test_switched_off_and_wrong_use(self) -> None:
        self.cfg["terminal_help_enabled"] = False
        self.assertEqual(self.said("git stauts"), ("", ""))
        for args in ([], ["x", "k"], ["1"]):
            self.assertEqual(main(["after", *args]), 2)

    def test_it_loads_little(self) -> None:
        code = "import sys; import smartsh.after; print([m for m in ('prompt_toolkit', 'smartsh.shell', 'smartsh.tasks', 'smartsh.howto') if m in sys.modules])"
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).parents[1], check=True)
        self.assertEqual(done.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
