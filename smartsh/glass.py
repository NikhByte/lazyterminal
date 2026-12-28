"""Glass panels in a terminal: soft lights behind tinted panels, drawn with coloured half blocks.

A terminal cannot blur what other programs printed, so a screen drawn here paints its own background.
Without 24-bit colour, over ssh or with NO_COLOR set, the plain theme is used: the same layout, only lines.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass

from prompt_toolkit.utils import get_cwidth

Colour = tuple[float, float, float]
WHITE: Colour = (255, 255, 255)


@dataclass(frozen=True)
class Theme:
    base: Colour
    lights: tuple[Colour, ...]
    tint: Colour  # of the panels, and how much of it
    amount: float
    ink: Colour
    soft: Colour  # less important text
    accent: Colour
    warn: Colour
    good: Colour
    lines: bool = False  # panels get a line around them instead of a light edge


THEMES = {
    "glass": Theme(
        (13, 16, 34), ((92, 88, 235), (0, 160, 180), (214, 66, 150), (232, 120, 60)), (16, 18, 42), 0.62,
        (247, 249, 255), (192, 200, 226), (140, 240, 224), (255, 186, 110), (126, 231, 160),
    ),
    "neon": Theme(
        (6, 5, 14), ((120, 0, 200), (0, 90, 190), (200, 0, 110), (40, 0, 110)), (4, 3, 12), 0.74,
        (236, 240, 255), (166, 166, 212), (255, 100, 200), (255, 186, 92), (126, 231, 160), lines=True,
    ),
    "light": Theme(
        (222, 226, 240), ((205, 200, 250), (255, 214, 226), (200, 236, 236), (255, 232, 200)), WHITE, 0.62,
        (38, 42, 66), (80, 86, 118), (92, 72, 214), (156, 70, 6), (10, 104, 70),
    ),
}
PLAIN = "plain"
NAMES = [*THEMES, PLAIN]


def full_colour() -> bool:
    """Whether the terminal says that it shows 24-bit colour, and the connection is quick enough for it."""
    if os.environ.get("NO_COLOR") or os.environ.get("SSH_CONNECTION") or os.environ.get("TERM") == "dumb":
        return False
    term = os.environ.get("TERM", "")
    return os.environ.get("COLORTERM") in {"truecolor", "24bit"} or any(
        name in term for name in ("direct", "kitty", "ghostty", "alacritty", "wezterm")
    )


def pick_theme(name: object) -> str:
    return name if isinstance(name, str) and name in THEMES and full_colour() else PLAIN


def mix(a: Colour, b: Colour, t: float) -> Colour:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def _hex(c: Colour) -> str:
    return f"#{int(c[0]) & 252:02x}{int(c[1]) & 252:02x}{int(c[2]) & 252:02x}"  # fewer colours, less to send


def backdrop(width: int, height: int, theme: Theme, moment: float) -> list[list[Colour]]:
    """The lights, two pixels per line of text. Every light is a soft round spot on a slow orbit."""
    spots = []
    for n, colour in enumerate(theme.lights):
        angle = moment * (0.25 + n * 0.07) + n * 1.9
        x, y = width * (0.5 + 0.42 * math.cos(angle)), height * (1 + 0.85 * math.sin(angle * 1.3))
        size = max(1.0, (width * (0.20 + 0.035 * n)) ** 2)
        across = [math.exp(-((i - x) ** 2) / size) for i in range(0, width + 2, 2)]
        down = [0.85 * math.exp(-((j - y) ** 2) / size) for j in range(height * 2)]
        spots.append((colour, across, down))
    rows = []
    for j in range(height * 2):
        row: list[Colour] = []
        for i in range((width + 1) // 2):
            r, g, b = theme.base
            for (lr, lg, lb), across, down in spots:
                k = across[i] * down[j]
                if k > 0.01:
                    r, g, b = r + (lr - r) * k, g + (lg - g) * k, b + (lb - b) * k
            row += [(r, g, b), (r, g, b)]
        rows.append(row[:width])
    return rows


class Canvas:
    """A screen of characters. `put` writes text, `panel` lays glass over what is there."""

    def __init__(self, width: int, height: int, theme_name: str, moment: float = 0.0) -> None:
        self.width, self.height = width, height
        self.theme = THEMES.get(theme_name)
        self.pixels = backdrop(width, height, self.theme, moment) if self.theme else []
        self.cells: dict[tuple[int, int], tuple[str, object, bool]] = {}

    def put(self, x: int, y: int, text: str, colour: str | Colour = "ink", bold: bool = False, room: int | None = None) -> int:
        """Returns where the text ended. Longer than `room` it is cut, with an ellipsis."""
        text = "".join(ch if ch.isprintable() else " " for ch in text)
        end = min(self.width, x + room) if room is not None else self.width
        if x + get_cwidth(text) > end:
            while text and x + get_cwidth(text) + 1 > end:
                text = text[:-1]
            text += "…"
        for ch in text:
            wide = get_cwidth(ch)
            if wide < 1 or x + wide > end or not 0 <= y < self.height:
                continue
            self.cells[x, y] = (ch, colour, bold)
            if wide == 2:
                self.cells[x + 1, y] = ("", colour, bold)
            x += wide
        return x

    def bar(self, x: int, y: int, width: int, colour: str | Colour = "accent", amount: float = 0.24) -> None:
        """A tinted strip, for the selected line and the text field."""
        if self.theme and 0 <= y < self.height:
            for row in (self.pixels[y * 2], self.pixels[y * 2 + 1]):
                for i in range(max(0, x), min(self.width, x + width)):
                    row[i] = mix(row[i], self._colour(colour), amount)

    def panel(self, x: int, y: int, width: int, height: int, title: str = "") -> None:
        theme = self.theme
        right, bottom = x + width - 1, y + height - 1
        if theme:
            for j in range(y * 2, (bottom + 1) * 2):
                row, down = self.pixels[j], (j - y * 2) / (height * 2)
                for i in range(x, right + 1):
                    c = mix(row[i], theme.tint, theme.amount)
                    shine = 0.13 * (1 - ((i - x) / width + down) * 1.1)
                    row[i] = mix(c, WHITE, shine) if shine > 0 and not theme.lines else c
        if theme and not theme.lines:  # light catches the top and left edge
            for i in range(width):
                self.put(x + i, y, "▔", mix(self.pixels[y * 2][x + i], WHITE, 0.62 * (1 - 0.8 * i / width)))
            for j in range(1, height):
                self.put(x, y + j, "▏", mix(self.pixels[(y + j) * 2][x], WHITE, 0.62 * (1 - 0.8 * j / height)))
            self.put(x + 3, y + 1, title, "soft", bold=True, room=width - 5)
            return
        start, stop = (theme.accent, (60, 170, 255)) if theme else ("soft", "soft")
        for i in range(width):
            c = mix(start, stop, i / width) if theme else "soft"
            self.put(x + i, y, "╭" if i == 0 else "╮" if i == width - 1 else "─", c)
            self.put(x + i, bottom, "╰" if i == 0 else "╯" if i == width - 1 else "─", c)
        for j in range(y + 1, bottom):
            self.put(x, j, "│", start)
            self.put(right, j, "│", stop)
        if title:
            self.put(x + 2, y, f" {title} ", "ink", bold=True, room=width - 4)

    def _colour(self, colour: object) -> Colour:
        return getattr(self.theme, colour) if isinstance(colour, str) else colour  # type: ignore[return-value]

    _PLAIN = {"accent": "ansicyan", "warn": "ansiyellow", "good": "ansigreen"}

    def fragments(self) -> list[tuple[str, str]]:
        """What prompt_toolkit shows: (style, text) pairs."""
        out: list[tuple[str, str]] = []
        for y in range(self.height):
            style, run = "", ""
            for x in range(self.width):
                cell = self.cells.get((x, y))
                if self.theme:
                    top, low = self.pixels[y * 2][x], self.pixels[y * 2 + 1][x]
                    if cell:
                        ch, now = cell[0], f"bg:{_hex(mix(top, low, 0.5))} {_hex(self._colour(cell[1]))}"
                    else:
                        ch, now = "▀", f"bg:{_hex(low)} {_hex(top)}"
                else:
                    ch, now = (cell[0], self._PLAIN.get(str(cell[1]), "")) if cell else (" ", "")
                if cell and cell[2]:
                    now += " bold"
                if now != style:
                    if run:
                        out.append((style, run))
                    style, run = now, ""
                run += ch
            out.append((style, run + ("\n" if y < self.height - 1 else "")))
        return out
