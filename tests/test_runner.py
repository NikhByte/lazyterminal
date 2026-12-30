"""Running a command in a real terminal: what it may still do, and which error text is kept."""

from __future__ import annotations

import fcntl
import io
import os
import pty
import select
import struct
import sys
import tempfile
import termios
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import runner
from smartsh.config import default_config
from smartsh.errors import explain_error_output

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None

ROOT = str(Path(__file__).resolve().parents[1])
SCRIPT = (
    "import sys, time; sys.path.insert(0, sys.argv[1]); from smartsh.runner import run\n"
    "code, text = run(['/bin/sh', '-c', sys.argv[3]], keep_errors=sys.argv[2] == 'on')\n"
    "print('code=%d kept=%r end' % (code, text), flush=True); time.sleep(float(sys.argv[4]))"
)
# reads one key from the terminal its errors go to, as less does
PAGER = (
    "import os,sys,termios,tty; fd=os.open(os.ttyname(2), os.O_RDWR); old=termios.tcgetattr(fd); tty.setcbreak(fd); "
    "print('ready', flush=True); print('key', os.read(fd, 1)); termios.tcsetattr(fd, termios.TCSADRAIN, old)"
)


def in_terminal(line: str, *typed: tuple[str, str], keep: bool = True, stay: float = 0, size=(30, 100)) -> str:
    """Everything the terminal shows. `typed`: once this text is seen, press these keys."""
    pid, fd = pty.fork()
    if pid == 0:
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))
        os.execv(sys.executable, [sys.executable, "-c", SCRIPT, ROOT, "on" if keep else "off", line, str(stay)])
    out, waiting, end = b"", list(typed), time.time() + 20
    while time.time() < end:
        if waiting and waiting[0][0].encode() in out:
            time.sleep(0.2)
            os.write(fd, waiting.pop(0)[1].encode())
        if select.select([fd], [], [], 0.05)[0]:
            try:
                data = os.read(fd, 65536)
            except OSError:
                break
            if not data:
                break
            out += data
    else:
        os.kill(pid, 9)
    os.waitpid(pid, 0)
    os.close(fd)
    return out.decode(errors="replace")


def python(code: str) -> str:
    return f"'{sys.executable}' -c \"{code}\""


class RunnerTests(unittest.TestCase):
    def test_error_text_is_kept_and_normal_output_is_not(self) -> None:
        text = in_terminal("echo hello; echo oops >&2; exit 3")
        self.assertIn("hello\r\n", text)
        self.assertIn("oops\r\ncode=3 kept='oops\\n' end", text)
        self.assertIn("oops\r\ncode=3 kept='' end", in_terminal("echo oops >&2; exit 3", keep=False))

    def test_everything_is_still_a_terminal_of_the_right_size(self) -> None:
        line = python("import os; print([os.isatty(n) for n in range(3)], os.get_terminal_size(2))")
        self.assertIn("[True, True, True] os.terminal_size(columns=100, lines=30)", in_terminal(line))

    def test_colours_and_progress_lines_pass_unchanged_and_are_cleaned_in_the_text(self) -> None:
        text = in_terminal(r"printf '\033[31mred\033[0m 10%%\r20%%\n' >&2; exit 1")
        self.assertIn("\x1b[31mred\x1b[0m 10%\r20%\r\n", text)
        self.assertIn(r"kept='red 10%\n20%\n'", text)

    def test_ctrl_c_ends_the_command_only(self) -> None:
        for keep in (True, False):
            text = in_terminal("echo start; sleep 20", ("start", "\x03"), keep=keep)
            self.assertIn("code=130", text)
            self.assertNotIn("Traceback", text)

    def test_a_program_may_handle_ctrl_c_itself(self) -> None:
        text = in_terminal("trap 'echo caught; exit 7' INT; echo start; sleep 20 & wait", ("start", "\x03"))
        self.assertIn("caught", text)
        self.assertIn("code=7", text)

    def test_a_pager_gets_the_keys(self) -> None:
        text = in_terminal(python(PAGER.replace('"', "'")) + "; read x; echo line-$x", ("ready", "q"), ("key", "abc\r"))
        self.assertIn("key b'q'", text)
        self.assertIn("line-abc", text)  # and typing is back to normal afterwards

    def test_a_password_is_neither_shown_nor_kept(self) -> None:
        line = "stty -echo; printf 'Password: ' >&2; read x; stty echo; echo; echo got ${#x}; exit 1"
        text = in_terminal(line, ("Password: ", "hunter2\r"))
        self.assertIn("got 7", text)
        self.assertNotIn("hunter2", text)

    def test_a_background_job_goes_on(self) -> None:
        text = in_terminal("(sleep 0.6; echo late >&2) & exit 0", stay=1.5)
        self.assertLess(text.index("code=0"), text.index("late"))

    def test_only_the_end_of_a_lot_of_errors_is_kept(self) -> None:
        text = in_terminal(python("import sys; sys.stderr.write('x' * 300000 + chr(10) + 'last')") + "; exit 1")
        kept = text[text.rindex("kept=") :]
        self.assertIn(r"x\nlast' end", kept)
        self.assertLessEqual(len(kept), runner.KEEP + 50)

    def test_not_read_inside_command_substitution(self) -> None:
        self.assertIn("kept=''", in_terminal("x=$(echo oops >&2); exit 1"))

    def test_without_a_terminal(self) -> None:
        with patch.object(os, "isatty", return_value=False):
            self.assertEqual(runner.run(["/bin/sh", "-c", "exit 4"], keep_errors=True), (4, ""))


