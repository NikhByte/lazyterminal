"""Everyday use of the smartsh shell that once went wrong."""

from __future__ import annotations

import io
import os
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


@unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
class ShellCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        p = patch.object(shell_mod, "HISTORY_PATH", self.dir / "history")
        p.start()
        self.addCleanup(p.stop)
        self.shell = self.make()

    def make(self, **settings) -> "shell_mod.SmartShell":
        off = {"learning_enabled": False, "stats_enabled": False, "fix_memory_enabled": False, "folder_jump_enabled": False, "header_enabled": False}
        return shell_mod.SmartShell(overrides={**off, **settings})

    def type(self, *lines: str) -> str:
        """Type these lines, and return what was printed."""
        out = io.StringIO()
        with patch.object(self.shell.session, "prompt", side_effect=[*lines, "exit"]), redirect_stdout(out):
            self.shell.run()
        return out.getvalue()


class TypingTests(ShellCase):
    def test_an_open_quote_is_an_error_not_a_crash(self) -> None:
        for line in ('echo "hello', "cd 'x", "rm 'x", "save x 'y", "@x 'y", "how to 'y", "smartsh explain 'y", "git commit -m 'x"):
            with patch.dict(os.environ, {"SHELL": "/bin/sh"}):
                self.type(line)
        self.assertEqual(self.shell.last_failure[0], "git commit -m 'x")
        self.assertNotEqual(self.shell.last_failure[1], 0)

    def test_ctrl_c_does_not_turn_the_arrow_red(self) -> None:
        def arrow() -> str:
            return self.shell._prompt()[-1][0]

        fine = arrow()
        for code, red in ((130, False), (1, True), (0, False)):
            self.shell._finished("x", code)
            self.assertEqual(arrow() != fine, red, code)


class QuietTests(ShellCase):
    def test_no_message_that_says_nothing(self) -> None:
        for code, asked, said in ((1, False, False), (1, True, True), (137, False, True)):
            self.shell._finished("mytool run", code)
            with redirect_stdout(io.StringIO()) as out:
                self.shell._explain_last(asked)
            self.assertEqual(bool(out.getvalue().strip()), said, (code, asked))
        self.assertEqual([self.shell._short_command_explanation(line) for line in ("", "mytool run")], ["", ""])

    def test_one_clock_is_enough(self) -> None:
        def clocks() -> int:
            with patch("shutil.get_terminal_size", return_value=os.terminal_size((200, 30))):
                return sum(bool(re.search(r"\d\d:\d\d", text)) for _, text in self.shell._prompt())

        self.shell.theme = "warm"
        self.assertEqual(clocks(), 1)
        self.shell.cfg["header_enabled"] = True
        self.assertEqual(clocks(), 0)


class LimitTests(ShellCase):
    def test_what_does_not_last_is_said_once(self) -> None:
        with patch.object(shell_mod.runner, "run", return_value=(0, "")):
            text = self.type("export A=1", "source x", "ls")
        self.assertEqual(text.count("no effect on the next one"), 1)
        self.assertIn("`export`", text)


class SecretTests(ShellCase):
    def test_a_word_alone_is_no_secret(self) -> None:
        for line in ("git grep password", "cat token_notes.txt", "git log -S secret", "echo $TOKEN", "deploy --token $TOKEN",
                     'export API_KEY="$KEY"', "man passwd", "ls secret/", "npm run token:refresh", 'if api_key == "foo"',
                     "git grep 'password = '", 'echo api_key = ""'):
            self.assertTrue(self.shell._handle_sensitive_guard(line), line)
            if re.search("password|token|secret|passwd|key", line, re.I):
                self.assertTrue(self.shell._is_sensitive(line), line)  # still never stored

    def test_a_secret_written_out_asks(self) -> None:
        self.shell.cfg["learning_denylist_patterns"] = [*self.shell._denylist(), "acme"]
        with redirect_stdout(io.StringIO()):
            for line in ("export API_TOKEN=abc123", "deploy --token=abc", "deploy --token abc", "PASSWORD='x y' run", "mysql -pX db",
                         "curl -d '{\"api_key\": \"abc\"}' x.com", "curl -u me:pw x.com", 'python3 -c \'api_key = "abcdef123"\'',
                         'echo api_key = "abcdef123"', "./acme"):
                self.assertFalse(self.shell._handle_sensitive_guard(line), line)


class CdTests(ShellCase):
    def setUp(self) -> None:
        super().setUp()
        for name in ("docs", "other one", "BotControl", "BotController"):
            (self.dir / name).mkdir()

    def test_a_failure_counts_as_one(self) -> None:
        self.shell._finished("make", 2)
        text = self.type("cd /nope/x")
        self.assertIn("does not exist", text)
        self.assertEqual(self.shell.last_failure[:2], ("cd /nope/x", 1))
        self.type("cd docs")
        self.assertIsNone(self.shell.last_failure)
        self.assertIn("Similar: BotCont", self.type("cd ../BotControll"))

    def test_back_without_a_previous_folder(self) -> None:
        self.assertIn("no previous folder yet", self.type("cd -"))
        self.assertEqual(self.shell.last_failure[1], 1)
        self.assertIn(str(self.dir), self.type("cd docs", "cd -"))
        self.assertEqual(os.getcwd(), str(self.dir))

    def test_a_guess_asks_first(self) -> None:
        for typed, ends in (("cd dcos", "docs"), ("cd 'other oen'", "other one"), (f"cd {self.dir}/dcos", "docs")):
            for answer in (False, True):
                os.chdir(self.dir)
                with patch.object(self.shell, "_ask", return_value=answer) as asked:
                    self.type(typed)
                asked.assert_called_once()
                self.assertEqual(os.getcwd(), str(self.dir / ends) if answer else str(self.dir))
        self.shell.cfg["confirm_guesses"] = False
        os.chdir(self.dir)
        self.shell._run_external("cd dcos")
        self.assertEqual(os.getcwd(), str(self.dir / "docs"))


class FolderTroubleTests(ShellCase):
    def test_a_typo_in_a_folder_that_cannot_be_listed(self) -> None:
        with patch.object(Path, "iterdir", side_effect=PermissionError(13, "Permission denied")):
            self.assertIn("does not exist", self.type("cd nope"))

    def test_the_current_folder_is_deleted(self) -> None:
        (self.dir / "gone").mkdir()
        with patch.dict(os.environ):
            out = self.type("cd gone", f"/bin/rmdir {self.dir}/gone", "true", "rm x", "cp a b", "cd nope", "cd ..")
        self.assertIn("does not exist", out)
        self.assertEqual(os.getcwd(), str(self.dir))


class ReloadAndExitTests(ShellCase):
    def test_reload_applies_the_theme(self) -> None:
        with patch.object(self.shell, "_use_theme") as used, redirect_stdout(io.StringIO()):
            self.shell._run_builtin("smartsh reload")
        used.assert_called_once()

    def test_exit_with_a_code(self) -> None:
        for line, code in (("exit", 0), ("exit 3", 3), ("quit", 0)):
            with patch.object(self.shell.session, "prompt", side_effect=[line]), redirect_stdout(io.StringIO()):
                self.assertEqual(self.shell.run(), code)


if __name__ == "__main__":
    unittest.main()
