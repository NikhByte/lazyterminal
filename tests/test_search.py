"""The search under the prompt, its explanation, the look, and the fix that waits on the next prompt."""

from __future__ import annotations

import io
import os
import pty
import select
import signal
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import checks, config, fixes, look, saved, stats
from smartsh.cli import main
from smartsh.config import default_config

try:
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.data_structures import Size
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from prompt_toolkit.utils import get_cwidth

    from smartsh import history, howto, search
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    search = None

UP, DOWN, RIGHT, TAB, ENTER, ESC, HERE, CTRL_K, CTRL_U, CTRL_W = (
    "\x1b[A", "\x1b[B", "\x1b[C", "\t", "\r", "\x1b", "\x06", "\x0b", "\x15", "\x17",
)
VTE = {"VTE_VERSION": "7600", "TERM": "xterm-256color"}


class Output(DummyOutput):
    size = (100, 30)

    def get_size(self) -> Size:
        return Size(columns=self.size[0], rows=self.size[1])


@unittest.skipIf(search is None, "prompt_toolkit not installed")
class SearchCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.learning = self.dir / "learning.json"
        drop = {"NO_COLOR", "TMUX", "STY", "TERM_PROGRAM", *look._KNOWN_VARIABLES}
        for p in (
            patch.object(config, "CONFIG_DIR", self.dir), patch.object(config, "CONFIG_PATH", self.dir / "config.json"),
            patch.object(stats, "STATS_PATH", self.dir / "stats.json"), patch.object(saved, "SAVED_PATH", self.dir / "saved.json"),
            patch.object(fixes, "FIXES_PATH", self.dir / "fixes.json"), patch.object(history, "LEARNING_PATH", self.learning),
            patch.dict(os.environ, {k: v for k, v in os.environ.items() if k not in drop}, clear=True),
        ):
            p.start()
            self.addCleanup(p.stop)
        store = shell_mod.PersonalizationStore(self.learning)
        for command, folder in (("git push", "/b"), ("docker ps", "/b"), ("docker compose up -d", str(self.dir)), ("make", str(self.dir))):
            store.record_success(command, folder, None, 12.0 if "compose" in command else 0)
        saved.save("deploy", "ssh {server} ./deploy.sh", [])

    def finder(self, fix=None, **cfg) -> "search.Finder":
        return search.Finder(str(self.dir), {**default_config(), **cfg}, history.load(str(self.dir), []), fix)


class FinderTests(SearchCase):
    def found(self, query: str = "", fix=None, **kwargs) -> list[tuple[str, str]]:
        return [(i.section, i.line) for i in self.finder(fix).items(query, **kwargs)]

    def test_sections_in_order(self) -> None:
        self.assertEqual(self.found(fix=("npm start", "npm ci"))[:3], [("Fix", "npm ci"), ("Here", "make"), ("Here", "docker compose up -d")])
        self.assertEqual(self.found()[-3:], [("Saved", "@deploy"), ("Everywhere", "docker ps"), ("Everywhere", "git push")])
        self.assertEqual([s for s, _ in self.found(only_here=True)], ["Here", "Here"])
        self.assertEqual(self.found("mak", fix=("make", "npm ci"))[0], ("Here", "make"))  # typing is about something else
        found = self.found("docker")
        self.assertEqual(found[:2], [("Here", "docker compose up -d"), ("Everywhere", "docker ps")])
        self.assertIn("Recipes", [s for s, _ in found])
        self.assertIn(("smartsh", "undo"), self.found("undo"))
        self.assertEqual(self.found("ps dock")[0], ("Everywhere", "docker ps"))
        self.assertEqual(self.found("zzqqxx"), [])

    def test_what_starts_with_the_query_comes_first(self) -> None:
        store = shell_mod.PersonalizationStore(self.learning)
        store.record_success("cat makefile", str(self.dir), None)
        self.assertEqual(self.found("make")[0], ("Here", "make"))

    def test_every_recipe_leads_to_itself(self) -> None:
        for task in howto.load_tasks():
            line = howto.line_for(task)
            if line.startswith("how "):
                self.assertEqual(howto.find_tasks(line[4:])[0][1].command, task.command)

    def test_the_explanation(self) -> None:
        items = {i.text: i for i in self.finder(("npm start", "git reset --hard")).items("")}
        text = "\n".join(t for _, t in search.describe(items["docker compose up -d"]))
        for part in ("Create and start everything", "-d  run in the background", "Last run   today", "Takes      about 12s", "Used here  1 time"):
            self.assertIn(part, text)
        self.assertIn("ssh {server}", search.describe(items["@deploy"])[0][1])
        self.assertIn(("bad", "Careful: this throws away uncommitted changes for good."), search.describe(items["git reset --hard"]))
        for item in self.finder().items("file"):
            self.assertTrue(search.describe(item))