class ExplainOutputTests(unittest.TestCase):
    def test_the_last_line_counts_most(self) -> None:
        text = "warning: a.py: No such file or directory\nTraceback ...\nModuleNotFoundError: No module named 'nope'\n\n"
        self.assertIn("'nope'", explain_error_output(text)[0])
        self.assertIn("Port 3000", explain_error_output("Error: listen EADDRINUSE: address already in use :::3000\n  at x\n}")[0])
        self.assertIsNone(explain_error_output("\n"))
        self.assertIsNone(explain_error_output("it broke"))


@unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
class WhyInTheShellTests(unittest.TestCase):
    def test_why_names_the_missing_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.object(shell_mod, "HISTORY_PATH", Path(tmp) / "history"):
            off = {"learning_enabled": False, "fix_memory_enabled": False, "stats_enabled": False}
            shell = shell_mod.SmartShell(overrides={**off, "error_reading_enabled": True})
        self.assertFalse(default_config()["error_reading_enabled"])

        def said(line: str, result: tuple[int, str]) -> tuple[str, str]:
            out, again = io.StringIO(), io.StringIO()
            with patch.object(shell_mod.runner, "run", return_value=result) as run:
                with redirect_stdout(out):
                    shell._run_external(line)
                with redirect_stdout(again):
                    shell._run_builtin("why")
            self.assertTrue(run.call_args.kwargs["keep_errors"])
            run.assert_called_once()  # why never runs it again
            return out.getvalue(), again.getvalue()

        first, why = said("python3 app.py", (1, "ModuleNotFoundError: No module named 'nope'\n"))
        self.assertIn("cannot find the module 'nope'", first)
        self.assertIn("python3 -m pip install nope", why)
        self.assertIn("exit code 1", said("python3 app.py", (1, "it broke\n"))[1])
        self.assertIn("Did you mean: git commit", said("git comit", (1, "x: No such file or directory"))[1])
        self.assertIn("Command not found", said("foo", (127, "sh: foo: not found"))[1])


class KilledTests(unittest.TestCase):
    def test_the_same_code_as_in_bash(self) -> None:
        for number in (2, 9, 11):
            self.assertEqual(runner.run(["/bin/sh", "-c", f"kill -{number} $$"])[0], 128 + number)


if __name__ == "__main__":
    unittest.main()
