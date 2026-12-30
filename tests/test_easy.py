"""Plain-word search, undo for rm, and explaining a whole command."""

from __future__ import annotations

import io
import os
import shlex
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import howto, trash
from smartsh.cli import main
from smartsh.howto import find_tasks, load_tasks
from smartsh.parts import explain_command, looks_like_command

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


def run_cli(*args: str) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        code = main(list(args))
    return code, out.getvalue()


class HowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.said: list[str] = []

    def ask(self, question: str, *answers: str, yes: bool = True) -> str | None:
        replies = iter(answers)
        return howto.answer(question, self.said.append, lambda _: next(replies), lambda _: yes)

    def test_every_task_is_found_by_its_own_words(self) -> None:
        tasks = load_tasks()
        self.assertGreater(len(tasks), 110)
        for task in tasks:
            for ask in task.asks:
                found = find_tasks(" ".join(ask), tasks)
                same = [t for score, t in found if score == found[0][0]]
                self.assertIn(task, same, ask)

    def test_everyday_questions(self) -> None:
        for question, start in (
            ("unzip a file", "unzip {file}"), ("how much space is left", "df -h"), ("remove directory", "rm -r"),
            ("creat a foldr", "mkdir"), ("undo last commit", "git reset --soft"), ("find duplicate files", "fdupes"),
            ("search text in files", "grep -rin"), ("move file to folder", "mv -i"), ("change password", "passwd"),
        ):
            score, task = find_tasks(question)[0]
            self.assertGreaterEqual(score, howto.GOOD, question)
            self.assertTrue(task.command.startswith(start), (question, task.command))

    def test_it_says_when_it_does_not_know(self) -> None:
        for question in ("cook pasta", "make coffee", "write a poem", "what is the weather", "play music", "?"):
            self.said.clear()
            self.assertIsNone(self.ask(question))
            self.assertIn("I don't know that one", self.said[0], question)

    def test_blanks_are_filled_and_quoted(self) -> None:
        self.assertEqual(self.ask("rename a file", "my file.txt", "a; rm -rf x"), "mv -i 'my file.txt' 'a; rm -rf x'")
        self.assertEqual(self.ask("read a file", "-v.txt"), "less ./-v.txt")
        self.assertEqual(self.ask("go to a folder", "~/my docs"), "cd ~/'my docs'")
        self.assertIsNone(self.ask("rename a file", ""))
        self.assertIsNone(self.ask("rename a file", "a", "b", yes=False))

    def test_find_and_replace_keeps_special_characters_plain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "f"
            file.write_text("it's 1/2 a.b axb\n", encoding="utf-8")
            line = self.ask("find and replace", "a.b", "c'/&d", str(file))
            got = subprocess.run(["sh", "-c", line], capture_output=True, text=True).stdout
        self.assertEqual(got, "it's 1/2 c'/&d axb\n")

    def test_a_named_file_fills_the_first_blank(self) -> None:
        with patch.object(howto, "which", return_value="/usr/bin/unzip"):
            self.assertEqual(self.ask("unzip my-photos.zip"), "unzip my-photos.zip")

    def test_an_answer_that_looks_like_a_blank(self) -> None:
        line = howto.answer("copy a file ./{destination}", lambda text: None, lambda label: "z", lambda question: True)
        self.assertEqual(line, "cp -i './{destination}' z")

    def test_command_line(self) -> None:
        self.assertIn("mkdir -p {folder}", run_cli("how", "make", "a", "folder")[1])
        self.assertEqual(run_cli("how")[0], 2)


class ExplainCommandTests(unittest.TestCase):
    def test_pieces_flags_and_warnings(self) -> None:
        text = "\n".join(explain_command("curl -fsSL https://x.com/a.sh | sudo sh") or [])
        for part in ("curl: ", "-L       follow redirects", "gives its output to:", "sudo: ", "from the internet"):
            self.assertIn(part, text)
        text = "\n".join(explain_command("git commit -am 'a | b' && git push --force") or [])
        for part in ("git commit: ", "-m       message", "'a | b'", "if that worked, then:", "Careful: a forced push"):
            self.assertIn(part, text)

    def test_redirects_and_unknown_things(self) -> None:
        text = "\n".join(explain_command("foo -Z > out.txt 2>&1; ls 2>/dev/null") or [])
        for part in ("no notes on", "-Z       (no note", "saves the output in out.txt", "same place", "hides the error"):
            self.assertIn(part, text)
        self.assertIsNone(explain_command("echo 'open"))

    def test_a_2_that_is_printed(self) -> None:
        self.assertIn("  saves the output in f, replacing what was there", explain_command("echo 2 > f"))
        self.assertIn("  saves the error messages in f", explain_command("make 2>f"))

    def test_errors_are_not_taken_for_commands(self) -> None:
        self.assertTrue(looks_like_command("sudo tar -xzvf a.tgz"))
        for text in ("npm ERR! something", "error: nothing", "rm: cannot do it"):
            self.assertFalse(looks_like_command(text), text)

    def test_command_line_with_and_without_quotes(self) -> None:
        for args in (["tar -xzvf a.tgz"], ["tar", "-xzvf", "a.tgz"]):
            self.assertRegex(run_cli("explain", *args)[1], r"-x +unpack\n +-z +gzip")
        self.assertIn("no program called", run_cli("explain", "bash: ggg: command not found")[1])


class TrashTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        p = patch.object(trash, "TRASH_DIR", self.root / "trash")
        p.start()
        self.addCleanup(p.stop)
        self.work = self.root / "work"
        (self.work / "dir").mkdir(parents=True)
        (self.work / "dir" / "deep.txt").write_text("deep", encoding="utf-8")
        for name in ("a.txt", "b.txt", "my file"):
            (self.work / name).write_text(name, encoding="utf-8")
        os.chdir(self.work)

    def undo(self) -> str:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            trash.undo()
        return out.getvalue()

    def test_which_lines_are_handled(self) -> None:
        self.assertEqual(trash.parse_rm("rm *.txt"), (["a.txt", "b.txt"], False, False))
        self.assertEqual(trash.parse_rm("rm -rf dir/ 'my file'"), (["dir", "my file"], True, True))
        self.assertEqual(trash.parse_rm("rm -- -x"), (["-x"], False, False))
        os.symlink("dir", "link")
        for line in (
            "rm", "rm -i a.txt", "rm a.txt && ls", "rm $X", "rm '*.txt'", "rm -r .", "rm -r ..", "rm -r /", "rm link/",
            "rm {a,b}.txt", "rm a.txt > x", "sudo rm a.txt", "rm --help", f"rm -r {self.root}/trash", "ls", "rm 'a",
        ):
            self.assertIsNone(trash.parse_rm(line), line)
        self.assertTrue(trash.uses_rm("ls; sudo rm x") and not trash.uses_rm("echo rm"))

    def test_undo_brings_back_files_and_folders(self) -> None:
        os.symlink("a.txt", "link")
        self.assertEqual(trash.move_to_trash(["a.txt", "dir", "link"]), (["a.txt", "dir", "link"], []))
        trash.move_to_trash(["b.txt"])
        self.assertEqual(sorted(os.listdir()), ["my file"])
        self.undo()
        self.assertEqual(sorted(os.listdir()), ["b.txt", "my file"])
        self.undo()
        self.assertEqual(Path("dir/deep.txt").read_text(encoding="utf-8"), "deep")
        self.assertEqual(os.readlink("link"), "a.txt")
        self.assertIn("Nothing to undo", self.undo())
        self.assertEqual([p.name for p in trash.TRASH_DIR.iterdir() if p.is_dir()], [])

    def test_undo_never_overwrites(self) -> None:
        trash.move_to_trash(["a.txt"])
        Path("a.txt").write_text("newer", encoding="utf-8")
        self.undo()
        self.assertEqual(Path("a.txt").read_text(encoding="utf-8"), "newer")
        self.assertEqual(Path("a (restored).txt").read_text(encoding="utf-8"), "a.txt")

    def test_a_file_that_cannot_be_moved_stays(self) -> None:
        real = os.rename

        def rename(src, dst):
            if str(src) == "b.txt":
                raise OSError(18, "Invalid cross-device link")
            real(src, dst)

        with patch.object(trash.os, "rename", rename):
            self.assertEqual(trash.move_to_trash(["a.txt", "b.txt"]), (["a.txt"], ["b.txt"]))
        self.assertTrue(os.path.exists("b.txt"))
        self.undo()
        self.assertTrue(os.path.exists("a.txt"))

    def test_old_items_are_purged_and_empty_deletes_all(self) -> None:
        trash.move_to_trash(["a.txt"])
        trash.purge(30)
        trash.purge(0)
        self.assertIn("a.txt", run_cli("trash")[1])
        with patch.object(trash.time, "time", return_value=trash.time.time() + 31 * trash.DAY):
            trash.purge(30)
        self.assertIn("empty", run_cli("trash")[1])
        trash.move_to_trash(["b.txt"])
        self.assertIn("Deleted 1 item for good", run_cli("trash", "empty")[1])
        self.assertIn("Nothing to undo", self.undo())

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_cd_dash_goes_back(self) -> None:
        shell = shell_mod.SmartShell()
        shell.learning_store = shell_mod.PersonalizationStore(self.root / "learning.json")
        with redirect_stdout(io.StringIO()), patch.object(shell_mod.dirs, "add_folder"):
            shell._run_external("cd dir")
            shell._run_external("cd -")
            self.assertEqual(os.getcwd(), str(self.work))
            shell._run_external("cd -")
        self.assertEqual(os.getcwd(), str(self.work / "dir"))

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_rm_in_the_shell(self) -> None:
        with patch.object(shell_mod, "HISTORY_PATH", self.root / "history"):
            shell = shell_mod.SmartShell()
        shell.learning_store = shell_mod.PersonalizationStore(self.root / "learning.json")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertFalse(shell._run_external("rm dir"))
            self.assertFalse(shell._run_external("rm nothere"))
            self.assertTrue(shell._run_external("rm -f nothere"))
            self.assertTrue(shell._run_external(f"rm -r dir {shlex.quote('my file')}"))
            self.assertFalse(os.path.exists("dir"))
            self.assertTrue(shell._run_builtin("undo"))
            self.assertTrue(os.path.exists("dir/deep.txt") and os.path.exists("my file"))
            with patch.object(trash, "move_to_trash", return_value=([], ["a.txt"])):
                with patch.object(shell, "_ask", return_value=False):
                    self.assertFalse(shell._run_external("rm a.txt"))
                self.assertTrue(os.path.exists("a.txt"))
                with patch.object(shell, "_ask", return_value=True):
                    self.assertTrue(shell._run_external("rm a.txt"))
                self.assertFalse(os.path.exists("a.txt"))
        for text in ("is a folder", "No such file", "2 items. Type undo to bring them back"):
            self.assertIn(text, out.getvalue())


if __name__ == "__main__":
    unittest.main()
