from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import __version__, config, doctor, integration
from smartsh.cli import main
from smartsh.explain import explain_failure


class CliTests(unittest.TestCase):
    def run_cli(self, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_version(self) -> None:
        code, out, _ = self.run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(out, f"smartsh {__version__}\n")

    def test_help(self) -> None:
        code, out, _ = self.run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("doctor", out)

    def test_unknown_option(self) -> None:
        code, _, err = self.run_cli(["--nope"])
        self.assertEqual(code, 2)
        self.assertIn("unknown option", err)

    def test_unknown_command(self) -> None:
        self.assertIn("unknown command 'nope'", self.run_cli(["nope"])[2])
        self.assertEqual(self.run_cli(["undo", "x"])[2], "usage: smartsh undo\n")

    def test_commands_of_the_shell_say_so(self) -> None:
        for name in ("here", "config", "reload", "learning"):
            code, out, err = self.run_cli([name])
            self.assertEqual((code, out, err.count("\n")), (2, "", 1), name)
            self.assertIn(f"smartsh {name}", err)
            self.assertIn("inside the smartsh shell", err)

    def test_doctor_runs(self) -> None:
        code, out, _ = self.run_cli(["doctor"])
        self.assertIn("doctor", out)
        self.assertIn(code, (0, 1))


    def test_doctor_reports_bad_config_without_rewriting_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            invalid = '{\n  "setting":,\n}'
            path.write_text(invalid, encoding="utf-8")
            with patch.object(config, "CONFIG_PATH", path):
                code, out, _ = self.run_cli(["doctor"])
            self.assertEqual(code, 1)
            self.assertIn("invalid JSON", out)
            self.assertIn("line 2", out)
            self.assertIn("fix:", out)
            self.assertEqual(path.read_text(encoding="utf-8"), invalid)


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


    def test_config_missing_is_normal_and_not_created(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            with patch.object(config, "CONFIG_PATH", path):
                ok, message, fix = doctor._check_config()
            self.assertTrue(ok)
            self.assertIn("not created", message)
            self.assertFalse(fix)
            self.assertFalse(path.exists())

    def test_config_valid_object_is_not_modified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            valid = '{"autocorrect_enabled": false}'
            path.write_text(valid, encoding="utf-8")
            with patch.object(config, "CONFIG_PATH", path):
                ok, _, fix = doctor._check_config()
            self.assertTrue(ok)
            self.assertFalse(fix)
            self.assertEqual(path.read_text(encoding="utf-8"), valid)

    def test_config_rejects_non_object_and_non_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            with patch.object(config, "CONFIG_PATH", path):
                for raw, expected in ((b'[]', "JSON object"), (b'\xff', "UTF-8")):
                    with self.subTest(raw=raw):
                        path.write_bytes(raw)
                        ok, message, fix = doctor._check_config()
                        self.assertFalse(ok)
                        self.assertIn(expected, message)
                        self.assertTrue(fix)
                        self.assertEqual(path.read_bytes(), raw)

    def test_config_unreadable_reports_fix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{}", encoding="utf-8")
            with patch.object(config, "CONFIG_PATH", path), patch.object(
                Path, "read_text", side_effect=PermissionError(13, "Permission denied")
            ):
                ok, message, fix = doctor._check_config()
            self.assertFalse(ok)
            self.assertIn("unreadable", message)
            self.assertTrue(fix)


class TimeLimitTests(unittest.TestCase):
    def test_code_124_is_explained(self) -> None:
        for line in ("timeout 1 sleep 5", "./run-tests"):
            self.assertIn("time limit", explain_failure(line, 124))


class PrefixTests(unittest.TestCase):
    def test_what_stands_before_the_command_does_not_matter(self) -> None:
        for before in ("", "sudo ", "sudo -u root ", "X=1 ", "A=b sudo -n "):
            self.assertIn(f"Did you mean: {before}git status", explain_failure(f"{before}git stauts", 1))
            self.assertIn("No matches", explain_failure(f"{before}grep a b", 1))


class WelcomeTests(unittest.TestCase):
    def test_welcome_shown_once(self) -> None:
        import tempfile
        from pathlib import Path

        try:
            from smartsh import shell as shell_mod
        except ModuleNotFoundError:
            self.skipTest("prompt_toolkit not installed")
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
        self.assertIn("smartsh: Ctrl+K searches", text)


class ExplainTests(unittest.TestCase):
    def setUp(self) -> None:
        from smartsh.explain import explain_failure

        self.explain = explain_failure

    def test_command_specific_messages(self) -> None:
        cases = [
            ("grep foo file", 1, "No matches"),
            ("diff a b", 1, "differ"),
            ("curl http://x", 6, "resolve"),
            ("curl http://x", 7, "refused"),
            ("ssh host", 255, "SSH"),
            ("make", 2, "build failed"),
            ("sudo make", 2, "build failed"),
            ("ls /nope", 2, "file or folder"),
            ("node x.js", 127, "Node.js"),
            ("sleep 1", 137, "memory"),
            ("prog", 139, "segmentation"),
            ("yes | head", 141, "closed"),
            ("cargo test", 101, "Cargo failed"),
            ("go test ./...", 1, "go command failed"),
            ("kubectl get pods", 1, "kubectl failed"),
            ("terraform apply", 1, "Terraform failed"),
            ("terraform plan -detailed-exitcode", 2, "pending changes"),
        ]
        for line, code, expect in cases:
            with self.subTest(line=line, code=code):
                self.assertIn(expect, self.explain(line, code))

    def test_git_outside_repo(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            msg = self.explain("git status", 128, cwd=tmp)
        self.assertIn("not a git repository", msg)

    def test_generic_fallbacks(self) -> None:
        self.assertEqual(self.explain("whatever", 3), "Command failed with exit code 3.")
        self.assertEqual(self.explain("(exit 2)", 2), "Wrong options or arguments (exit code 2).")
        self.assertIn("SIGTERM", self.explain("x", -15))
        self.assertIn("Command not found", self.explain("nope", 127))


class IntegrationTests(unittest.TestCase):
    def test_init_snippets(self) -> None:
        for shell, marker in (("bash", "command_not_found_handle()"), ("zsh", "command_not_found_handler()")):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["init", shell])
            self.assertEqual(code, 0)
            self.assertIn(marker, out.getvalue())
            self.assertIn("why()", out.getvalue())

    def test_init_unknown_shell(self) -> None:
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = main(["init", "tcsh"])
        self.assertEqual(code, 2)
        self.assertIn("unknown shell", err.getvalue())

    def test_fix_corrects_typo_and_quotes_args(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = integration.fix_main(["--", "gti", "commit", "-m", "a b"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), "git commit -m 'a b'")

    def test_fix_no_match(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = integration.fix_main(["--", "qqqqzzzzxxxx"])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")

    def test_fix_risky_is_refused_without_terminal(self) -> None:
        out = io.StringIO()
        with patch.object(integration, "_ask_tty", return_value=False), redirect_stdout(out), redirect_stderr(
            io.StringIO()
        ):
            code = integration.fix_main(["--", "rmm", "-rf", "/tmp/x"])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")

    def test_explain_command(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = main(["explain", "1", "grep", "x", "y"])
        self.assertEqual(code, 0)
        self.assertIn("No matches", out.getvalue())


class PathDiscoveryTests(unittest.TestCase):
    def test_unreadable_entries_are_skipped(self) -> None:
        import os
        import tempfile
        from pathlib import Path

        from smartsh import personalization

        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "goodcmd"
            good.write_text("#!/bin/sh\n")
            good.chmod(0o755)
            real_is_file = Path.is_file

            def flaky(self):
                if self.name == "badcmd":
                    raise PermissionError(13, "Permission denied")
                return real_is_file(self)

            (Path(tmp) / "badcmd").write_text("x")
            with patch.dict(os.environ, {"PATH": tmp + os.pathsep + "/definitely/not/a/dir"}), patch.object(
                Path, "is_file", flaky
            ):
                found = personalization.discover_path_commands()
        self.assertIn("goodcmd", found)
        self.assertNotIn("badcmd", found)


if __name__ == "__main__":
    unittest.main()
