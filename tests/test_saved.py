"""Saved commands with blanks."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import saved
from smartsh.cli import main
from smartsh.defaults import DEFAULT_SENSITIVE_PATTERNS as DENY

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None

GITHUB = "ghp" + "_" + "a1B2" * 9  # put together here, so that no scanner takes this file for a leak


class SavedTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "saved.json"
        p = patch.object(saved, "SAVED_PATH", self.path)
        p.start()
        self.addCleanup(p.stop)

    def test_save_and_use(self) -> None:
        self.assertEqual(saved.save("deploy", "ssh {server} ./deploy.sh {tag}", DENY), "Saved. Use it with: @deploy SERVER TAG")
        self.assertEqual(saved.expand("@deploy web1 v2", None), ("ssh web1 ./deploy.sh v2", ""))
        self.assertEqual(saved.expand("@deploy web1", lambda label: "v 3; ls"), ("ssh web1 ./deploy.sh 'v 3; ls'", ""))
        self.assertEqual(saved.expand("@deploy", lambda label: ""), (None, ""))
        self.assertIn("needs: server, tag", saved.expand("@deploy", None)[1])
        self.assertIn("2 blanks", saved.expand("@deploy a b c", None)[1])
        self.assertIn("There is: deploy", saved.expand("@deplyo", None)[1])
        self.assertIn("It was: ssh", saved.save("deploy", "make deploy", DENY))
        self.assertEqual(saved.expand("@deploy -n 'a b'", None), ("make deploy -n 'a b'", ""))

    def test_what_is_no_blank(self) -> None:
        for command in ("awk '{print}' a", "echo ${HOME}", "git log @{u}..", "git show HEAD^{tree}", "cp a.{js,ts} b", "find . -exec ls {} +"):
            self.assertEqual(saved.blanks(command), [], command)

    def test_not_saved(self) -> None:
        self.assertIn("Not saved", saved.save("x", f"curl -H 'Authorization: Bearer {GITHUB}' a.com", DENY))
        for name, command in (("a b", "ls"), ("", "ls"), ("remove", "ls"), ("x", ""), ("x;y", "ls")):
            self.assertFalse(saved.save(name, command, DENY).startswith("Saved"), name)
        self.assertEqual(saved.load(), {})

    def test_the_command(self) -> None:
        def cli(*args: str) -> tuple[int, str]:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(out):
                return main(list(args)), out.getvalue()

        self.assertIn("No saved commands yet", cli("saved")[1])
        self.assertEqual(cli("save", "big", "du -sh * | sort -h")[0], 0)
        self.assertEqual(cli("save", "say", "echo", "a b", "{x}")[0], 0)
        self.assertEqual(cli("saved", "say", "hi you"), (0, "echo 'a b' 'hi you'\n"))
        self.assertEqual(cli("saved", "big"), (0, "du -sh * | sort -h\n"))
        self.assertIn("@big", cli("saved")[1])
        self.assertIn("It was: du", cli("saved", "remove", "big")[1])
        self.assertEqual(cli("saved", "remove", "big")[0], 1)
        self.assertEqual(cli("save", "x")[0], 2)
        self.assertEqual(cli("saved", "remove"), (2, "usage: smartsh saved remove NAME\n"))
        with patch.object(saved, "ensure_config", return_value={"saved_commands_enabled": False}):
            for line in (["save", "x", "ls"], ["saved"]):
                self.assertEqual(cli(*line), (1, saved.OFF + "\n"))

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_in_the_shell(self) -> None:
        with patch.object(shell_mod, "HISTORY_PATH", self.path.with_name("history")):
            shell = shell_mod.SmartShell(overrides={"fix_memory_enabled": False})
        out, ran = io.StringIO(), []

        def run(line: str) -> None:
            ran.append(line)
            shell._finished(line, 0)

        lines = ["save", "save hi echo {who} | cat", "@hi me", "ls -la", "save long", "@long", "@nope", "exit"]
        with patch.object(shell.session, "prompt", side_effect=lines), patch.object(shell, "_run_external", side_effect=run), redirect_stdout(out):
            shell.run()
        self.assertEqual(ran, ["echo me | cat", "ls -la", "ls -la"])
        self.assertIn("No saved command called nope", out.getvalue())
        self.assertEqual(shell.rank_candidates("@h"), ["@hi"])
        self.assertEqual(shell._short_command_explanation("@hi"), "echo {who} | cat")


if __name__ == "__main__":
    unittest.main()
