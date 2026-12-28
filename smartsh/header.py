"""The line at the top of the window: time, processor, memory, network, battery, disk and uptime.

It is there while the prompt waits. Two lines are inserted at the top of the screen when the prompt appears,
and taken out again before a command runs. So nothing is ever drawn over your output, no line of it is lost
from the scrollback, and full-screen programs have the whole window.

Everything is read from this computer's own files (/proc and /sys), without starting other programs. macOS has
no such files, so it shows what Python itself can tell: time, load, disk.
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

from .look import TERMINAL, WARM

LINES = 2
SPARE = 2  # free lines below the prompt, so that Enter does not scroll the screen while the header is there
SMALLEST = (40, 12)  # columns and lines
_COLOURS = {  # label -> 24-bit colour, and the terminal's own
    "TIME": ("#b8b0d8", "37"), "CPU": ("#a8d08d", "32"), "LOAD": ("#a8d08d", "32"), "RAM": ("#8fb8f0", "34"), "NET": ("#8fb8f0", "36"),
    "BAT": ("#f2d08c", "33"), "DISK": ("#f090a8", "35"), "UP": ("#b8b0d8", "37"),
}
_LEAVE_OUT_FIRST = ("UP", "DISK", "NET", "BAT", "RAM", "CPU", "LOAD")  # when the window is narrow


def _read(path: str | Path) -> str:
    try:
        with open(path, encoding="ascii", errors="replace") as file:
            return file.read()
    except OSError:
        return ""


def _short(amount: float) -> str:
    """Bytes per second: 0B, 195K, 1.2M"""
    for unit in "BKMG":
        if amount < 1000 or unit == "G":
            return f"{amount:.1f}{unit}" if unit in "MG" and amount < 10 else f"{amount:.0f}{unit}"
        amount /= 1024
    return ""


def _duration(seconds: float) -> str:
    minutes = int(seconds) // 60
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    return f"{days}d {hours}h" if days else f"{hours}h {minutes}m" if hours else f"{minutes}m"


class Readings:
    """The numbers. Speeds are the difference with the reading before."""

    def __init__(self, proc: str = "/proc", sys_dir: str = "/sys") -> None:
        self.proc, self.sys = Path(proc), Path(sys_dir)
        self.busy: tuple[int, int] | None = None
        self.moved: tuple[float, int, int] | None = None
        self.cpu: float | None = None
        self.speed: tuple[float, float] | None = None
        self.heat = self._find_heat()
        self.battery = self._find_battery()
        self.cards = self._find_cards()
        self.slow: tuple[float, dict[str, str]] = (-1e9, {})
        self.sample()

    def _find_heat(self) -> Path | None:
        for folder in sorted(self.sys.glob("class/hwmon/hwmon*")):
            if _read(folder / "name").strip() in {"coretemp", "k10temp", "zenpower", "cpu_thermal"} and (folder / "temp1_input").exists():
                return folder / "temp1_input"
        zones = sorted(self.sys.glob("class/thermal/thermal_zone*/temp"))
        named = [z for z in zones if _read(z.parent / "type").strip() in {"x86_pkg_temp", "cpu-thermal", "acpitz"}]
        return (named or zones or [None])[0]

    def _find_battery(self) -> Path | None:
        for folder in sorted(self.sys.glob("class/power_supply/*")):
            if _read(folder / "type").strip() == "Battery" and _read(folder / "scope").strip() != "Device" and (folder / "capacity").exists():
                return folder / "capacity"
        return None

    def _find_cards(self) -> set[str]:
        """Real network cards: not the loopback, bridges or the ends of containers."""
        return {folder.parent.name for folder in self.sys.glob("class/net/*/device")}

    def sample(self) -> None:
        first = _read(self.proc / "stat").split("\n", 1)[0].split()[1:9]
        if len(first) == 8 and all(n.isdigit() for n in first):
            ticks = [int(n) for n in first]
            total, idle = sum(ticks), ticks[3] + ticks[4]
            if self.busy and total > self.busy[0]:
                self.cpu = 100 * (1 - (idle - self.busy[1]) / (total - self.busy[0]))
            self.busy = (total, idle)
        came = went = 0
        for line in _read(self.proc / "net/dev").splitlines()[2:]:
            name, _, numbers = line.partition(":")
            values = numbers.split()
            if name.strip() in self.cards and len(values) > 8:
                came, went = came + int(values[0]), went + int(values[8])
        now = time.monotonic()
        if self.cards:
            if self.moved and now > self.moved[0]:
                past = now - self.moved[0]
                self.speed = (max(0, came - self.moved[1]) / past, max(0, went - self.moved[2]) / past)
            self.moved = (now, came, went)

    def _memory(self) -> str:
        found = {}
        for line in _read(self.proc / "meminfo").splitlines()[:5]:
            name, _, value = line.partition(":")
            found[name] = int(value.split()[0]) if value.split() else 0
        total, free = found.get("MemTotal", 0), found.get("MemAvailable", 0)
        return f"{(total - free) / 1024 ** 2:.1f}G ({100 * (total - free) / total:.0f}%)" if total and free else ""

    def _slow_ones(self) -> dict[str, str]:
        """These change slowly, so they are read twice a minute."""
        if time.monotonic() - self.slow[0] < 30:
            return self.slow[1]
        found = {}
        level = _read(self.battery).strip() if self.battery else ""
        if level.isdigit():
            found["BAT"] = f"{level}%"
        try:
            disk = shutil.disk_usage(Path.home())
            found["DISK"] = f"{100 * disk.used / max(1, disk.used + disk.free):.0f}%"
        except OSError:
            pass
        self.slow = (time.monotonic(), found)
        return found

    def show(self) -> list[tuple[str, str]]:
        """(label, value), in the order they are shown."""
        self.sample()
        values = {"TIME": time.strftime("%H:%M:%S"), **self._slow_ones()}
        if self.busy:
            heat = _read(self.heat).strip() if self.heat else ""
            degrees = f" ({int(heat) / 1000:.0f}°C)" if heat.isdigit() and int(heat) else ""
            values["CPU"] = (f"{self.cpu:3.0f}%" if self.cpu is not None else "  …%") + degrees
        elif hasattr(os, "getloadavg"):
            values["LOAD"] = f"{os.getloadavg()[0]:.1f}"
        values["RAM"] = self._memory()
        if self.speed:
            values["NET"] = f"↓{_short(self.speed[0])}/s ↑{_short(self.speed[1])}/s"
        up = _read(self.proc / "uptime").split()
        values["UP"] = _duration(float(up[0])) if up else ""
        order = ("TIME", "CPU", "LOAD", "RAM", "NET", "BAT", "DISK", "UP")
        return [(label, values[label]) for label in order if values.get(label)]


def as_line(values: list[tuple[str, str]], columns: int, theme: str) -> str:
    """The first line, never wider than the window."""
    values = list(values)

    def width() -> int:
        return 1 + sum(len(label) + 1 + len(value) for label, value in values) + 3 * (len(values) - 1)

    for label in _LEAVE_OUT_FIRST:
        if width() < columns:
            break
        values = [v for v in values if v[0] != label]

    def paint(text: str, which: tuple[str, str]) -> str:
        if theme == WARM:
            r, g, b = (int(which[0][i : i + 2], 16) for i in (1, 3, 5))
            return f"\x1b[38;2;{r};{g};{b}m{text}\x1b[39m"
        return f"\x1b[{which[1]}m{text}\x1b[39m"

    bar = paint(" │ ", ("#6f655c", "90"))
    return " " + bar.join(f"{paint(label, _COLOURS[label])} {value}" for label, value in values)


class Header:
    """Puts it on the screen and takes it off. Only the cursor keys of the terminal are used, no scroll area."""

    def __init__(self) -> None:
        self.readings: Readings | None = None
        self.size: tuple[int, int] | None = None  # of the window when it was put there; None: it is not there
        self.theme = TERMINAL

    @staticmethod
    def _window() -> tuple[int, int]:
        size = shutil.get_terminal_size()
        return size.columns, size.lines

    def show(self, theme: str, room: int = 0) -> None:
        """Before a prompt. `room`: free lines that are needed below it."""
        window = self._window()
        below = LINES + SPARE + room
        if self.size or not sys.stdout.isatty() or os.environ.get("TERM") in {None, "", "dumb"}:
            return
        if window[0] < SMALLEST[0] or window[1] < max(SMALLEST[1], below + 4):
            return
        self.readings = self.readings or Readings()
        self.theme, self.size = theme, window
        # lines that go off the top here do go to the scrollback; then insert, and follow with the cursor
        sys.stdout.write("\n" * below + f"\x1b[{below}A" + f"\x1b7\x1b[H\x1b[{LINES}L\x1b8\x1b[{LINES}B")
        self.paint()

    def paint(self) -> None:
        """Also called every second while the prompt waits."""
        if not self.size or not self.readings:
            return
        if self._window() != self.size:  # the window was resized, so nobody knows where the lines are now
            self.size = None
            return
        columns = self.size[0]
        line = as_line(self.readings.show(), columns, self.theme)
        rule = "\x1b[38;2;111;160;90m" if self.theme == WARM else "\x1b[32m"
        sys.stdout.write(f"\x1b7\x1b[H\x1b[0m{line}\x1b[K\x1b[2;1H{rule}{'─' * (columns - 1)}\x1b[0m\x1b[K\x1b8")
        sys.stdout.flush()

    def hide(self) -> None:
        """Before anything else is printed. What was moved down moves up again."""
        if self.size and self._window() == self.size:
            sys.stdout.write(f"\x1b7\x1b[H\x1b[{LINES}M\x1b8\x1b[{LINES}A")
            sys.stdout.flush()
        self.size = None
