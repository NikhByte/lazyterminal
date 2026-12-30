from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

try:
    from smartsh.shell import SmartShell
except ModuleNotFoundError:
    SmartShell = None


@unittest.skipIf(SmartShell is None, "prompt_toolkit not installed")
class ShellBehaviorTests(unittest.TestCase):
    def test_cd_single_match_autocorrects(self) -> None:
        shell = SmartShell(overrides={"confirm_guesses": False})
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "new").mkdir()
            current = Path.cwd()
            try:
                import os

                os.chdir(base)
                changed = shell._run_external("cd neww")
                self.assertTrue(changed)
                self.assertEqual(Path.cwd().name, "new")
            finally:
                os.chdir(current)

    def test_cd_suggestions_conflicts(self) -> None:
        shell = SmartShell()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "BotControl").mkdir()
            (base / "BotController").mkdir()
            current = Path.cwd()
            try:
                import os

                os.chdir(base)
                suggestions = shell._cd_suggestions("BotContol")
                self.assertIn("BotControl", suggestions)
                self.assertIn("BotController", suggestions)
            finally:
                os.chdir(current)

    def test_plain_english_error_for_command_not_found(self) -> None:
        shell = SmartShell()
        self.assertEqual(
            shell._plain_english_error("does-not-exist", 127),
            "Command not found. Check spelling or install it.",
        )

    def test_external_failure_prints_explain_line(self) -> None:
        shell = SmartShell()
        with patch("smartsh.shell.subprocess.run") as mock_run, patch("builtins.print") as mock_print:
            mock_run.return_value.returncode = 127
            shell._run_external("does-not-exist")
            printed = [" ".join(str(arg) for arg in call.args) for call in mock_print.call_args_list]
            self.assertTrue(any("Command not found." in line for line in printed))

    def test_a_line_with_cd_runs_whole_and_the_shell_follows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "sub dir" / "deep").mkdir(parents=True)
            self.addCleanup(os.chdir, os.getcwd())
            shell = SmartShell(overrides={"learning_enabled": False, "fix_memory_enabled": False, "stats_enabled": False, "folder_jump_enabled": False})
            for program in filter(None, map(shutil.which, ("bash", "zsh", "fish", "sh"))):
                for line, ends, made in (
                    ("cd 'sub dir' && touch made", "sub dir", "sub dir/made"), ("cd 'sub dir'; touch made; cd ..", "", "sub dir/made"),
                    ("touch made && cd 'sub dir/deep'", "sub dir/deep", "made"), ("(cd 'sub dir' && touch made) || true", "", "sub dir/made"),
                    ("cd 'sub dir'; false", "sub dir", None), ("cd nope && touch made", "", None), ("cd 'sub dir'; exit 3", "", None),
                ):
                    if program.endswith("fish") and line.startswith("("):
                        continue
                    os.chdir(root)
                    with patch.dict(os.environ, {"SHELL": program}), redirect_stdout(io.StringIO()):
                        ok = shell._run_external(line)
                    self.assertEqual(os.getcwd(), str(root / ends) if ends else str(root), (program, line))
                    self.assertEqual(ok, made is not None, (program, line))
                    if made:
                        (root / made).unlink()
            os.chdir(root)
            with redirect_stdout(io.StringIO()):
                shell._run_external("cd 'sub dir'")
            self.assertEqual(os.getcwd(), str(root / "sub dir"))

    def test_a_shell_that_does_not_exist(self) -> None:
        shell = SmartShell(overrides={"learning_enabled": False, "fix_memory_enabled": False})
        for value in ("/no/such/shell", ""):
            with patch.dict("os.environ", {"SHELL": value}), patch("smartsh.shell.runner.run", return_value=(0, "")) as run:
                shell._run_external("true")
            self.assertIn(run.call_args.args[0][0], {"/bin/bash", "/bin/sh"})

    def test_sensitive_guard_first_attempt_blocks(self) -> None:
        shell = SmartShell()
        blocked = shell._handle_sensitive_guard("echo token=abc123")
        self.assertFalse(blocked)
        self.assertEqual(shell.pending_sensitive_confirmation, "echo token=abc123")


if __name__ == "__main__":
    unittest.main()
