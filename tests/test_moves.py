"""Undo for mv and cp: every line really runs, in a throwaway folder with its own trash."""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import moves, trash

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


class MoveCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.dir = self.root / "work"
        self.dir.mkdir()
        p = patch.object(trash, "TRASH_DIR", self.root / "trash")
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        for name, text in (("a", "A"), ("b", "B"), ("two words", "W"), ("dir/x", "X"), ("dir/deep/y", "Y"), ("into/a", "old A")):
            path = self.dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def files(self) -> dict[str, str]:
        return {str(p.relative_to(self.dir)): p.read_text() for p in sorted(self.dir.rglob("*")) if p.is_file()}

    def run_line(self, line: str) -> bool:
        """Whether undo covers it."""
        change = moves.begin(line)
        os.system(f"{line} 2>/dev/null")
        if change:
            moves.finish(change)
        return change is not None

    def undo(self) -> str:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            trash.undo()
        return out.getvalue()


class MoveTests(MoveCase):
    def test_every_covered_line_can_be_taken_back(self) -> None:
        before = self.files()
        for line in ("mv a c", "mv a b", "mv -f a b", "mv a into", "mv a b into", "mv a b into/", "mv dir other", "mv dir into", "mv 'two words' c",
                     "mv -- a c", "mv ./a c", f"mv {self.dir}/a c", "cp a c", "cp a b", "cp a into", "cp a b dir", "cp -r dir other", "cp -a dir into",
                     "cp 'two words' b", "cp -p a b"):
            self.assertTrue(self.run_line(line), line)
            self.assertNotEqual(self.files(), before, line)
            self.undo()
            self.assertEqual(self.files(), before, line)

    def test_several_steps_back_across_rm_mv_and_cp(self) -> None:
        before = self.files()
        self.run_line("mv a c")
        self.run_line("cp c b")
        trash.move_to_trash(["c"])
        for _ in range(3):
            self.undo()
        self.assertEqual(self.files(), before)
        self.assertIn("Nothing to undo", self.undo())  # not the copy that undo itself removed

    def test_lines_that_are_left_alone(self) -> None:
        os.symlink("a", "link")
        for line in ("mv nope c", "mv a", "mv a b c", "mv a a", "mv a nodir/", "mv a nodir/x", "mv -n a b", "mv -i a b", "mv -t into a", "cp dir other", "cp -r dir/ into",
                     "cp a link", "cp -r dir into/..", "mv a $X", "mv a b && ls", "mv 'a*' c", "ls a b", "sudo mv a c", "mv a dir/deep dir/../dir/a", "", "mv '"):
            self.assertIsNone(moves.begin(line), line)
        os.makedirs("into/dir")
        self.assertIsNone(moves.begin("cp -r dir into"))  # would merge
        self.assertEqual(list((self.root / "trash").iterdir()) if (self.root / "trash").exists() else [], [])

    def test_a_copy_that_was_edited_stays_and_so_does_what_it_replaced(self) -> None:
        self.run_line("cp a b")
        time.sleep(0.02)
        Path("b").write_text("my new work")
        text = self.undo()
        self.assertIn("changed since", text)
        self.assertEqual((Path("b").read_text(), Path("b (restored)").read_text()), ("my new work", "B"))
        self.run_line("cp -r dir other")
        time.sleep(0.02)
        Path("other/deep/new").write_text("n")
        self.assertIn("changed since", self.undo())
        self.assertTrue(Path("other/deep/new").exists())

    def test_nothing_is_ever_overwritten_by_undo(self) -> None:
        self.run_line("mv a c")
        Path("a").write_text("new a")
        self.undo()
        self.assertEqual((Path("a").read_text(), Path("a (restored)").read_text()), ("new a", "A"))
        self.run_line("mv b into/a")
        os.remove("into/a")
        self.assertIn("not there any more", self.undo())
        self.assertEqual(Path("into/a").read_text(), "old A")

    def test_a_command_that_fails_halfway(self) -> None:
        change = moves.begin("mv a b into")
        shutil.move("a", "into/a")  # and then it stopped
        moves.finish(change)
        self.undo()
        self.assertEqual((Path("a").read_text(), Path("into/a").read_text()), ("A", "old A"))
        change = moves.begin("mv a b")
        moves.finish(change)  # did nothing at all
        self.assertIn("Nothing to undo", self.undo())
        self.assertEqual(len(list((self.root / "trash").glob("[0-9]*"))), 0)

    def test_links_and_big_files(self) -> None:
        os.symlink("a", "link")
        self.assertTrue(self.run_line("mv link moved"))
        self.undo()
        self.assertEqual(os.readlink("link"), "a")
        with patch.object(moves, "COPY_LIMIT", 0):
            self.assertIsNone(moves.begin("mv a b"))
        with patch.object(moves, "MAX_LOOK", 1):
            self.run_line("cp -r dir other")
        self.assertIn("stays", self.undo())

    def test_the_trash_lists_them(self) -> None:
        self.run_line("mv a c")
        out = io.StringIO()
        with redirect_stdout(out):
            trash.trash_main([])
        self.assertIn(f"mv      {self.dir}/a -> {self.dir}/c", out.getvalue())

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_in_the_shell(self) -> None:
        with patch.object(shell_mod, "HISTORY_PATH", self.root / "history"):
            shell = shell_mod.SmartShell(overrides={"learning_enabled": False, "fix_memory_enabled": False, "stats_enabled": False})
        out, before = io.StringIO(), self.files()
        with patch.dict(os.environ, {"SHELL": "/bin/sh"}), redirect_stdout(out):
            shell._run_external("mv a b")
            self.assertNotEqual(self.files(), before)
            shell._run_builtin("undo")
            self.assertEqual(self.files(), before)
            shell.cfg["undo_enabled"] = False
            shell._run_external("cp a b")
            shell._run_builtin("undo")
        self.assertIn("Replaced 1 file. Type undo", out.getvalue())
        self.assertIn("Nothing to undo", out.getvalue())


if __name__ == "__main__":
    unittest.main()
