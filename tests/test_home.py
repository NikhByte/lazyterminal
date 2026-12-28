"""The home screen: what it knows, the search, the keys, and the look in every theme and size."""

from __future__ import annotations

import io
import os
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import checks, config, settings, stats
from smartsh.cli import main
from smartsh.config import default_config

try:
    from prompt_toolkit.data_structures import Size
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from prompt_toolkit.utils import get_cwidth

    from smartsh import glass, home, howto
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    home = None

UP, DOWN, TAB, ENTER, ESC, CTRL_T, CTRL_U, CTRL_W = "\x1b[A", "\x1b[B", "\t", "\r", "\x1b", "\x14", "\x15", "\x17"
COLOUR = {"COLORTERM": "truecolor", "TERM": "xterm-256color"}


def light(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@unittest.skipIf(home is None, "prompt_toolkit not installed")
class HomeCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.learning = self.dir / "learning.json"
        env = {k: v for k, v in os.environ.items() if k not in {"NO_COLOR", "SSH_CONNECTION", "VIRTUAL_ENV"}}
        for p in (
            patch.object(config, "CONFIG_DIR", self.dir),
            patch.object(config, "CONFIG_PATH", self.dir / "config.json"),
            patch.object(stats, "STATS_PATH", self.dir / "stats.json"),
            patch.dict(os.environ, {**env, **COLOUR}, clear=True),
        ):
            p.start()
            self.addCleanup(p.stop)
        store = shell_mod.PersonalizationStore(self.learning)
        for command, folder in (("git push", "/b"), ("docker ps", "/b"), ("docker compose up -d", str(self.dir)), ("make", str(self.dir))):
            store.record_success(command, folder, None)

    def home(self, failure=None, **cfg) -> "home.Home":
        return home.Home(str(self.dir), {**default_config(), **cfg}, failure, self.learning)

    def failure(self) -> "home.Failure":
        return home.Failure("npm start", 1, "Node.js cannot find 'x'.", "npm install", "npm ci")


class HomeTests(HomeCase):
    def lines(self, query: str = "", **kwargs) -> list[str]:
        return [i.line for i in self.home(self.failure()).items(query, **kwargs)]

    def test_the_fix_comes_first_then_this_folder(self) -> None:
        self.assertEqual(self.lines()[:3], ["npm ci", "make", "docker compose up -d"])
        self.assertIn("git push", self.lines())
        self.assertNotIn("git push", self.lines(only_here=True))
        self.assertEqual(self.lines("docker")[:2], ["docker compose up -d", "docker ps"])
        self.assertEqual(self.lines("ps dock")[0], "docker ps")

    def test_the_search_covers_recipes_built_ins_themes_and_settings(self) -> None:
        data = self.home()
        self.assertTrue(any(i.line == "how disk space" or "df" in i.line for i in data.items("free disk space")))
        self.assertIn("smartsh doctor", [i.line for i in data.items("installation")])
        self.assertEqual([i.theme for i in data.items("theme neon") if i.theme], ["neon"])
        self.assertIn("undo_enabled", [i.setting for i in data.items("setting undo")])
        self.assertEqual(data.items("zzqqxx"), [])

    def test_a_recipe_with_blanks_goes_through_how(self) -> None:
        for task in howto.load_tasks():
            line = howto.line_for(task)
            if line.startswith("how "):
                self.assertEqual(howto.find_tasks(line[4:])[0][1].command, task.command)
            else:
                self.assertEqual(line, task.command)

    def test_git_in_the_background(self) -> None:
        self.assertIsNone(home.read_git(str(self.dir)))
        subprocess.run(["git", "init", "-q", "-b", "trunk", str(self.dir)], check=True)
        (self.dir / "a").touch()
        git = home.read_git(str(self.dir))
        self.assertEqual((git.branch, git.changed, git.ahead), ("trunk", 3, 0))

    def test_health(self) -> None:
        self.assertEqual(checks.health(str(self.dir)), [])
        (self.dir / ".env.example").touch()
        (self.dir / "package.json").write_text('{"scripts": {"dev": "vite --port 4555"}, "dependencies": {"a": "1"}}')
        with patch.object(checks, "port_in_use", return_value=True):
            rows = checks.health(str(self.dir))
        self.assertEqual(rows, [(False, "node_modules missing"), (False, "port 4555 already in use"), (False, ".env missing")])
        for text in ("[]", '{"scripts": 3, "dependencies": 2}', "{"):
            (self.dir / "package.json").write_text(text)
            checks.health(str(self.dir))

    def test_the_week(self) -> None:
        stats.record("fixed", "gti -> git", {})
        stats.record("failed", "make", {})
        days = stats.by_day(7)
        self.assertEqual((len(days), days[-1][1], days[0][1]), (7, 2, 0))


class HomeLookTests(HomeCase):
    def test_every_theme_and_size_fills_the_window_exactly(self) -> None:
        for theme in glass.NAMES:
            for columns, lines in ((44, 14), (60, 18), (80, 24), (98, 24), (104, 32), (220, 60)):
                for failure in (None, self.failure()):
                    data = self.home(failure, theme=theme)
                    data.git = home.Git("main", 3, 1, 1)
                    text = "".join(t for _, t in home.Screen(data, "日本 docker").draw(columns, lines)).split("\n")
                    self.assertEqual({get_cwidth(row) for row in text}, {columns}, (theme, columns, lines))
                    self.assertEqual(len(text), lines)

    def test_what_it_shows(self) -> None:
        data = self.home(self.failure(), theme="plain")
        data.git = home.Git("main", 3, 1, 0)
        text = "".join(t for _, t in home.Screen(data).draw(110, 34))
        for part in ("Latest failure", "npm start", "exit 1", "This fixed it before:  npm ci", "3 files not committed",
                     "1 commit to push", "Search anything", "docker compose up -d", "typos fixed"):
            self.assertIn(part, text)
        self.assertIn("All good", "".join(t for _, t in home.Screen(self.home()).draw(110, 34)))

    def test_text_stays_readable_while_the_lights_move(self) -> None:
        for theme in glass.THEMES:
            data = self.home(self.failure(), theme=theme)
            data.git = home.Git("main", 3)
            screen = home.Screen(data, "d")
            for screen.moment in range(0, 200, 9):
                for style, text in screen.draw(110, 34):
                    found = re.findall(r"#[0-9a-f]{6}", style)
                    if re.search(r"[A-Za-z0-9]", text):
                        low, high = sorted(map(light, found))
                        self.assertGreater((high + 0.05) / (low + 0.05), 4.5, (theme, screen.moment, text))

    def test_the_plain_look_when_colour_is_not_there(self) -> None:
        for env in ({"COLORTERM": "", "TERM": "xterm"}, {"NO_COLOR": "1"}, {"SSH_CONNECTION": "x"}, {"TERM": "dumb"}):
            with patch.dict(os.environ, env):
                self.assertEqual(glass.pick_theme("glass"), "plain", env)
        self.assertEqual(glass.pick_theme("glass"), "glass")
        self.assertEqual([glass.pick_theme(x) for x in ("nope", None, 3)], ["plain"] * 3)

    def test_control_characters_are_not_drawn(self) -> None:
        canvas = glass.Canvas(20, 2, "plain")
        canvas.put(0, 0, "a\x1b[31m\nb")
        self.assertEqual("".join(t for _, t in canvas.fragments())[:9], "a [31m b ")


class HomeKeysTests(HomeCase):
    def press(self, keys: str, query: str = "", size: tuple[int, int] = (110, 34), **cfg) -> str | None:
        class Output(DummyOutput):
            def get_size(self) -> Size:
                return Size(columns=size[0], rows=size[1])

        self.data = self.home(self.failure(), **cfg)
        with create_pipe_input() as pipe:
            pipe.send_text(keys)
            return home.open_home(self.data, query, input=pipe, output=Output())

    def test_keys(self) -> None:
        for keys, query, chosen in (
            (ENTER, "", "npm ci"),
            (DOWN + ENTER, "", "make"),
            (DOWN + UP + ENTER, "", "npm ci"),
            ("docker ps" + ENTER, "", "docker ps"),
            (ENTER, "push", "git push"),
            ("zz" + CTRL_U + "push" + ENTER, "", "git push"),
            ("docker zz" + CTRL_W + "ps" + ENTER, "", "docker ps"),
            ("push" + TAB + ENTER + TAB + ENTER, "", "git push"),  # nothing in this folder, then all again
            ("dockerx\x7f ps" + ENTER, "", "docker ps"),
            ("\x1b[200~docker ps\n\x1b[201~" + ENTER, "", "docker ps"),
            (ESC, "", None),
            ("\x03", "", None),
            ("\x0b", "", None),
        ):
            self.assertEqual(self.press(keys, query), chosen, repr(keys))
        self.assertIsNone(self.press(ESC, size=(20, 5)))

    def test_themes_and_settings_change_in_place(self) -> None:
        self.press(CTRL_T + ESC)
        self.assertEqual(config.ensure_config()["theme"], "neon")
        self.press("theme light" + ENTER + ESC)
        self.assertEqual(config.ensure_config()["theme"], "light")
        self.press("setting undo" + ENTER + ESC)
        self.assertFalse(config.ensure_config()["undo_enabled"])

    def test_the_theme_command(self) -> None:
        def cli(*args: str) -> tuple[int, str]:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(out):
                return main(list(args)), out.getvalue()

        self.assertIn("glass  (in use)", cli("theme")[1])
        self.assertEqual(cli("theme", "neon"), (0, "Theme: neon\n"))
        self.assertEqual(cli("theme", "nope")[0], 2)
        with patch.dict(os.environ, {"COLORTERM": ""}):
            self.assertIn("plain look", cli("theme", "glass")[1])
        self.assertIn("needs a terminal", cli("home")[1])
        settings.store("home_enabled", False)
        self.assertIn("smartsh set home_enabled on", cli("home")[1])

    def test_a_failure_stays_until_that_command_works(self) -> None:
        with patch.object(shell_mod, "HISTORY_PATH", self.dir / "history"):
            shell = shell_mod.SmartShell(overrides={"fix_memory_enabled": False})
        for line, code, still in (("make", 2, "make"), ("ls", 0, "make"), ("sleep 9", 130, "make"), ("make", 0, None)):
            shell._finished(line, code)
            self.assertEqual(shell.open_failure[0] if shell.open_failure else None, still)

    def test_ctrl_k_in_the_shell(self) -> None:
        def run(keys: str, chosen: str | None) -> tuple[list[str], list[str]]:
            ran: list[str] = []
            with create_pipe_input() as pipe, patch.object(shell_mod, "HISTORY_PATH", self.dir / "history"):
                from prompt_toolkit.application import create_app_session

                with create_app_session(input=pipe, output=DummyOutput()):
                    shell = shell_mod.SmartShell()
                    shell.learning_store = shell_mod.PersonalizationStore(self.learning)
                    pipe.send_text(keys)
                    with patch.object(shell_mod.home, "open_home", return_value=chosen) as opened:
                        with patch.object(shell_mod.home, "too_small", return_value=False), redirect_stdout(io.StringIO()):
                            with patch.object(shell, "_run_external", side_effect=ran.append):
                                shell.run()
            return ran, [call.args[1] for call in opened.call_args_list]

        self.assertEqual(run("make x\x0b\rexit\r", "make y"), (["make y"], ["make x"]))
        self.assertEqual(run("make x\x0b\rexit\r", None), (["make x"], ["make x"]))  # closed: what was typed is back
        self.assertEqual(run("make x\x1b[D\x1b[D\x0b\rexit\r", "no"), (["make"], []))  # inside the line it deletes


if __name__ == "__main__":
    unittest.main()
