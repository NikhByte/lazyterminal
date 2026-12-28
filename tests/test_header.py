"""The line at the top: the numbers, the width, and that it never costs a line of output."""

from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import header, look

try:
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


class ReadingsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cpu(100, 900)
        self.write("proc/meminfo", "MemTotal: 23592960 kB\nMemFree: 1 kB\nMemAvailable: 10066330 kB\n")
        self.net(1000, 500)
        self.write("proc/uptime", "7620.5 1.0\n")
        self.write("sys/class/hwmon/hwmon0/name", "nvme\n")
        self.write("sys/class/hwmon/hwmon0/temp1_input", "31000\n")
        self.write("sys/class/hwmon/hwmon1/name", "coretemp\n")
        self.write("sys/class/hwmon/hwmon1/temp1_input", "57000\n")
        self.write("sys/class/power_supply/ACAD/type", "Mains\n")
        self.write("sys/class/power_supply/BAT1/type", "Battery\n")
        self.write("sys/class/power_supply/BAT1/capacity", "80\n")
        self.write("sys/class/net/wlan0/device/x", "")

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def cpu(self, busy: int, idle: int) -> None:
        self.write("proc/stat", f"cpu  {busy} 0 0 {idle} 0 0 0 0 0 0\ncpu0 1 1 1 1\n")

    def net(self, came: int, went: int) -> None:
        rows = [f"{n}: {a} 0 0 0 0 0 0 0 {b} 0 0 0 0 0 0 0" for n, a, b in (("lo", 9**9, 9**9), ("wlan0", came, went), ("docker0", 9**9, 9**9))]
        self.write("proc/net/dev", "head\nhead\n" + "\n".join(rows) + "\n")

    def test_the_numbers(self) -> None:
        clock = [100.0]
        with patch.object(header.time, "monotonic", side_effect=lambda: clock[0]):
            readings = header.Readings(str(self.root / "proc"), str(self.root / "sys"))
            self.assertIn(("CPU", "  …% (57°C)"), readings.show())  # a share needs two readings
            clock[0] = 102.0
            self.cpu(115, 985)
            self.net(1000 + 2 * 195 * 1024, 500 + 2 * 35 * 1024)
            values = dict(readings.show())
        self.assertEqual({k: v for k, v in values.items() if k not in {"TIME", "DISK"}}, {
            "CPU": " 15% (57°C)", "RAM": "12.9G (57%)", "NET": "↓195K/s ↑35K/s", "BAT": "80%", "UP": "2h 7m",
        })
        self.assertRegex(values["TIME"], r"^\d\d:\d\d:\d\d$")
        self.assertRegex(values["DISK"], r"^\d+%$")

    def test_a_computer_without_these_files(self) -> None:
        shutil.rmtree(self.root / "proc")
        shutil.rmtree(self.root / "sys")
        readings = header.Readings(str(self.root / "proc"), str(self.root / "sys"))
        self.assertEqual([label for label, _ in readings.show()], ["TIME", "LOAD", "DISK"])
        for name in ("proc/stat", "proc/meminfo", "proc/net/dev", "proc/uptime"):
            self.write(name, "nonsense\n\n")
        header.Readings(str(self.root / "proc"), str(self.root / "sys")).sample()

    def test_units(self) -> None:
        self.assertEqual([header._short(n) for n in (0, 999, 200_000, 1_300_000, 50_000_000)], ["0B", "999B", "195K", "1.2M", "48M"])
        self.assertEqual([header._duration(s) for s in (59, 3600, 200_000)], ["0m", "1h 0m", "2d 7h"])

    def test_it_never_wraps(self) -> None:
        values = [("TIME", "16:22:12"), ("CPU", " 15% (57°C)"), ("RAM", "12.9G (57%)"), ("NET", "↓195K/s ↑35K/s"), ("BAT", "80%"), ("DISK", "74%"), ("UP", "2h 7m")]
        for bar, count in ((header.glass_bar, 3), (header.plain_bar, 2)):
            for columns in range(40, 130):
                rows = [re.sub(r"\x1b\[[\d;]*m", "", row) for row in bar(values, columns)]
                self.assertEqual(len(rows), count)
                self.assertLess(max(map(len, rows)), columns)
                self.assertIn("TIME 16:22:12", "".join(rows))
            self.assertIn("UP 2h 7m", rows[1 if count == 3 else 0])

    def test_text_on_glass_is_readable(self) -> None:
        def light(colour: str) -> float:
            parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        labels = [colour for colour, _ in header._COLOURS.values()]
        for part, texts in (("middle", [look.GLASS_INK, look.GLASS_DIM, look._WARM["accent"], look._WARM["bad"], look._WARM["good"], *labels]), ("top", [look.GLASS_INK])):
            for n in range(11):
                for text in texts:
                    ratio = (light(text) + 0.05) / (light(look.glass(n / 10, part)) + 0.05)
                    self.assertGreater(ratio, 4.5, (part, n, text))