class ScreenTests(SearchCase):
    def test_every_size_keeps_its_width_and_height(self) -> None:
        for size in ((24, 6), (40, 10), (80, 24), (120, 40)):
            for explained in (False, True):
                heights = set()
                for query in ("", "docker", "日本", "zzqqxx"):
                    screen = search.Screen(self.finder(("npm start", "npm ci")), query, explained)
                    screen.finder.folder = "/private/var/folders/td/609dj45d7gl546wl1mn7dsbh0000gn/T/日本語" * (len(query) % 3)
                    for _ in range(4):
                        rows = "".join(t for _, t in screen.draw(*size)).split("\n")
                        self.assertLessEqual(max(map(get_cwidth, rows)), size[0], (size, query, explained))
                        self.assertLessEqual(len(rows), size[1])
                        heights.add(len(rows))
                        screen.move(3)
                self.assertEqual(len(heights), 1, (size, explained))  # nothing jumps while typing

    def test_what_it_shows(self) -> None:
        screen = search.Screen(self.finder(), "dock")
        text = "".join(t for _, t in screen.draw(100, 30))
        self.assertIn("▌ docker compose up -d", text)
        self.assertRegex(text, r"1 of \d+    Enter take it    Tab explain    Ctrl\+F this folder    Esc close")
        screen.explained = True
        text = "".join(t for _, t in screen.draw(100, 30))
        for part in ("Here", "Everywhere", "Recipes", " │ ", "run in the background", "Tab hide"):
            self.assertIn(part, text)

    def test_a_long_flag_meaning_wraps(self) -> None:
        self.assertEqual(search._wrap_flag("--x  one two three four", 14), ["--x  one two", "     three four"])

    def test_the_cursor_is_where_it_is(self) -> None:
        screen = search.Screen(self.finder(), "docker")
        screen.at = 2
        self.assertIn(("bold reverse", "c"), screen.draw(100, 30))
        for size in range(20, 60):
            screen.query, screen.at = "word " * 20, size
            self.assertLess(get_cwidth("".join(t for _, t in screen.draw(size, 20)).split("\n")[0]), size + 1)

    def press(self, keys: str, query: str = "", fix=None) -> str | None:
        self.used = self.finder(fix)
        with create_pipe_input() as pipe:
            pipe.send_text(keys)
            return search.open_search(self.used, query, input=pipe, output=Output())

    def test_keys(self) -> None:
        for keys, query, chosen in (
            (ENTER, "", "make"), (DOWN + ENTER, "", "docker compose up -d"), (DOWN + UP + ENTER, "", "make"),
            ("docker ps" + ENTER, "", "docker ps"), (ENTER, "push", "git push"), ("zz" + CTRL_U + "push" + ENTER, "", "git push"),
            ("docker zz" + CTRL_W + "ps" + ENTER, "", "docker ps"), ("push" + HERE + ENTER + HERE + ENTER, "", "git push"),
            ("dockerx\x7f ps" + ENTER, "", "docker ps"), ("\x1b[200~docker ps\n\x1b[201~" + ENTER, "", "docker ps"),
            ("dcker ps\x01\x1b[Co" + ENTER, "", "docker ps"), ("dockker ps\x1b[H\x1b[C\x1b[C\x1b[C\x1b[3~" + ENTER, "", "docker ps"),
            ("ps xx\x1b[D\x1b[D" + CTRL_U + CTRL_W + "\x1b[Fx\x7f\x7f\x7f" + "make" + ENTER, "", "make"), ("push\x01zz" + CTRL_W + "\x05" + ENTER, "", "git push"),
            ("zzqqxx" + ENTER + ESC, "", None), (ESC, "", None), ("\x03", "", None), (CTRL_K, "", None),
        ):
            self.assertEqual(self.press(keys, query), chosen, repr(keys))
        self.assertEqual(self.press(ENTER, "", ("npm start", "npm ci")), "npm ci")

    def test_tab_is_remembered(self) -> None:
        self.press(TAB + ESC)
        self.assertTrue(config.ensure_config()["search_details_enabled"])
        self.press(TAB + TAB + TAB + ESC)
        self.assertTrue(config.ensure_config()["search_details_enabled"])


