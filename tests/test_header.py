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
            self.assertEqual([label for label, _ in readings.show()], ["TIME", "RAM", "BAT", "DISK", "UP"])  # speeds need two readings
            clock[0] = 100.4
            self.assertNotIn("CPU", dict(readings.show()))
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
        readings = header.Readings(str(self.root / "proc"), str(self.root / "sys"))
        with patch.object(readings, "show", return_value=values):
            for warm in (True, False):
                for columns in range(24, 130):
                    text = "".join(t for _, t in header.toolbar(readings, columns, warm))
                    self.assertLess(len(text), columns)
                    self.assertIn("TIME 16:22:12", text)
                self.assertTrue(text.endswith("UP 2h 7m"))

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


@unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
class StatusBarTests(unittest.TestCase):
    def shown(self, enabled: bool) -> bool:
        with tempfile.TemporaryDirectory() as tmp, create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            with patch.object(shell_mod, "HISTORY_PATH", Path(tmp) / "history"):
                shell = shell_mod.SmartShell(overrides={"learning_enabled": False, "header_enabled": enabled})
            pipe.send_text("echo a\rexit\r")
            with redirect_stdout(io.StringIO()), patch.object(shell_mod.runner, "run", return_value=(0, "")):
                shell.run()
            return bool(shell.session.bottom_toolbar)

    def test_only_when_it_is_switched_on(self) -> None:
        self.assertEqual((self.shown(True), self.shown(False)), (True, False))


if __name__ == "__main__":
    unittest.main()
