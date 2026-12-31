"""Tab in the smartsh shell: subcommands, files and folders, with the quoting that the shell needs."""

from __future__ import annotations

import io
import subprocess
import threading
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from smartsh.complete import after_first_word, split_last

try:
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.document import Document
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
except ModuleNotFoundError:
    raise unittest.SkipTest("prompt_toolkit not installed") from None

from smartsh import shell as shell_mod
from test_shell_issues import ShellCase


class CompleteTests(ShellCase):
    def setUp(self) -> None:
        super().setUp()
        for name in ("Documents/deep", "Downloads", "my notes", ".hidden"):
            (self.dir / name).mkdir(parents=True)
        for name in ("README.md", "report.txt", "it's $5 (x).txt", "Documents/deep/file.py", ".env"):
            (self.dir / name).touch()

    def tab(self, typed: str) -> list[str]:
        """The whole line for every completion."""
        return [typed[: len(typed) + c.start_position] + c.text for c in self.shell.session.completer.get_completions(Document(typed), None)]

    def test_files_and_folders(self) -> None:
        for typed, lines in {
            "cat READ": ["cat README.md"], "cd Do": ["cd Documents/", "cd Downloads/"], "cd re": [], "cd Documents/d": ["cd Documents/deep/"],
            "python3 Documents/deep/f": ["python3 Documents/deep/file.py"], "cat .e": ["cat .env"], "cat x README.md > rep": ["cat x README.md > report.txt"],
            "cd Documents && ls ../D": [], "cat a; cat READ": ["cat a; cat README.md"], "sudo cat READ": ["sudo cat README.md"], "ls my": ["ls my\\ notes/"],
            "ls 'my": ["ls 'my notes/"], "ls my\\ n": ["ls my\\ notes/"], f"cat {self.dir}/READ": [f"cat {self.dir}/README.md"],
        }.items():
            if lines:
                self.assertEqual(self.tab(typed), lines, typed)
        self.assertEqual(after_first_word("cd re")[0], [])
        self.assertNotIn(".hidden/", [f.text for f in after_first_word("ls ")[0]])

    def test_the_shell_reads_the_name_back(self) -> None:
        for start in ("cat it", "cat it\\'", 'cat "it'):
            line = self.tab(start)[0]
            done = subprocess.run(["bash", "-c", line.replace("cat", "test -f", 1)], cwd=self.dir, check=False)
            self.assertEqual(done.returncode, 0, line)

    def test_subcommands_and_your_own_lines(self) -> None:
        (self.dir / "package.json").write_text('{"scripts": {"dev": "x"}}')
        (self.dir / "Makefile").write_text("build:\n\techo ok\n")
        self.assertEqual(self.tab("git sta"), ["git stage", "git stash", "git status"])
        self.assertIn("git status README.md", self.tab("git status "))
        self.assertIn("git status", self.tab("git "))
        self.assertIn("npm run dev", self.tab("npm run d"))
        self.assertIn("npm run dev README.md", self.tab("npm run dev "))
        self.assertIn("make build", self.tab("make b"))
        self.assertIn("make build README.md", self.tab("make build "))
        self.assertTrue(self.tab("gi"))

    def test_the_tab_key(self) -> None:
        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            shell = self.make()
            pipe.send_text("cat READ\t")
            threading.Timer(0.7, pipe.send_text, ["\rexit\r"]).start()  # the names are looked up in the background
            with patch.object(shell_mod.runner, "run", return_value=(0, "")) as run, redirect_stdout(io.StringIO()):
                shell.run()
        self.assertEqual(run.call_args.args[0][-1], "cat README.md")

    def test_split(self) -> None:
        for typed, expected in {"": ([], ""), "a": ([], "a"), "a ": (["a"], ""), "a 'b c": (["a"], "'b c"), "a|b c": (["b"], "c"), "a \\ b": (["a"], "\\ b"), "a '": (["a"], "'")}.items():
            self.assertEqual(split_last(typed), expected, typed)


if __name__ == "__main__":
    unittest.main()