class LookTests(SearchCase):
    def test_warm_only_where_the_terminal_can(self) -> None:
        self.assertEqual(look.pick("warm"), "terminal")
        with patch.dict(os.environ, VTE):
            self.assertEqual([look.pick(n) for n in ("warm", "glass", None, "terminal")], ["warm", "warm", "warm", "terminal"])
            for name, value in (("NO_COLOR", "1"), ("TMUX", "x"), ("TERM", "dumb")):
                with patch.dict(os.environ, {name: value}):
                    self.assertEqual(look.pick("warm"), "terminal", name)

    def test_the_colours_are_given_back(self) -> None:
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        for how in ("exit", EOFError, RuntimeError):
            with patch.dict(os.environ, VTE), patch.object(shell_mod, "HISTORY_PATH", self.dir / "history"):
                shell = shell_mod.SmartShell()
                out = Terminal()
                with patch.object(shell.session, "prompt", side_effect=[how]), redirect_stdout(out):
                    try:
                        shell.run()
                    except RuntimeError:
                        pass
            text = out.getvalue()
            self.assertIn("\x1b]11;#1f1b18\x07", text)
            self.assertTrue(text.endswith("\x1b]110\x07\x1b]111\x07\x1b]112\x07"), how)

    def test_programs_that_fill_the_window_get_your_colours(self) -> None:
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        with patch.dict(os.environ, VTE), patch.object(shell_mod, "HISTORY_PATH", self.dir / "history"):
            shell = shell_mod.SmartShell()
            shell.theme = "warm"
            for line, back in (("vim x", True), ("sudo less x", True), ("git log", True), ("ls", False), ("git status", False)):
                out = Terminal()
                with patch.object(shell_mod.runner, "run_and_follow", side_effect=lambda *a, out=out: (out.write("RUN"), (0, "", ""))[1]), redirect_stdout(out):
                    shell._run_external(line)
                before, _, after = out.getvalue().partition("RUN")
                self.assertEqual(("\x1b]111\x07" in before, "\x1b]11;#1f1b18\x07" in after), (back, back), line)

    def test_a_stopped_shell_gives_the_colours_back(self) -> None:
        code = "import os, sys; sys.path.insert(0, sys.argv[1]); from smartsh import shell; s = shell.SmartShell(); s.session.prompt = lambda *a, **k: __import__('time').sleep(20); s.run()"
        for number in (signal.SIGTERM, signal.SIGHUP):
            env = {**os.environ, **VTE, "HOME": str(self.dir)}
            pid, fd = pty.fork()
            if pid == 0:
                os.execve(sys.executable, [sys.executable, "-c", code, str(Path(look.__file__).parents[1])], env)
            seen, sent, end = b"", False, time.monotonic() + 20
            while time.monotonic() < end:
                if select.select([fd], [], [], 0.1)[0]:
                    try:
                        seen += os.read(fd, 4096)
                    except OSError:
                        break
                elif not sent and b"]11;#1f1b18" in seen:
                    os.kill(pid, number)
                    sent = True
                elif sent and b"]111" in seen:
                    break
            os.waitpid(pid, 0)
            os.close(fd)
            self.assertIn(b"\x1b]111\x07", seen, number)

    def test_text_is_readable(self) -> None:
        def light(colour: str) -> float:
            parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        for ground in ("base", "pick"):
            for role in ("ink", "dim", "accent", "bad", "good"):
                low, high = sorted((light(look._WARM[ground]), light(look._WARM[role])))
                self.assertGreater((high + 0.05) / (low + 0.05), 4.5, (ground, role))

    def test_short_folders(self) -> None:
        home = str(Path.home())
        for folder, shown in ((home, "~"), (f"{home}/a/b", "~/a/b"), (f"{home}/a/b/c/d/e", "…/c/d/e"), ("/", "/"), ("/etc", "/etc")):
            self.assertEqual(look.short_folder(folder), shown)
        self.assertEqual(look.short_folder("/a/" + "x" * 90, 24), "…" + "x" * 11)
        self.assertNotIn("\n", look.short_folder("/a\nb"))

    def test_the_commands_and_old_settings(self) -> None:
        def cli(*args: str) -> tuple[int, str]:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(out):
                return main(list(args)), out.getvalue()

        config.CONFIG_PATH.write_text('{"theme": "neon", "home_enabled": false, "home_motion_enabled": true}')
        cfg = config.ensure_config()
        self.assertEqual((cfg["theme"], "home_enabled" in cfg, cfg["search_enabled"]), ("warm", False, True))
        self.assertIn("warm  (in use)", cli("theme")[1])
        self.assertEqual(cli("theme", "terminal"), (0, "Theme: terminal\n"))
        self.assertEqual(cli("theme", "neon")[0], 2)
        self.assertIn("needs a terminal", cli("search")[1])
        self.assertEqual(cli("home")[0], 2)

    def test_health(self) -> None:
        self.assertEqual(checks.health(str(self.dir)), [])
        (self.dir / ".env.example").touch()
        (self.dir / "package.json").write_text('{"scripts": {"dev": "vite --port 4555"}, "dependencies": {"a": "1"}}')
        with patch.object(checks, "port_in_use", return_value=True):
            rows = checks.health(str(self.dir))
        self.assertEqual(rows, [(False, "node_modules missing"), (False, "port 4555 already in use"), (False, ".env missing")])


