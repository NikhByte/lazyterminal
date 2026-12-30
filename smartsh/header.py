"""The status bar of the smartsh shell: time, processor, memory, network, battery, disk and uptime.

prompt_toolkit draws it below the prompt, like every other part of it, and takes it away before a command runs.
So it survives a resize, works in every terminal and never ends up in the scrollback.

Everything is read from this computer's own files (/proc and /sys), without starting other programs. macOS has
no such files, so it shows what Python itself can tell: time, load, disk.
"""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from . import look

_COLOURS = {  # label -> 24-bit colour, and one of the terminal's own
    "TIME": ("#f2b45c", "ansiyellow"), "CPU": ("#b9dba0", "ansigreen"), "LOAD": ("#b9dba0", "ansigreen"), "RAM": ("#a9c8f2", "ansiblue"), "NET": ("#a9c8f2", "ansicyan"),
    "BAT": ("#f2d08c", "ansiyellow"), "DISK": ("#f5a9b8", "ansimagenta"), "UP": ("#cdc4e6", ""),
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
        self.last: float | None = None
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
        return next(iter(named or zones), None)

    def _find_battery(self) -> Path | None:
        for folder in sorted(self.sys.glob("class/power_supply/*")):
            if _read(folder / "type").strip() == "Battery" and _read(folder / "scope").strip() != "Device" and (folder / "capacity").exists():
                return folder / "capacity"
        return None

    def _find_cards(self) -> set[str]:
        """Real network cards: not the loopback, bridges or the ends of containers."""
        return {folder.parent.name for folder in self.sys.glob("class/net/*/device")}

    def sample(self) -> None:
        """At most once a second, also when the bar is drawn at every key: over less, the speeds mean nothing."""
        if self.last is not None and time.monotonic() - self.last < 0.9:
            return
        self.last = time.monotonic()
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
        if self.cpu is not None:  # not before there are two readings
            heat = _read(self.heat).strip() if self.heat else ""
            degrees = f" ({int(heat) / 1000:.0f}°C)" if heat.isdigit() and int(heat) else ""
            values["CPU"] = f"{self.cpu:3.0f}%{degrees}"
        elif not self.busy and hasattr(os, "getloadavg"):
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


def toolbar(readings: Readings, columns: int, warm: bool) -> list[tuple[str, str]]:
    """The bar for prompt_toolkit, never wider than the window."""
    shown = _fitting(readings.show(), columns - 4, 3)
    out: list[tuple[str, str]] = [("", " ")]
    for n, (label, value) in enumerate(shown):
        colour, own = _COLOURS[label]
        out += [("", "   ")] if n else []
        out += [(f"{colour if warm else own} bold", label), (look.GLASS_INK if warm else "", f" {value}")]
    if not warm:
        return out
    glass, place = [], 0
    for style, text in out:  # every character gets the colour of the glass behind it
        for ch in text:
            glass.append((f"{style} bg:{look.glass(place / columns)}", ch))
            place += 1
    return glass
