"""The bar at the top of the window: time, processor, memory, network, battery, disk and uptime.

It is there while the prompt waits. A few lines are inserted at the top of the screen when the prompt appears,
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

from . import look

SPARE = 2  # free lines below the prompt, so that Enter does not scroll the screen while the header is there
SMALLEST = (40, 12)  # columns and lines
_COLOURS = {  # label -> 24-bit colour, and the terminal's own
    "TIME": ("#f2b45c", "33"), "CPU": ("#b9dba0", "32"), "LOAD": ("#b9dba0", "32"), "RAM": ("#a9c8f2", "34"), "NET": ("#a9c8f2", "36"),
    "BAT": ("#f2d08c", "33"), "DISK": ("#f5a9b8", "35"), "UP": ("#cdc4e6", "37"),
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


def _fitting(values: list[tuple[str, str]], columns: int, gap: int) -> list[tuple[str, str]]:
    """What there is room for in a window of this width."""
    values = list(values)
    for label in _LEAVE_OUT_FIRST:
        if sum(len(name) + 1 + len(value) for name, value in values) + gap * (len(values) - 1) <= columns:
            break
        values = [v for v in values if v[0] != label]
    return values


def _rgb(colour: str) -> str:
    return ";".join(str(int(colour[i : i + 2], 16)) for i in (1, 3, 5))


def plain_bar(values: list[tuple[str, str]], columns: int) -> list[str]:
    """In the terminal's own colours: one line, and a rule below it."""
    shown = _fitting(values, columns - 3, 3)
    text = " \x1b[90m│\x1b[39m ".join(f"\x1b[{_COLOURS[label][1]}m{label}\x1b[39m {value}" for label, value in shown)
    return [f" {text}", f"\x1b[90m{'─' * (columns - 1)}\x1b[39m"]


def glass_bar(values: list[tuple[str, str]], columns: int) -> list[str]:
    """A pane of warm glass, only as wide as it needs to be: half a line of edge, the text, half a line of edge."""
    shown = _fitting(values, columns - 8, 4)
    cells: list[tuple[str, str, bool]] = [(" ", look.GLASS_INK, False)] * 2
    for n, (label, value) in enumerate(shown):
        if n:
            cells += [(" ", look.GLASS_DIM, False)] * 4
        cells += [(ch, _COLOURS[label][0], True) for ch in label] + [(" ", look.GLASS_INK, False)]
        cells += [(ch, look.GLASS_INK, False) for ch in value]
    cells += [(" ", look.GLASS_INK, False)] * min(14, columns - 2 - len(cells))  # room to fade out
    width = len(cells)

    def edge(block: str, left: str, part: str) -> str:
        out, last = "", ""
        for i in range(width):
            colour = look.glass(i / width, part)
            if colour != last:
                out += f"\x1b[38;2;{_rgb(colour)}m"
                last = colour
            out += left if i == 0 else block
        return f" {out}\x1b[39m"

    middle, last = f"\x1b[38;2;{_rgb(look.glass(0))}m▐", ("", "", False)  # half a character, in line with the corners
    for i, (ch, colour, bold) in enumerate(cells[1:], start=1):
        now = (look.glass(i / width), colour, bold)
        if now != last:
            middle += f"\x1b[{'1' if bold else '22'};38;2;{_rgb(colour)};48;2;{_rgb(now[0])}m"
            last = now
        middle += ch
    return [edge("▄", "▗", "top"), f" {middle}\x1b[0m", edge("▀", "▝", "bottom")]


def _kind() -> str:
    """The terminals in which the bar was tested to leave nothing behind. Elsewhere it is not shown."""
    if os.environ.get("TMUX") or os.environ.get("TERM") == "xterm-kitty":
        return "plain"
    return "vte" if os.environ.get("VTE_VERSION") else ""


def _take_out(lines: int, columns: int, kind: str) -> str:
    """Delete lines at the top. GNOME Terminal and its relatives (VTE) would move them to the scrollback, except
    between side margins, so there it is done in two parts next to each other."""
    if kind != "vte":
        return f"\x1b[H\x1b[{lines}M"
    split = columns - 2
    return f"\x1b[?69h\x1b[1;{split}s\x1b[H\x1b[{lines}M\x1b[{split + 1};{columns}s\x1b[1;{split + 1}H\x1b[{lines}M\x1b[?69l"


class Header:
    """Puts it on the screen and takes it off again."""

    def __init__(self) -> None:
        self.readings: Readings | None = None
        self.size: tuple[int, int] | None = None  # of the window when it was put there; None: it is not there
        self.warm = False
        self.lines = 0
        self.kind = ""

    @staticmethod
    def _window() -> tuple[int, int]:
        size = shutil.get_terminal_size()
        return size.columns, size.lines

    def show(self, theme: str, room: int = 0) -> None:
        """Before a prompt. `room`: free lines that are needed below it."""
        window, self.warm, self.kind = self._window(), theme == look.WARM, _kind()
        self.lines = 3 if self.warm else 2
        below = self.lines + SPARE + room
        if self.size or not self.kind or not sys.stdout.isatty() or window[0] < SMALLEST[0] or window[1] < max(SMALLEST[1], below + 4):
            return
        self.readings = self.readings or Readings()
        self.size = window
        # lines that go off the top here do go to the scrollback; then insert, and follow with the cursor
        sys.stdout.write("\n" * below + f"\x1b[{below}A" + f"\x1b7\x1b[H\x1b[{self.lines}L\x1b8\x1b[{self.lines}B")
        self.paint()

    def paint(self) -> None:
        """Also called every second while the prompt waits."""
        if not self.size or not self.readings:
            return
        if self._window() != self.size:  # the window was resized, so nobody knows where the lines are now
            self.size = None
            return
        rows = (glass_bar if self.warm else plain_bar)(self.readings.show(), self.size[0])
        sys.stdout.write("\x1b7" + "".join(f"\x1b[{n};1H\x1b[0m{row}\x1b[0m\x1b[K" for n, row in enumerate(rows, start=1)) + "\x1b8")
        sys.stdout.flush()

    def hide(self) -> None:
        """Before anything else is printed. What was moved down moves up again."""
        if self.size and self._window() == self.size:
            sys.stdout.write(f"\x1b7{_take_out(self.lines, self.size[0], self.kind)}\x1b8\x1b[{self.lines}A")
            sys.stdout.flush()
        self.size = None