class WaitingFixTests(SearchCase):
    def run_shell(self, keys: str, *codes: int, fix: tuple[str, str] | None = None, chosen: str | None = None) -> list[str]:
        """The lines that were run, when these keys are typed in the real prompt."""
        ran: list[str] = []
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        for _ in range(2 if fix else 0):
            tracker = fixes.FixTracker()
            for line, code in ((fix[0], 1), (fix[1], 0), (fix[0], 0)):
                tracker.ran(line, code, str(self.dir), [])
        with create_pipe_input() as pipe, patch.object(shell_mod, "HISTORY_PATH", self.dir / "history"):
            with create_app_session(input=pipe, output=Output()):
                self.shell = shell_mod.SmartShell()
                self.shell.learning_store = shell_mod.PersonalizationStore(self.learning)
                pipe.send_text(keys)
                results = iter(codes)

                def run(argv: list[str], keep_errors: bool = False) -> tuple[int, str]:
                    ran.append(argv[-1])
                    return next(results, 0), ""

                self.said = io.StringIO()
                with patch.object(shell_mod.runner, "run", side_effect=run), redirect_stdout(self.said):
                    with patch.object(shell_mod.search, "open_search", return_value=chosen) as self.opened:
                        self.shell.run()
        return ran

    def test_the_right_arrow_takes_it(self) -> None:
        fix = ("zz-app start", "zz-app install")
        self.shell = None
        with patch.object(shell_mod, "maybe_autocorrect", side_effect=lambda line, *_: (line, "")):
            self.assertEqual(self.run_shell(f"zz-app start\r{RIGHT}\rexit\r", 1, 0, fix=fix), ["zz-app start", "zz-app install"])
            self.assertIn("zz-app install fixed this here 2 times", self.said.getvalue())
            # Enter alone runs nothing, and typing something else is not in the way
            self.assertEqual(self.run_shell("zz-app start\r\recho a\rexit\r", 1, 0, fix=fix), ["zz-app start", "echo a"])
            # only on the next prompt
            self.assertEqual(self.run_shell(f"zz-app start\recho a\r{RIGHT}\rexit\r", 1, 0, fix=fix), ["zz-app start", "echo a"])

    def test_did_you_mean_waits_too(self) -> None:
        with patch.object(shell_mod, "maybe_autocorrect", side_effect=lambda line, *_: (line, "")):
            self.assertEqual(self.run_shell(f"git stauts\r{RIGHT}\rexit\r", 1, 0), ["git stauts", "git status"])

    def test_ctrl_k(self) -> None:
        self.assertEqual(self.run_shell(f"make x{CTRL_K}\rexit\r", chosen="make y"), ["make y"])
        self.assertEqual(self.opened.call_args.args[1], "make x")
        self.assertEqual(self.run_shell(f"make x{CTRL_K}\rexit\r"), ["make x"])  # closed: what was typed is back
        self.assertEqual(self.run_shell(f"make x\x1b[D\x1b[D{CTRL_K}\rexit\r", chosen="no"), ["make"])  # inside the line it deletes

    def test_the_search_knows_the_open_failure(self) -> None:
        with patch.object(shell_mod, "maybe_autocorrect", side_effect=lambda line, *_: (line, "")):
            self.run_shell(f"zz-app start\r{CTRL_K}exit\r", 1, fix=("zz-app start", "zz-app install"))
        self.assertEqual(self.opened.call_args.args[0].fix, ("zz-app start", "zz-app install"))


if __name__ == "__main__":
    unittest.main()