class HeaderTests(unittest.TestCase):
    def make(self, columns: int = 100, lines: int = 30) -> tuple["header.Header", Terminal]:
        self.window = [os.terminal_size((columns, lines))]
        for p in (patch.object(header.shutil, "get_terminal_size", side_effect=lambda: self.window[0]), patch.dict(os.environ, {"TERM": "xterm-kitty", "TMUX": ""})):
            p.start()
            self.addCleanup(p.stop)
        return header.Header(), Terminal()

    def test_on_and_off(self) -> None:
        top, out = self.make()
        with redirect_stdout(out):
            top.show("warm")
            self.assertIn("\x1b[3L", out.getvalue())
            top.hide()
            text = out.getvalue()
            self.assertTrue(text.endswith("\x1b7\x1b[H\x1b[3M\x1b8\x1b[3A"))
            top.hide()  # a second time does nothing
            top.paint()
            self.assertEqual(out.getvalue(), text)

    def test_after_a_resize_nothing_is_deleted(self) -> None:
        top, out = self.make()
        with redirect_stdout(out):
            top.show("terminal")
            before = out.getvalue()
            self.window[0] = os.terminal_size((60, 20))
            top.paint()
            top.hide()
            self.assertEqual(out.getvalue(), before)
            top.show("terminal")  # and the next prompt has it again
            self.assertNotEqual(out.getvalue(), before)

    def test_where_it_does_not_fit(self) -> None:
        for size, room, term in (((30, 30), 0, "xterm-kitty"), ((100, 8), 0, "xterm-kitty"), ((100, 20), 14, "xterm-kitty"), ((100, 30), 0, "xterm"), ((100, 30), 0, "dumb")):
            top, out = self.make(*size)
            with patch.dict(os.environ, {"TERM": term}), redirect_stdout(out):
                top.show("warm", room)
            self.assertEqual(out.getvalue(), "", (size, room, term))
        top, _ = self.make()
        with redirect_stdout(io.StringIO()) as plain:
            top.show("warm")
        self.assertEqual(plain.getvalue(), "")

    def test_gnome_terminal_needs_another_way_to_delete(self) -> None:
        with patch.dict(os.environ, {"TERM": "xterm-256color", "VTE_VERSION": "8400", "TMUX": ""}):
            self.assertEqual(header._kind(), "vte")
            code = header._take_out(3, 100, "vte")
        self.assertEqual(code, "\x1b[?69h\x1b[1;98s\x1b[H\x1b[3M\x1b[99;100s\x1b[1;99H\x1b[3M\x1b[?69l")

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_in_the_shell(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            with patch.object(shell_mod, "HISTORY_PATH", Path(tmp) / "history"):
                shell = shell_mod.SmartShell(overrides={"learning_enabled": False})
            top, out = self.make()
            shell.header, seen = top, []
            pipe.send_text("echo a\recho " + "word " * 60 + "\rexit\r")
            with redirect_stdout(out), patch.object(shell_mod.runner, "run", side_effect=lambda *a, **k: (seen.append(top.size), (0, ""))[1]):
                shell.run()
            self.assertEqual(seen, [None, None])  # never there while a command runs
            text = out.getvalue()
            self.assertEqual((text.count("\x1b[2L"), text.count("\x1b[2M")), (3, 3))
            shell.cfg["header_enabled"] = False
            pipe.send_text("exit\r")
            with redirect_stdout(Terminal()) as quiet:
                shell.run()
            self.assertNotIn("\x1b[2L", quiet.getvalue())


if __name__ == "__main__":
    unittest.main()
