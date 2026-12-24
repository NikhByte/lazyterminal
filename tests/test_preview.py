"""The damage preview: counts the right things, in time, and never deletes anything."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import preview as preview_mod
from smartsh.preview import human_size, preview


@unittest.skipIf(shutil.which("git") is None, "git not installed")
class PreviewTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        p = patch.dict(os.environ, {"HOME": str(self.root), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
        p.start()
        self.addCleanup(p.stop)
        self.work = self.root / "work"
        self.work.mkdir()
        os.chdir(self.work)
        for name in ("a.log", "b.log", "c.txt", "src/one.py", "src/deep/two.py", "with space/x", "it's*/y"):
            self.write(name)

    def write(self, name: str, text: str = "0123456789") -> None:
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)

    def tree(self) -> list[str]:
        return sorted(str(p) for p in self.root.rglob("*") if ".git/" not in str(p))

    def check(self, line: str, expected: str | None) -> None:
        with self.subTest(line=line):
            before = self.tree()
            self.assertEqual(preview(line, limit=5), expected)
            self.assertEqual(self.tree(), before)

    def test_wildcards_home_and_quotes(self) -> None:
        for line, expected in (
            ("rm -rf *", "7 files, 70 bytes"),
            ("rm -f *.log", "2 files, 20 bytes"),
            ("rm -rf ?.log [bc]*", "3 files, 30 bytes"),
            ("rm -rf ~/work/src", "2 files, 20 bytes"),
            ('rm -rf "$HOME/work/with space"', "1 file, 10 bytes"),
            ("rm -rf ${HOME}/work/s*", "2 files, 20 bytes"),
            ("rm -rf with\\ space", "1 file, 10 bytes"),
            ("rm -rf 'it'\"'\"'s*'", "1 file, 10 bytes"),
            ("rm -rf '*'", "nothing"),
            ("rm -rf '~'/work", "nothing"),
            ("sudo -u root rm -rf src", "2 files, 20 bytes"),
            ("rm -rf src src/deep ./src/ a.log", "3 files, 30 bytes"),
            ("rm -rf src && rm a.log; echo hi", "3 files, 30 bytes"),
            ("rm *", "3 files, 30 bytes"),  # without -r, rm leaves folders alone
        ):
            self.check(line, expected)

    def test_links_are_not_followed(self) -> None:
        os.symlink(self.work / "src", self.work / "link")
        size = os.lstat("link").st_size
        self.check("rm -rf link", f"1 file, {size} bytes")
        os.makedirs("box")
        os.symlink("..", "box/loop")
        self.check("rm -rf box", "1 file, 2 bytes")
        os.symlink("gone", "broken")
        self.check("rm broken", "1 file, 4 bytes")

    def test_missing_and_empty(self) -> None:
        self.check("rm -rf nope", "nothing")
        self.check("rm -rf nope a.log", "1 file, 10 bytes")
        os.makedirs("empty/inner")
        self.check("rm -rf empty", "2 empty folders")

    def test_lines_that_need_a_real_shell_have_no_preview(self) -> None:
        for line in (
            "rm -rf $DIR", "rm -rf $(ls)", "rm -rf `ls`", "rm -rf {a,b}.log", "cd src && rm -rf *", "rm -rf 'open",
            "(rm -rf src)", "rm -rf src > log", "rm -rf [^a]*", "rm -rf .", "ls", "git push --force", "", "rm -rf $HOMEX",
            "git --git-dir x clean -f", "git push --force origin clean",
        ):
            self.check(line, None)

    def test_changes_not_saved_in_git(self) -> None:
        self.git("init", "-q")
        self.write(".gitignore", "*.log\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        self.check("rm -rf src", "2 files, 20 bytes")
        self.write("src/one.py", "changed")
        self.write("src/new é.py", "new")
        self.write("src/skip.log", "ignored")
        os.remove("src/deep/two.py")
        self.check("rm -rf src", "3 files, 17 bytes, 2 with changes not saved in git")
        self.check("rm -rf ~/work/s*", "3 files, 17 bytes, 2 with changes not saved in git")
        self.check("rm a.log", "1 file, 10 bytes")
        text = preview("rm -rf ~/work", limit=5)  # the repository itself, seen from outside it
        self.assertIn("2 with changes not saved in git", text)

    def test_ignored_files_git_has_no_copy_of(self) -> None:
        self.git("init", "-q")
        self.write(".gitignore", ".env\n*.log\nnode_modules/\ndata/\n*.key\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        for name in ("src/.env", "src/skip.log", "src/node_modules/pkg/.env", "src/node_modules/pkg/i.js"):
            self.write(name)
        note = ". Git ignores and has no copy of: "
        self.check("rm -rf src", f"6 files, 60 bytes{note}src/.env")
        self.check("rm src/.env", f"1 file, 10 bytes{note}src/.env")
        self.check("rm -rf src/node_modules", "2 files, 20 bytes")
        self.check("git clean -fd", "nothing")
        self.check("git clean -fdx src", f"4 files, 40 bytes{note}src/.env")
        self.write("src/one.py", "changed")
        for name in ("data/db", "src/a.key", "src/b.key"):
            self.write(name)
        text = preview("rm -rf src data", limit=5)
        self.assertIn("1 with changes not saved in git" + note, text)
        self.assertTrue(text.endswith(" and 1 more"), text)
        self.assertIn("data/", text)

    def test_git_clean(self) -> None:
        self.git("init", "-q")
        self.write(".gitignore", "*.log\n")
        self.git("add", ".gitignore", "src")
        self.git("commit", "-qm", "x")
        self.write("né w/z")
        for line, expected in (
            ("git clean -f", "1 file, 10 bytes"),
            ("git clean -fd", "4 files, 40 bytes"),
            ("git clean -fdx", "6 files, 60 bytes"),
            ("git clean -fd 'with space'", "1 file, 10 bytes"),
            ("git clean -fdi", "4 files, 40 bytes"),
            ("git -C src clean -fd", "nothing"),
        ):
            self.check(line, expected)
        os.chdir(self.root)
        self.check("git -C work clean -fd", "4 files, 40 bytes")
        self.check("git clean -fd", None)  # not a repository here

    def test_a_big_folder_stops_in_time(self) -> None:
        for n in range(30):
            for m in range(100):
                self.write(f"big/{n}/{m}", "x")
        self.check("rm -rf big", "3,000 files, 3.0 KB")
        start = time.monotonic()
        text = preview("rm -rf big", limit=0.0)
        self.assertLess(time.monotonic() - start, 1.0)
        self.assertRegex(text, r"^more than [\d,]+ files?, over")

    def test_a_disk_that_does_not_answer(self) -> None:
        with patch.object(preview_mod, "_count", side_effect=lambda *a: time.sleep(1.5)):
            start = time.monotonic()
            self.assertIsNone(preview("rm -rf src", limit=0.1))
            self.assertLess(time.monotonic() - start, 1.0)

    def test_an_error_never_gets_in_the_way(self) -> None:
        with patch.object(preview_mod, "_count", side_effect=RuntimeError):
            self.assertIsNone(preview("rm -rf src"))

    def test_sizes(self) -> None:
        self.assertEqual([human_size(n) for n in (0, 999, 1234, 56_789, 1.2e9, 3e12)],
                         ["0 bytes", "999 bytes", "1.2 KB", "57 KB", "1.2 GB", "3.0 TB"])


class PreviewInTheShellTests(unittest.TestCase):
    def test_shown_before_the_question_unless_switched_off(self) -> None:
        try:
            from prompt_toolkit.application import create_app_session
            from prompt_toolkit.input import create_pipe_input
            from prompt_toolkit.output import DummyOutput

            from smartsh import shell as shell_mod
        except ModuleNotFoundError:
            self.skipTest("prompt_toolkit not installed")
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp).resolve() / "dir" / "f"
            file.parent.mkdir()
            file.write_text("12345", encoding="utf-8")
            for enabled in (True, False):
                out = io.StringIO()
                with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()), patch.object(
                    shell_mod, "HISTORY_PATH", Path(tmp) / "history"
                ), patch.object(shell_mod.stats, "record"):
                    shell = shell_mod.SmartShell(overrides={"damage_preview_enabled": enabled})
                    pipe.send_text(f"rm -rf {file.parent}\rnexit\r")
                    with redirect_stdout(out):
                        shell.run()
                self.assertIn("Careful:", out.getvalue())
                self.assertEqual("This affects: 1 file, 5 bytes" in out.getvalue(), enabled)
                self.assertTrue(file.exists())


if __name__ == "__main__":
    unittest.main()
