"""Passwords and keys in what a commit would add."""

from __future__ import annotations

import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import leaks

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None

# put together here, so that no scanner takes this file for a leak
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
GITHUB = "ghp" + "_" + "a1B2" * 9


class LeakTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.git("init", "-q")
        self.write("app.py", "one\ntwo\nthree\n")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.dir, check=True)

    def write(self, name: str, text: str) -> None:
        (self.dir / name).write_text(text, encoding="utf-8")

    def find(self, line: str = "git commit -m x") -> list[str]:
        return leaks.find(line, str(self.dir))

    def test_only_what_the_commit_adds(self) -> None:
        self.write("app.py", f"one\ntwo\nkey = '{AWS}'\n")
        self.assertEqual(self.find(), [])  # not staged
        for line in ("git commit -am x", "git commit --all", "git add app.py && git commit -m x", "git add . && git commit"):
            self.assertEqual(self.find(line), ["app.py:3 holds an access key or token"], line)
        self.git("add", ".")
        self.assertEqual(self.find(), ["app.py:3 holds an access key or token"])
        for line in ("git status", "cd x && git commit", "git commit --dry-run", "echo git commit", "git push"):
            self.assertEqual(self.find(line), [], line)

    def test_new_and_private_files(self) -> None:
        self.write(".env", "A=1\n")
        self.write(".env.example", "A=\n")
        self.write("new file.txt", f"x\n{GITHUB}\n")
        self.assertEqual(self.find("git commit -am x"), [])  # -a leaves new files out
        self.assertEqual(set(self.find("git add -A && git commit -m x")), {".env is a private file", "new file.txt:2 holds an access key or token"})
        self.write(".gitignore", ".env\n")
        self.assertNotIn(".env is a private file", self.find("git add . && git commit -m x"))

    def test_what_looks_secret(self) -> None:
        for text in ("-----BEGIN RSA PRIVATE KEY-----", 'password = "kX92!vbQp1"', "'api_key': 'q8w7e6r5t4'", 'DB_PASSWORD: "s3cure-Pw"',
                     "url = 'postgres://app:9fK2mmQ@db/x'", f"x {GITHUB}"):
            self.assertTrue(leaks.looks_secret(text), text)
        for text in ('password = "changeme"', 'password = os.environ["PASSWORD"]', "token = get_token()", 'password = "your-password-here"',
                     "postgres://postgres:postgres@localhost", 'token: "${TOKEN}"', "password: str", 'label = "Password"', 'tokenizer = "bert-base-x"',
                     "AKIA is how they start"):
            self.assertEqual(leaks.looks_secret(text), "", text)

    def test_outside_git_and_the_value_is_never_shown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(leaks.find("git commit -m x", tmp), [])
        self.write("a.py", f"k='{AWS}'")
        self.assertNotIn("AKIA", " ".join(self.find("git add a.py && git commit")))

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_the_shell_asks(self) -> None:
        self.write("a.py", f"k='{AWS}'")
        self.git("add", ".")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        for answer, enabled, runs in ((False, True, 0), (True, True, 1), (False, False, 1)):
            with patch.object(shell_mod, "HISTORY_PATH", self.dir / "history"):
                shell = shell_mod.SmartShell(overrides={"secret_check_enabled": enabled, "stats_enabled": False})
            out = io.StringIO()
            with patch.object(shell.session, "prompt", side_effect=["git commit -m x", "exit"]), patch.object(shell, "_ask", return_value=answer):
                with patch.object(shell, "_run_external") as ran, redirect_stdout(out):
                    shell.run()
            self.assertEqual(ran.call_count, runs)
            self.assertEqual("a.py:1 holds" in out.getvalue(), enabled)

    def test_files_named_by_the_commit(self) -> None:
        self.write("app.py", f"one\nkey = {AWS}\n")
        for line in ("git commit app.py -m x", "git commit -m x app.py", "git commit -m x -- app.py", "git commit --author me -m x app.py"):
            self.assertEqual(leaks.find(line, str(self.dir)), ["app.py:2 holds an access key or token"], line)
        self.assertEqual(leaks.find("git commit -m app.py", str(self.dir)), [])

    def test_in_another_folder(self) -> None:
        self.write("app.py", f"one\nkey = {AWS}\n")
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(len(leaks.find(f"git -C {self.dir} commit -am x", other)), 1)
            self.assertEqual(len(leaks.find(f"git -C {self.dir} add app.py && git -C {self.dir} -c a.b=c commit -m x", other)), 1)

    def test_add_all_in_a_subfolder_takes_the_whole_repository(self) -> None:
        (self.dir / "sub").mkdir()
        self.write("new.py", f"key = {AWS}\n")
        self.assertEqual(len(leaks.find("git add -A && git commit -m x", str(self.dir / "sub"))), 1)
        self.assertEqual(leaks.find("git add . && git commit -m x", str(self.dir / "sub")), [])


if __name__ == "__main__":
    unittest.main()
