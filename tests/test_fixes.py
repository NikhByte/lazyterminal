"""Fix memory: fail, fix, success, and what is left out of it."""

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

from smartsh import fixes
from smartsh.cli import main
from smartsh.defaults import DEFAULT_SENSITIVE_PATTERNS as DENY
from smartsh.fixes import FixTracker, changes_something, suggestion, worth_watching

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


class FixCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "fixes.json"
        p = patch.object(fixes, "FIXES_PATH", self.path)
        p.start()
        self.addCleanup(p.stop)
        self.tracker = FixTracker()

    def run_all(self, *steps: tuple[str, int], folder: str = "/app", tracker: FixTracker | None = None) -> None:
        for line, code in steps:
            (tracker or self.tracker).ran(line, code, folder, DENY)

    def told(self, line: str = "npm start", folder: str = "/app") -> list[str]:
        return suggestion(line, folder, DENY)

    def stored(self) -> str:
        return self.path.read_text(encoding="utf-8") if self.path.exists() else ""


class FixMemoryTests(FixCase):
    def test_fail_fix_success(self) -> None:
        flow = (("npm start", 1), ("ls -la", 0), ("npm install", 0), ("git status", 0), ("npm start", 0))
        self.run_all(*flow[:-1])
        self.assertEqual(self.told(), [])  # not known before it worked
        self.run_all(flow[-1])
        self.assertEqual(self.told(), ["Last time npm start failed here, this may help: npm install"])
        self.assertEqual(self.told(folder="/other"), [])
        self.run_all(*flow)
        self.assertEqual(self.told(), ["Last time npm start failed here, this fixed it: npm install"])
        for word in ("ls -la", "git status"):
            self.assertNotIn(word, self.stored())

    def test_what_is_no_fix(self) -> None:
        self.run_all(("npm start", 1), ("npm start", 0))  # worked by itself
        self.run_all(("make", 2), ("npm install", 1), ("make", 0))  # the other command failed
        self.tracker.ran("cargo build", 101, "/a", DENY)
        self.tracker.ran("cargo update", 0, "/b", DENY)  # another folder
        self.tracker.ran("cargo build", 0, "/a", DENY)
        self.assertEqual(self.stored(), "")

    def test_a_failure_in_between_starts_again_and_counts_against_the_fix(self) -> None:
        self.run_all(("npm start", 1), ("npm ci", 0), ("npm start", 1), ("cp .env.example .env", 0), ("npm start", 0))
        self.assertIn("cp .env.example .env", self.told()[0])
        self.assertNotIn("npm ci", self.stored())
        self.run_all(("npm start", 1), ("cp .env.example .env", 0), ("npm start", 1))
        self.assertEqual(self.told(), [])  # helped once, did not help once

    def test_of_several_the_last_one_wins_until_another_proves_itself(self) -> None:
        self.run_all(("make", 2), ("npm install", 0), ("mkdir out", 0), ("make", 0))
        self.assertIn("mkdir out", self.told("make")[0])
        self.run_all(("make", 2), ("npm install", 0), ("make", 0))
        self.assertIn("this fixed it: npm install", self.told("make")[0])

    def test_sensitive_commands_are_never_stored_or_shown(self) -> None:
        self.run_all(("npm start", 1), ("export API_TOKEN=abc", 0), ("npm start", 0))
        self.run_all(("curl -H 'token: x' a.com", 6), ("nmcli up", 0), ("curl -H 'token: x' a.com", 0))
        self.assertEqual(self.stored(), "")
        self.run_all(("npm start", 1), ("export API_TOKEN=abc", 0), ("npm install", 0), ("npm start", 0))
        self.assertNotIn("TOKEN", self.stored())
        self.assertEqual(suggestion("npm start", "/app", ["install"]), [])  # a pattern added later counts too

    def test_risky_fixes_carry_a_warning(self) -> None:
        self.run_all(("git pull", 1), ("git reset --hard", 0), ("git pull", 0))
        self.assertIn("Careful with that one: this throws away uncommitted changes", self.told("git pull")[1])

    def test_which_commands_count(self) -> None:
        for line in ("ls", "cat a | grep b", "git status", "cd x", "npm --version", "vim a", "sudo cat x", "FOO=1 ls",
                     "ls 2>/dev/null", "docker ps", "cd a && ls", ""):
            self.assertFalse(changes_something(line), line)
        for line in ("npm install", "echo A=1 > .env", "sudo systemctl start x", "git checkout b", "cd a && make", "rm x"):
            self.assertTrue(changes_something(line), line)
        for line, code in (("grep a b", 1), ("make | grep x", 1), ("npm start", 130), ("ls nope", 2), ("npm test", 0)):
            self.assertFalse(worth_watching(line, code), line)
        self.assertTrue(worth_watching("npm test", 1) and worth_watching("rgg", 127))

    def test_two_open_shells_keep_each_others_fixes(self) -> None:
        def shell(n: int) -> None:
            tracker = FixTracker()
            for m in range(15):
                self.run_all((f"make t{n}-{m}", 2), ("npm install", 0), (f"make t{n}-{m}", 0), tracker=tracker)

        threads = [threading.Thread(target=shell, args=(n,)) for n in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(json.loads(self.stored())["folders"]["/app"]), 30)

    def test_what_the_hooks_of_other_shells_send(self) -> None:
        def send(*fields: str) -> None:
            fixes.learn("".join(f"{f}\0" for f in fields), DENY)

        send("0", "/app", "npm start", "/app|npm install", "/other|make", "/app|ls", "/app|export API_TOKEN=x")
        self.assertEqual(self.told(), ["Last time npm start failed here, this may help: npm install"])
        for word in ("make", '"ls"', "TOKEN"):
            self.assertNotIn(word, self.stored())
        send("1", "/app", "npm start", "/app|npm install")
        self.assertEqual(self.told(), [])
        before = self.stored()
        for fields in ((), ("0", "/app", "x"), ("a", "/app", "x", "/app|make")):
            send(*fields)
        self.assertEqual(self.stored(), before)

    def test_the_hooks_are_only_there_when_switched_on(self) -> None:
        for shell in ("bash", "zsh", "fish"):
            for memory, terminal in ((True, True), (True, False), (False, True)):
                cfg = {"fix_memory_enabled": memory, "fix_memory_in_terminal_enabled": terminal}
                out = io.StringIO()
                with patch("smartsh.integration.ensure_config", return_value=cfg), redirect_stdout(out):
                    main(["init", shell])
                self.assertEqual("smartsh fixes learn" in out.getvalue(), memory and terminal, shell)
                with patch.object(fixes, "ensure_config", return_value=cfg), patch.object(fixes, "learn") as learn:
                    with patch("sys.stdin", io.StringIO("")):
                        main(["fixes", "learn"])
                self.assertEqual(learn.called, memory and terminal)

    def test_old_ones_make_room_and_a_damaged_file_is_no_problem(self) -> None:
        self.path.write_text('{"folders": {"/app": 3, "/x": {"make": 1}}}', encoding="utf-8")
        with patch.object(fixes, "MAX_REMEMBERED", 2):
            for n in range(4):
                self.run_all((f"make {n}", 2), ("npm install", 0), (f"make {n}", 0)) if n else None
        self.assertEqual(list(json.loads(self.stored())["folders"]["/app"]), ["make 2", "make 3"])

    def test_a_late_success_is_not_credited(self) -> None:
        self.run_all(("make", 2), ("npm install", 0))
        with patch.object(fixes.time, "monotonic", return_value=fixes.time.monotonic() + fixes.WAIT_SECONDS + 1):
            self.run_all(("make", 0))
        self.assertEqual(self.told("make"), [])

    def test_list_reset_and_why(self) -> None:
        def cli(*args: str) -> str:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(out), patch("smartsh.integration.stats.record"):
                main(list(args))
            return out.getvalue()

        self.assertIn("No fixes yet", cli("fixes"))
        self.run_all(("npm start", 1), ("npm install", 0), ("npm start", 0), folder=os.getcwd())
        self.assertIn("npm start  <-  npm install  (worked once)", cli("fixes"))
        self.assertIn("this may help: npm install", cli("explain", "1", "npm start"))
        off = {"fix_memory_enabled": False}
        with patch("smartsh.integration.ensure_config", return_value=off):
            self.assertNotIn("may help", cli("explain", "1", "npm start"))
        self.assertIn("Forgot", cli("fixes", "reset"))
        self.assertIn("No fixes yet", cli("fixes"))


@unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
class FixInTheShellTests(FixCase):
    def shell(self, **overrides) -> "shell_mod.SmartShell":
        with patch.object(shell_mod, "HISTORY_PATH", self.root / "history"):
            shell = shell_mod.SmartShell(overrides=overrides)
        shell.learning_store = shell_mod.PersonalizationStore(self.root / "learning.json")
        return shell

    def type(self, shell, *lines: str) -> str:
        out = io.StringIO()
        with redirect_stdout(out), patch.object(shell_mod.stats, "record"), patch.dict(os.environ, {"SHELL": "/bin/sh"}):
            for line in lines:
                shell._run_builtin(line) or shell._run_external(line)
        return out.getvalue()

    def test_the_whole_flow_and_why(self) -> None:
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        run, broke = "sh -c 'test -e made'", "rm -f made"
        shell = self.shell(undo_enabled=False)  # rm for real, without the trash of whoever runs the tests
        self.assertIn("nothing to explain", self.type(shell, "why"))
        self.assertNotIn("Last time", self.type(shell, run, "touch made", run))
        text = self.type(shell, broke, run)
        self.assertIn(f"Last time {run} failed here, this may help: touch made", text)
        self.assertIn("this may help: touch made", self.type(shell, "why"))
        self.assertIn("this fixed it: touch made", self.type(self.shell(undo_enabled=False), run, "touch made", run, broke, run))

    def test_switched_off(self) -> None:
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        shell = self.shell(fix_memory_enabled=False)
        self.type(shell, "sh -c 'test -e m'", "touch m", "sh -c 'test -e m'")
        self.assertEqual(self.stored(), "")


if __name__ == "__main__":
    unittest.main()
