"""Run a command line for the smartsh shell, and optionally keep the end of what it wrote as errors.

To read errors, the command gets a second terminal for them (stderr) only. Everything on it is passed on
unchanged. Input, normal output and the controlling terminal stay the real ones, so colours, progress bars,
Ctrl+C, editors and password prompts work as before. The text stays in memory.
"""

from __future__ import annotations

import os
import re
import select
import shlex
import signal
import struct
import subprocess
import tempfile
import threading

try:
    import fcntl
    import termios
except ImportError:  # not a POSIX system
    fcntl = termios = None  # type: ignore[assignment]

KEEP = 16 * 1024  # bytes
KEYS_CHECK = 0.03  # how often to look whether a program wants single keys
_CODES = re.compile(r"\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Z0-9]|\x1b[=>]")


def run(argv: list[str], keep_errors: bool = False) -> tuple[int, str]:
    """(exit code, error text). Ctrl+C ends the command, not the shell, and gives 130."""
    if keep_errors:
        # in $(...) a full-screen program draws on stderr but reads the real keyboard, which we could not tell from less
        captured = any("$(" in word or "`" in word or "<(" in word for word in argv)
        if termios is not None and not captured and all(os.isatty(fd) for fd in (0, 1, 2)):
            try:
                terminal = os.openpty()
            except OSError:
                terminal = None
            if terminal:
                return _run_reading_errors(argv, *terminal)
    return _exit_code(_wait(subprocess.Popen(argv))), ""


def run_and_follow(shell: str, line: str, keep_errors: bool = False) -> tuple[int, str, str]:
    """Run a line; with a `cd` in it, also tell in which folder it ended (otherwise "")."""
    if not re.search(r"(?:^|[\s;&|(])(?:cd|pushd|popd)(?:$|[\s;&|)])", line):
        return (*run([shell, "-lc", line], keep_errors=keep_errors), "")
    keep = "set -l smartsh_code $status" if os.path.basename(shell) == "fish" else "smartsh_code=$?"
    with tempfile.TemporaryDirectory(prefix="smartsh-") as folder:
        note = os.path.join(folder, "pwd")
        code, errors = run([shell, "-lc", f"{line}\n{keep}\npwd > {shlex.quote(note)}\nexit $smartsh_code"], keep_errors=keep_errors)
        try:
            with open(note, encoding="utf-8", errors="surrogateescape") as file:
                return code, errors, file.read().removesuffix("\n")
        except OSError:  # the line ended the shell itself
            return code, errors, ""


def _wait_aside(process: subprocess.Popen) -> tuple[list[int], int]:
    """Wait in a thread, where Ctrl+C cannot cut in just as the exit code is read (it then looks like success).
    Returns where the code will be, and a pipe that becomes readable once it is there."""
    codes: list[int] = []
    ended, tell = os.pipe()

    def wait() -> None:
        codes.append(process.wait())
        os.close(tell)

    threading.Thread(target=wait, daemon=True).start()
    return codes, ended


def _wait(process: subprocess.Popen) -> int:
    codes, ended = _wait_aside(process)
    while not codes:
        try:
            select.select([ended], [], [])
        except KeyboardInterrupt:  # the command got it too, and decides what to do
            pass
    os.close(ended)
    return codes[0]


def _exit_code(code: int) -> int:
    """As a shell reports it: 137 for a command that was killed with signal 9."""
    return 128 - code if code < 0 else code


def _copy_size(terminal: int) -> None:
    try:
        size = fcntl.ioctl(2, termios.TIOCGWINSZ, struct.pack("HHHH", 0, 0, 0, 0))
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, size)
    except OSError:
        pass


def _write(fd: int, data: bytes) -> None:
    while data:
        data = data[os.write(fd, data) :]


def _pass_on(terminal: int, kept: bytearray) -> bool:
    """Show what came in, and keep the end of it. False when nothing will come any more."""
    try:
        data = os.read(terminal, 65536)
        _write(2, data)
    except OSError:
        return False
    kept += data
    del kept[:-KEEP]
    return bool(data)


def _pass_on_rest(terminal: int) -> None:
    """For a background job that is still writing errors after its line has finished."""
    while _pass_on(terminal, bytearray()):
        pass
    os.close(terminal)


class _Keys:
    """Some programs (less) read keys from the terminal their errors go to. Hand them over while they do."""

    def __init__(self, terminal: int, side: int) -> None:
        self.terminal, self.side = terminal, side
        self.before: list | None = None  # the real terminal's settings, while keys are handed over

    def wanted(self) -> bool:
        single_keys = not termios.tcgetattr(self.side)[3] & termios.ICANON
        if single_keys and self.before is None:
            self.before = termios.tcgetattr(0)
            mode = termios.tcgetattr(0)
            mode[0] &= ~termios.ICRNL
            mode[3] &= ~(termios.ICANON | termios.ECHO)
            termios.tcsetattr(0, termios.TCSADRAIN, mode)
        elif not single_keys:
            self.stop()
        return self.before is not None

    def stop(self) -> None:
        if self.before is not None:
            termios.tcsetattr(0, termios.TCSADRAIN, self.before)
            self.before = None


def _run_reading_errors(argv: list[str], terminal: int, side: int) -> tuple[int, str]:
    kept, keys = bytearray(), _Keys(terminal, side)
    mode = termios.tcgetattr(side)
    mode[1] &= ~termios.OPOST  # the real terminal does this part
    mode[3] &= ~termios.ECHO
    termios.tcsetattr(side, termios.TCSANOW, mode)
    _copy_size(terminal)

    in_main = threading.current_thread() is threading.main_thread()
    resized = signal.signal(signal.SIGWINCH, lambda *_: _copy_size(terminal)) if in_main else None
    try:
        process = subprocess.Popen(argv, stderr=side)
        codes, ended = _wait_aside(process)
        finished = False
        while not finished:
            try:
                sources = [terminal, ended, *([0] if keys.wanted() else [])]
                ready = select.select(sources, [], [], KEYS_CHECK)[0]
                if 0 in ready:
                    _write(terminal, os.read(0, 1024))
                if terminal in ready:
                    _pass_on(terminal, kept)
                finished = ended in ready
            except KeyboardInterrupt:  # the command got it too, and decides what to do
                pass
        while select.select([terminal], [], [], 0)[0] and _pass_on(terminal, kept):
            pass
    finally:
        keys.stop()
        if in_main:
            signal.signal(signal.SIGWINCH, resized or signal.SIG_DFL)
        os.close(side)
    os.close(ended)
    threading.Thread(target=_pass_on_rest, args=(terminal,), daemon=True).start()
    return _exit_code(codes[0]), plain_text(bytes(kept))


def plain_text(data: bytes) -> str:
    """Without colours, and with every redrawn progress line on a line of its own."""
    text = _CODES.sub("", data.decode("utf-8", errors="replace"))
    return text.replace("\r\n", "\n").replace("\r", "\n")
