"""`smartsh year`: your year in the terminal on one card, and `smartsh year card.svg` to share it.

Counted on this machine only. The card shows names of commands and numbers: no arguments, folders or files.
"""

from __future__ import annotations

import os
import shutil
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from html import escape
from pathlib import Path

from . import stats
from .config import ensure_config
from .notice import human_time
from .personalization import LEARNING_PATH, is_sensitive_command
from .storage import read_json

DAYS = 365
WIDTH, HEIGHT = 74, 20
EMPTY = "Nothing to show yet. Use the smartsh shell for a while, then look again."


@dataclass
class Year:
    runs: int = 0
    different: int = 0
    top: list[tuple[str, int]] = field(default_factory=list)
    fixed: int = 0
    failed: int = 0
    stopped: int = 0
    typo: str = ""
    slowest: tuple[str, float] = ("", 0.0)
    days: int = 0  # with something counted
    streak: int = 0

    def __bool__(self) -> bool:
        return bool(self.runs or self.fixed or self.failed or self.stopped)

    def lines(self) -> list[tuple[str, str]]:
        """(number, what it is)"""
        rows = [(f"{self.runs:,}", f"commands that worked, {self.different:,} different ones")] if self.runs else []
        rows.append((f"{self.fixed:,}", f"typos fixed{f', mostly {self.typo}' if self.typo else ''}"))
        rows.append((f"{self.failed:,}", "failures explained"))
        rows.append((f"{self.stopped:,}", "risky commands not run"))
        if self.streak > 1:
            rows.append((f"{self.streak:,}", "days in a row, your longest streak"))
        if self.slowest[1] >= 60:
            rows.append((human_time(self.slowest[1]), f"your slowest regular: {self.slowest[0]}"))
        return rows


def _longest_run(days: list[date]) -> int:
    best = now = 0
    before = None
    for day in sorted(set(days)):
        now = now + 1 if before and day - before == timedelta(days=1) else 1
        best, before = max(best, now), day
    return best


def collect(denylist: list[str], learning: Path | None = None, counted: Path | None = None) -> Year:
    year, since = Year(), (date.today() - timedelta(days=DAYS - 1)).isoformat()
    commands = read_json(learning or LEARNING_PATH).get("commands")
    names: Counter = Counter()
    for line, entry in commands.items() if isinstance(commands, dict) else ():
        if not isinstance(entry, dict) or str(entry.get("last_used") or "") < since or is_sensitive_command(line, denylist):
            continue
        count, seconds = entry.get("count"), entry.get("seconds")
        if not isinstance(count, int):
            continue
        name = stats.command_label(line)
        year.runs, year.different = year.runs + count, year.different + 1
        names[name] += count
        if isinstance(seconds, (int, float)) and seconds > year.slowest[1]:
            year.slowest = (name, float(seconds))
    year.top = [(name, count) for name, count in names.most_common(5) if name]
    totals = stats.totals(DAYS, counted)
    year.fixed, year.failed, year.stopped = (sum(totals[k].values()) for k in ("fixed", "failed", "stopped"))
    year.typo = totals["fixed"].most_common(1)[0][0] if totals["fixed"] else ""
    active = []
    for day in stats.active_days(counted):
        try:
            active.append(date.fromisoformat(day))
        except ValueError:
            continue
    year.days, year.streak = len(active), _longest_run(active)
    return year


def as_text(year: Year) -> str:
    out = ["Your year with smartsh:"]
    out += [f"  {number:>8}  {what}" for number, what in year.lines()]
    if year.top:
        out.append("  Used most: " + ", ".join(f"{name} ({count}x)" for name, count in year.top))
    return "\n".join(out)


def draw(year: Year, columns: int, lines: int, theme: str, moment: float = 0.0) -> list[tuple[str, str]]:
    from .glass import Canvas

    c = Canvas(columns, lines, theme, moment)
    width, height = min(WIDTH, columns - 2), min(HEIGHT, lines - 2)
    x, y = (columns - width) // 2, (lines - height) // 2
    c.panel(x, y, width, height, "Your year with smartsh")
    row = y + 3
    for number, what in year.lines():
        if row < y + height - 1:
            c.put(x + 3, row, f"{number:>9}", "accent", bold=True)
            c.put(x + 14, row, what, "ink", room=width - 17)
        row += 1
    row += 1
    most = max((count for _, count in year.top), default=1)
    for name, count in year.top:
        if row < y + height - 2:
            c.put(x + 3, row, name, "ink", room=16)
            space = width - 32
            c.put(x + 20, row, "█" * max(1, round(count / most * space)), "accent")
            c.put(x + width - 3 - len(f"{count:,}x"), row, f"{count:,}x", "soft")
        row += 1
    if lines > height + 2:
        c.bar(x, lines - 1, width, "tint", 0.5)
        c.put(x + 1, lines - 1, "Esc: close   To share it: smartsh year card.svg", "soft", room=width - 2)
    return c.fragments()


