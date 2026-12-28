"""Long commands: which ones are announced, how, and what is remembered about their time."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import history, notice
from smartsh.personalization import PersonalizationStore

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


class NoticeTests(unittest.TestCase):
    def test_what_is_yours(self) -> None:
        for line in ("vim a", "ssh host", "npm run dev", "npm start", "docker compose up", "python3 -m http.server", "sudo less x",
                     "python3", "bash", "docker logs -f x", "tail -f x", "", "make && vim x"):
            self.assertTrue(notice.is_yours(line), line)
        for line in ("make", "npm install", "python3 train.py", "cargo build", "docker build .", "bash build.sh", "npm run build"):
            self.assertFalse(notice.is_yours(line), line)

    def test_time_in_words(self) -> None:
        self.assertEqual([notice.human_time(s) for s in (9.6, 72, 3720)], ["10s", "1m 12s", "1h 2m"])

    def test_the_desktop_gets_the_name_only(self) -> None:
        env = {"DISPLAY": ":0", "SSH_CONNECTION": ""}
        with patch.dict(os.environ, env), patch.object(notice.sys, "platform", "linux"):
            with patch.object(notice.shutil, "which", return_value="/usr/bin/notify-send"), patch.object(notice.subprocess, "Popen") as started:
                out = Terminal()
                with redirect_stdout(out):
                    notice.finished("npm install --token=abc secret-package", 75, 1)
                self.assertEqual(out.getvalue(), "Failed after 1m 15s.\n\a")
                sent = " ".join(started.call_args.args[0])
                self.assertIn("npm install failed It took 1m 15s.", sent)
                self.assertNotIn("secret", sent)
                started.reset_mock()
                with patch.dict(os.environ, {"SSH_CONNECTION": "x"}), redirect_stdout(Terminal()):
                    notice.finished("make", 75, 0)
                with redirect_stdout(io.StringIO()):  # no terminal
                    notice.finished("make", 75, 0)
                started.assert_not_called()
        with patch.dict(os.environ, {"SSH_CONNECTION": ""}), patch.object(notice.sys, "platform", "darwin"):
            self.assertEqual(notice._desktop('a "b"', "c")[2], "display notification \"c\" with title \"a 'b'\"")

    def test_the_usual_time_is_remembered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "learning.json"
            store = PersonalizationStore(path)
            for seconds in (40.0, 60.0):
                store.record_success("make", "/a", None, seconds)
            store.record_success("ls", "/a", None, 0.1)
            self.assertEqual(store.usual_time("make"), 50)
            self.assertEqual((store.usual_time("ls"), store.usual_time("nope")), (0, 0))
            self.assertEqual({p.command: round(p.seconds) for p in history.load("/a", [], path)}, {"ls": 0, "make": 50})

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_in_the_shell(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.object(shell_mod, "HISTORY_PATH", Path(tmp) / "history"):
            shell = shell_mod.SmartShell(overrides={"stats_enabled": False, "fix_memory_enabled": False, "error_explain_enabled": False})
            shell.learning_store = PersonalizationStore(Path(tmp) / "learning.json")
            for line, seconds, code, told in (("make", 30, 0, 1), ("make", 3, 0, 0), ("vim x", 300, 0, 0), ("make", 30, 130, 0), ("make x", 30, 2, 1)):
                with patch.object(shell_mod.runner, "run", return_value=(code, "")), patch.object(shell_mod.notice, "finished") as finished:
                    with patch.object(shell_mod.time, "monotonic", side_effect=[0.0, float(seconds), 0.0, 0.0, 0.0]):
                        shell._run_external(line)
                self.assertEqual(finished.call_count, told, (line, seconds, code))
            self.assertEqual(shell._short_command_explanation("make"), "usually takes 16s")


if __name__ == "__main__":
    unittest.main()
