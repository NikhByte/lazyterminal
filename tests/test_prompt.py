"""The prompt on glass: what it shows, that it fits, and that slow questions never hold it up."""

from __future__ import annotations

import io
import os
import re
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import look

try:
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from prompt_toolkit.utils import get_cwidth

    from smartsh import prompt
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    prompt = None


def light(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@unittest.skipIf(prompt is None, "prompt_toolkit not installed")
class PromptTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve() / "shop"
        self.dir.mkdir()

    def repository(self) -> None:
        subprocess.run(["git", "init", "-q", "-b", "trunk", str(self.dir)], check=True)
        (self.dir / "package.json").write_text("{}")
        (self.dir / "a").touch()

    def ask(self, facts: "prompt.Facts", folder: Path) -> None:
        """Start the questions and wait for the answers."""
        before = set(threading.enumerate())
        facts.look_again(str(folder), lambda: None)
        for thread in set(threading.enumerate()) - before:
            thread.join(10)

    def test_what_it_shows(self) -> None:
        facts = prompt.Facts()
        self.assertRegex(" ".join(facts.pieces(str(self.dir), 200, False)), r"shop \d\d:\d\d$")
        self.repository()
        self.assertEqual(facts.pieces(str(self.dir), 200, False)[1], "trunk")  # at once, without asking git
        with patch.object(prompt.shutil, "which", return_value="/x/node"):
            real = prompt._output
            with patch.object(prompt, "_output", side_effect=lambda argv, folder=None: "v22.24.0\n" if argv[0] == "node" else real(argv, folder)):
                self.ask(facts, self.dir)
        self.assertEqual(facts.pieces(str(self.dir), 200, False)[1:3], ["trunk +2", "node 22.24"])
        (self.dir / "src").mkdir()
        facts.versions["node", str(self.dir / "src")] = "22.24"
        self.assertEqual(facts.pieces(str(self.dir / "src"), 200, True)[1:3], ["\ue0a0 trunk +2", "\ue718 22.24"])

    def test_versions(self) -> None:
        for program, text, expected in (("python3", "Python 3.13.1\n", "3.13"), ("rustc", "rustc 1.84.0 (x 2025)\n", "1.84"), ("go", "go version go1.23.4 linux/amd64\n", "1.23"), ("node", "", None)):
            facts = prompt.Facts()
            with patch.object(prompt, "_output", return_value=text):
                facts._ask_version(program, "/x", lambda: None)
            self.assertEqual(facts.versions.get((program, "/x")), expected)

    def test_one_question_at_a_time_and_again_when_the_program_changed(self) -> None:
        self.repository()
        facts, asked, done = prompt.Facts(), [], threading.Event()

        def answer(argv: list[str], folder: str) -> str:
            asked.append(argv[0])
            done.wait(5)
            return "v20.1.0" if argv[0] == "node" else ""

        with patch.object(prompt, "_output", side_effect=answer), patch.object(prompt.shutil, "which", return_value="/a/node") as which:
            before = set(threading.enumerate())
            for _ in range(5):
                facts.look_again(str(self.dir), lambda: None)
            done.set()
            [thread.join(10) for thread in set(threading.enumerate()) - before]
            self.assertEqual(sorted(asked), ["git", "node"])
            self.ask(facts, self.dir)
            self.assertEqual(sorted(asked), ["git", "git", "node"])
            which.return_value = "/venv/node"
            self.ask(facts, self.dir)
            self.assertEqual(asked.count("node"), 2)

    def test_it_does_not_wait(self) -> None:
        self.repository()
        facts, done = prompt.Facts(), threading.Event()
        with patch.object(prompt, "_output", side_effect=lambda *a: done.wait(5) and ""):
            start = time.perf_counter()
            facts.look_again(str(self.dir), lambda: None)
            facts.pieces(str(self.dir), 100, True)
            self.assertLess(time.perf_counter() - start, 0.2)
            done.set()

    def test_it_takes_half_of_the_window_at_most(self) -> None:
        self.repository()
        subprocess.run(["git", "-C", str(self.dir), "symbolic-ref", "HEAD", "refs/heads/" + "a-very-long-branch-name-" * 4], check=True)
        facts = prompt.Facts()
        for columns in range(20, 200, 7):
            for shapes in (True, False):
                drawn = prompt.draw(facts.pieces(str(self.dir), columns, shapes), False, shapes)
                self.assertLessEqual(prompt.width_of(drawn), max(16, columns // 2) + 6, (columns, shapes))
        self.assertIn("…", look.shorten("a" * 40, 24))
        self.assertEqual(len(look.shorten("a" * 40, 24)), 24)

    def test_every_piece_is_readable(self) -> None:
        for shapes in (True, False):
            for failed in (True, False):
                for style, text in prompt.draw(["~/shop", "main +2", "node 22", "17:15"], failed, shapes):
                    colours = re.findall(r"#[0-9a-f]{6}", style)
                    if re.search(r"\w|❯", text) and not re.search("[\ue000-\uf8ff]", text):
                        low, high = sorted(map(light, colours))
                        self.assertGreater((high + 0.05) / (low + 0.05), 4.5, (style, text))
        for place in range(0, 100, 5):
            behind = light(prompt.fade(place, 100))
            for text in (look._WARM["ink"], look.GLASS_DIM):
                self.assertGreater((light(text) + 0.05) / (behind + 0.05), 4.5, (place, text))

    def test_a_long_command_keeps_its_glass(self) -> None:
        class Input:
            lineno, width, fragments = 0, 80, []

        glass = prompt.Glass(lambda: 20, lambda: True)
        for length in (0, 30, 58, 59, 60, 200):
            Input.fragments = [("", "x" * length)]
            out = glass.apply_transformation(Input).fragments
            text = "".join(t for _, t in out)
            self.assertTrue(all(style.startswith("bg:#") for style, _ in out), length)
            self.assertEqual(text, "x" * length + " " * max(0, 59 - length), length)

    def test_multiline_and_rprompt_with_glass(self) -> None:
        class Input:
            lineno, width, fragments = 1, 80, [("", "echo bye")]

        glass = prompt.Glass(lambda: 20, lambda: True, lambda: 10)
        cont = glass.apply_transformation(Input).fragments
        self.assertTrue(all(style.startswith("bg:#") for style, _ in cont))
        self.assertEqual("".join(t for _, t in cont), "echo bye")

        Input.lineno, Input.width, Input.fragments = 0, 100, [("", "ls")]
        short = glass.apply_transformation(Input).fragments
        self.assertLessEqual(20 + sum(get_cwidth(t) for _, t in short), 87)

    def test_shapes_only_where_the_terminal_draws_them(self) -> None:
        for env, expected in (({"TERM": "xterm-kitty"}, True), ({"TERM": "xterm-256color"}, False), ({"TERM": "xterm-256color", "TERM_PROGRAM": "WezTerm"}, True), ({"TERM": "xterm-kitty", "TMUX": "x"}, False)):
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(prompt.has_shapes(), expected, env)
        self.assertFalse(re.search("[\ue000-\uf8ff]", "".join(t for _, t in prompt.draw(["a", "b"], False, False))))


@unittest.skipIf(prompt is None, "prompt_toolkit not installed")
class CardTests(unittest.TestCase):
    ROWS = [[("bad", "✗"), ("", " " + "It went wrong for a reason that takes many words to explain. " * 3)], [("dim", "  This may help: npm install")]]

    def test_the_card(self) -> None:
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        for columns in (40, 80, 200):
            with patch("shutil.get_terminal_size", return_value=os.terminal_size((columns, 30))), redirect_stdout(Terminal()):
                lines = [re.sub(r"\x1b\[[\d;]*m", "", line) for line in look.card(self.ROWS, "warm", "2s")]
            self.assertEqual({get_cwidth(line) for line in lines}, {min(110, columns - 1)})
            self.assertTrue(lines[0].endswith("2s "))
            self.assertEqual(" ".join(" ".join(lines).replace(" 2s ", " ").split()), " ".join("".join(t for row in self.ROWS for _, t in [*row, ("", " ")]).split()))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(look.card(self.ROWS[1:], "warm"), ["  This may help: npm install"])

    def test_colours_stay_on_their_words(self) -> None:
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        rows = [[("", "  " + "go " * 30), ("accent", "HERE"), ("", " go" * 20)], [("", "x" * 90), ("accent", "HERE")]]
        for columns in range(32, 90):
            with patch("shutil.get_terminal_size", return_value=os.terminal_size((columns, 30))), redirect_stdout(Terminal()):
                lines = look.card(rows, "warm", "２ｓ")
            amber = re.findall(r"38;2;242;180;92[^m]*m([^\x1b]*)", "".join(lines))
            self.assertEqual("".join(amber).replace(" ", ""), "HEREHERE", columns)
            self.assertEqual({get_cwidth(re.sub(r"\x1b\[[\d;]*m", "", line)) for line in lines}, {columns - 1})

    def test_wide_characters_stay_inside_card_width(self) -> None:
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        rows = [[("", "日本語テスト" * 3), ("accent", "MARK"), ("", " end " + "x" * 20), ("bad", "TAIL")]]
        with patch("shutil.get_terminal_size", return_value=os.terminal_size((36, 30))), redirect_stdout(Terminal()):
            lines = look.card(rows, "warm", "")
        self.assertEqual({get_cwidth(re.sub(r"\x1b\[[\d;]*m", "", line)) for line in lines}, {35})
        amber = "".join(re.findall(r"38;2;242;180;92[^m]*m([^\x1b]*)", "".join(lines)))
        bad = "".join(re.findall(r"38;2;255;143;122[^m]*m([^\x1b]*)", "".join(lines)))
        self.assertEqual(amber.replace(" ", ""), "MARK")
        self.assertEqual(bad.replace(" ", ""), "TAIL")

    def test_in_the_shell(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            with patch.object(shell_mod, "HISTORY_PATH", Path(tmp) / "history"):
                shell = shell_mod.SmartShell(overrides={"learning_enabled": False, "header_enabled": False, "fix_memory_enabled": False})
            seen = []
            pipe.send_text("echo " + "word " * 80 + "\rfalse\rexit\r")
            with patch.object(shell_mod.look, "pick", return_value="warm"), patch.object(shell_mod.runner, "run", side_effect=[(0, ""), (126, "")]):
                shell.session.app.after_render += lambda _: seen.append((shell._prompt()[-1][0], shell.last_failure is not None))
                with redirect_stdout(io.StringIO()) as out:
                    shell.run()
            self.assertTrue(any("#ff8f7a" in style for style, failed in seen if failed))
            self.assertFalse(any("#ff8f7a" in style for style, failed in seen if not failed))
            self.assertIn("not executable", out.getvalue())


if __name__ == "__main__":
    unittest.main()
