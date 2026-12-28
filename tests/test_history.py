"""History search: what is listed, the keys, and where the chosen command goes."""

from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import history
from smartsh.cli import main
from smartsh.defaults import DEFAULT_SENSITIVE_PATTERNS as DENY
from smartsh.personalization import PersonalizationStore

try:
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None

UP, DOWN, HERE, ENTER, ESC, CTRL_C = "\x1b[A", "\x1b[B", "\x06", "\r", "\x1b", "\x03"


class HistoryCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "learning.json"
        p = patch.object(history, "LEARNING_PATH", self.path)
        p.start()
        self.addCleanup(p.stop)

    def learn(self, *commands: tuple[str, str]) -> None:
        store = PersonalizationStore(self.path)
        for command, folder in commands:
            store.record_success(command, folder, None)

    def learn_some(self, here: str = "/app") -> None:
        self.learn(("npm test", here), ("docker ps", here), ("cd x", here), ("git push", "/b"), ("docker build .", "/b"))

    def commands(self, query: str = "", only_here: bool = False) -> list[str]:
        return [p.command for p in history.matching(history.load("/app", DENY), query, only_here)]


class HistoryTests(HistoryCase):
    def test_this_folder_first_then_the_latest(self) -> None:
        self.learn_some()
        self.assertEqual(self.commands(), ["docker ps", "npm test", "docker build .", "git push"])
        self.assertEqual(self.commands(only_here=True), ["docker ps", "npm test"])

    def test_every_word_in_any_order(self) -> None:
        self.learn_some()
        self.assertEqual(self.commands("DOCKER"), ["docker ps", "docker build ."])
        self.assertEqual(self.commands("build dock"), ["docker build ."])
        self.assertEqual(self.commands("build", only_here=True), [])

    def test_sensitive_and_damaged_entries_are_left_out(self) -> None:
        self.learn(("export API_TOKEN=x", "/app"), ("ls -la", "/app"))
        self.assertEqual(self.commands(), ["ls -la"])
        for text in ("", "[]", '{"commands": 3}', '{"commands": {"a": 1, "b": {"cwd_counts": 2, "count": "x"}}}'):
            self.path.write_text(text, encoding="utf-8")
            self.assertIn(self.commands(), ([], ["b"]), text)

    def test_one_damaged_entry_does_not_cost_the_others(self) -> None:
        self.learn(("npm test", "/app"))
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["commands"]["bad"] = 1
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.learn(("npm test", "/app"))
        self.assertEqual(history.load("/app", DENY)[0].count, 2)

    def test_two_open_shells_keep_each_others_commands(self) -> None:
        stores = [PersonalizationStore(self.path) for _ in range(2)]

        def work(n: int) -> None:
            for m in range(15):
                stores[n].record_success(f"make t{n}-{m}", "/app", None)
                stores[n].record_success("make both", "/app", None)

        threads = [threading.Thread(target=work, args=(n,)) for n in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        commands = json.loads(self.path.read_text(encoding="utf-8"))["commands"]
        self.assertEqual((len(commands), commands["make both"]["count"]), (31, 30))

    def test_the_command_without_a_terminal_and_when_empty_or_off(self) -> None:
        def cli(*args: str) -> tuple[int, str, str]:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["history", *args])
            return code, out.getvalue(), err.getvalue()

        self.assertEqual(cli(), (1, "", history.EMPTY + "\n"))
        self.learn_some(os.getcwd())
        self.assertEqual(cli("docker"), (0, "docker ps\ndocker build .\n", ""))
        self.assertEqual(cli("nope"), (1, "", ""))
        with patch.object(history, "ensure_config", return_value={"history_search_enabled": False}):
            self.assertEqual(cli(), (1, "", history.OFF + "\n"))


@unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
class HistoryKeysTests(HistoryCase):
    def press(self, keys: str, query: str = "") -> str | None:
        with create_pipe_input() as pipe:
            pipe.send_text(keys)
            return history.search(history.load("/app", DENY), query, input=pipe, output=DummyOutput())

    def test_keys(self) -> None:
        self.learn_some()
        for keys, query, chosen in (
            (ENTER, "", "docker ps"),
            (DOWN + ENTER, "", "npm test"),
            (DOWN * 9 + UP + ENTER, "", "docker build ."),
            ("build" + ENTER, "", "docker build ."),
            (ENTER, "push", "git push"),
            (DOWN * 9 + HERE + DOWN * 9 + ENTER, "", "npm test"),  # only this folder
            (HERE + HERE + DOWN * 9 + ENTER, "", "git push"),  # and all again
            (CTRL_C, "", None),
            (ESC, "", None),
            ("zzz" + ENTER + CTRL_C, "", None),  # Enter does nothing when nothing is found
        ):
            self.assertEqual(self.press(keys, query), chosen, repr(keys))

    def test_a_long_list_scrolls(self) -> None:
        self.learn(*((f"make {n}", "/app") for n in range(30)))
        self.assertEqual(self.press(DOWN * 25 + ENTER), "make 4")

    def test_in_the_shell_it_lands_on_the_prompt_and_does_not_run(self) -> None:
        self.learn_some(os.getcwd())
        with patch.object(shell_mod, "HISTORY_PATH", self.path.with_name("history")):
            shell = shell_mod.SmartShell()
        shell.learning_store = PersonalizationStore(self.path)
        prompts: list[str] = []

        def prompt(*args, default: str = "", **kwargs) -> str:
            prompts.append(default)
            return ["smartsh history docker", "", "exit"][len(prompts) - 1]

        with patch.object(shell.session, "prompt", prompt), patch.object(shell, "_run_external") as ran:
            with patch.object(history, "search", return_value="docker ps") as search, redirect_stdout(io.StringIO()):
                shell.run()
        self.assertEqual(search.call_args.args[1], "docker")
        self.assertEqual(prompts, ["", "docker ps", ""])
        ran.assert_not_called()

        out = io.StringIO()
        with redirect_stdout(out), patch.object(history, "search", return_value=None):
            shell._run_builtin("smartsh history")
            self.assertEqual(shell.next_line, "")  # cancelled
            shell.learning_store.reset()
            shell._run_builtin("smartsh history")
            shell.cfg["history_search_enabled"] = False
            shell._run_builtin("smartsh history")
        self.assertEqual(out.getvalue(), f"{history.EMPTY}\n{history.OFF}\n")


if __name__ == "__main__":
    unittest.main()
