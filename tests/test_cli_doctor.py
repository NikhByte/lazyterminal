from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from smartsh import __version__, doctor
from smartsh.cli import main


class CliTests(unittest.TestCase):
    def run_cli(self, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_version(self) -> None:
        code, out, _ = self.run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertIn(__version__, out)

    def test_help(self) -> None:
        code, out, _ = self.run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("doctor", out)

    def test_unknown_option(self) -> None:
        code, _, err = self.run_cli(["--nope"])
        self.assertEqual(code, 2)
        self.assertIn("unknown option", err)

    def test_doctor_runs(self) -> None:
        code, out, _ = self.run_cli(["doctor"])
        self.assertIn("doctor", out)
        self.assertIn(code, (0, 1))


class DoctorTests(unittest.TestCase):
    def test_old_python_reports_fix(self) -> None:
        with patch.object(doctor.sys, "version_info", (3, 8, 0, "final", 0)):
            ok, message, fix = doctor._check_python()
        self.assertFalse(ok)
        self.assertIn("too old", message)
        self.assertTrue(fix)

    def test_missing_bash_reports_fix(self) -> None:
        with patch.object(doctor.shutil, "which", return_value=None):
            ok, _, fix = doctor._check_bash()
        self.assertFalse(ok)
        self.assertIn("bash", fix)

    def test_path_check_flags_missing_local_bin(self) -> None:
        with patch.object(doctor.shutil, "which", return_value=None), patch.dict(
            doctor.os.environ, {"PATH": "/usr/bin"}
        ):
            ok, _, fix = doctor._check_path()
        self.assertFalse(ok)
        self.assertIn(".bashrc", fix)


if __name__ == "__main__":
    unittest.main()


class WelcomeTests(unittest.TestCase):
    def test_welcome_shown_once(self) -> None:
        import tempfile
        from pathlib import Path

        from smartsh import shell as shell_mod

        if not hasattr(shell_mod, "WELCOME_MARKER"):
            self.skipTest("shell not importable")
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "welcome_shown"
            with patch.object(shell_mod, "WELCOME_MARKER", marker):
                obj = shell_mod.SmartShell.__new__(shell_mod.SmartShell)
                out = io.StringIO()
                with redirect_stdout(out):
                    obj._show_banner()
                    obj._show_banner()
                text = out.getvalue()
        self.assertEqual(text.count("Welcome to smartsh"), 1)
        self.assertIn("Ctrl-Space opens command menu", text)