def as_svg(year: Year, theme_name: str) -> str:
    """A picture of 1200 by 630, the size that most sites show. Real blur here: it is no terminal."""
    from .glass import THEMES, WHITE, mix

    t = THEMES.get(theme_name) or THEMES["glass"]

    def rgb(c: tuple[float, float, float]) -> str:
        return f"rgb({int(c[0])},{int(c[1])},{int(c[2])})"

    places = ((180, 120), (1050, 90), (330, 590), (980, 560))
    lights = "".join(
        f'<circle cx="{x}" cy="{y}" r="250" fill="{rgb(c)}" opacity="0.85"/>' for (x, y), c in zip(places, t.lights)
    )
    font = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200" height="630" role="img" aria-label="A year with smartsh">',
        '<defs><filter id="b" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="80"/></filter></defs>',
        f'<rect width="1200" height="630" fill="{rgb(t.base)}"/><g filter="url(#b)">{lights}</g>',
        f'<rect x="90" y="60" width="1020" height="510" rx="28" fill="{rgb(t.tint)}" fill-opacity="{t.amount}" '
        f'stroke="{rgb(mix(t.tint, WHITE, 0.5))}" stroke-opacity="0.5" stroke-width="1.5"/>',
        f'<g font-family="{font}" fill="{rgb(t.ink)}"><text x="140" y="130" font-size="32" font-weight="700">My year in the terminal</text>',
    ]
    y = 186
    for number, what in year.lines():
        out.append(f'<text x="290" y="{y}" font-size="24" font-weight="700" text-anchor="end" fill="{rgb(t.accent)}">{escape(number)}</text>')
        out.append(f'<text x="314" y="{y}" font-size="22">{escape(what)}</text>')
        y += 36
    most = max((count for _, count in year.top), default=1)
    y = 420
    for name, count in year.top:
        out.append(f'<text x="290" y="{y}" font-size="20" text-anchor="end">{escape(name[:18])}</text>')
        out.append(f'<rect x="314" y="{y - 16}" width="{max(6, round(count / most * 600))}" height="18" rx="4" fill="{rgb(t.accent)}"/>')
        out.append(f'<text x="1060" y="{y}" font-size="20" text-anchor="end" fill="{rgb(t.soft)}">{count:,}x</text>')
        y += 29
    out.append(f'</g><text x="1110" y="606" font-family="{font}" font-size="18" text-anchor="end" fill="{rgb(t.ink)}">smartsh</text></svg>')
    return "\n".join(out) + "\n"


def show(year: Year, theme: str, input=None, output=None) -> None:
    from prompt_toolkit.application import Application
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.layout import FormattedTextControl, Layout, Window
    from prompt_toolkit.output import ColorDepth

    kb = KeyBindings()

    @kb.add(Keys.Any)
    @kb.add("enter")
    @kb.add("escape", eager=True)
    @kb.add("c-c")
    def _(event) -> None:
        event.app.exit()

    def picture() -> list[tuple[str, str]]:
        size = app.output.get_size()
        return draw(year, size.columns, size.rows, theme, 6.0)

    app: Application = Application(
        layout=Layout(Window(FormattedTextControl(picture, focusable=True, show_cursor=False))),
        key_bindings=kb, full_screen=True, input=input, output=output,
        color_depth=ColorDepth.TRUE_COLOR if theme != "plain" else None,
    )
    app.ttimeoutlen = 0.05
    app.run()


def year_main(args: list[str]) -> int:
    if len(args) > 1 or (args and not args[0].endswith(".svg")):
        print("usage: smartsh year [FILE.svg]", file=sys.stderr)
        return 2
    cfg = ensure_config()
    patterns = cfg.get("learning_denylist_patterns", [])
    year = collect(patterns if isinstance(patterns, list) else [])
    if not year:
        print(EMPTY)
        return 1
    if args:
        path = Path(args[0]).expanduser()
        try:
            with open(path, "x", encoding="utf-8") as file:
                file.write(as_svg(year, str(cfg.get("theme"))))
        except FileExistsError:
            print(f"{path} exists already. Choose another name.", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"Could not write {path}: {exc.strerror}", file=sys.stderr)
            return 1
        print(f"Wrote {path}. It opens in any browser.")
        return 0
    size = shutil.get_terminal_size()
    if not (sys.stdout.isatty() and sys.stdin.isatty()) or size.columns < 50 or size.lines < 16 or os.environ.get("TERM") == "dumb":
        print(as_text(year))
        return 0
    from .glass import pick_theme

    show(year, pick_theme(cfg.get("theme")))
    return 0
