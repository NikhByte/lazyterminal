"""`smartsh year`: your year in the terminal on one card, and `smartsh year card.svg` to share it.

Counted on this machine only. The card shows names of commands and numbers: no arguments, folders or files.
"""

from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from html import escape
from pathlib import Path

from . import look, stats
from .config import ensure_config
from .notice import human_time
from .personalization import LEARNING_PATH, is_sensitive_command
from .storage import read_json

DAYS = 365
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


def as_text(year: Year, theme: str = look.TERMINAL) -> str:
    out = [look.paint("Your year with smartsh", "bold", theme), ""]
    out += [f"  {look.paint(f'{number:>8}', 'accent', theme)}  {what}" for number, what in year.lines()]
    if year.top:
        most = max(count for _, count in year.top)
        out.append("")
        for name, count in year.top:
            bar = "█" * max(1, round(count / most * 30))
            out.append(f"  {name[:16]:<16}  {look.paint(bar, 'accent', theme)} {count:,}x")
    out += ["", look.paint("  A picture to share: smartsh year card.svg", "dim", theme)]
    return "\n".join(out)


def as_svg(year: Year) -> str:
    """A picture of 1200 by 630, the size that most sites show."""
    base, panel, ink, soft, accent = "#1f1b18", "#292320", "#eadfd2", "#a3968a", "#f2b45c"
    font = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200" height="630" role="img" aria-label="A year with smartsh">',
        f'<rect width="1200" height="630" fill="{base}"/>',
        f'<rect x="60" y="50" width="1080" height="530" rx="16" fill="{panel}"/>',
        f'<g font-family="{font}" fill="{ink}"><text x="140" y="130" font-size="32" font-weight="700">My year in the terminal</text>',
    ]
    y = 186
    for number, what in year.lines():
        out.append(f'<text x="290" y="{y}" font-size="24" font-weight="700" text-anchor="end" fill="{accent}">{escape(number)}</text>')
        out.append(f'<text x="314" y="{y}" font-size="22">{escape(what)}</text>')
        y += 36
    most = max((count for _, count in year.top), default=1)
    y = 420
    for name, count in year.top:
        out.append(f'<text x="290" y="{y}" font-size="20" text-anchor="end">{escape(name[:18])}</text>')
        out.append(f'<rect x="314" y="{y - 16}" width="{max(6, round(count / most * 600))}" height="18" rx="4" fill="{accent}"/>')
        out.append(f'<text x="1060" y="{y}" font-size="20" text-anchor="end" fill="{soft}">{count:,}x</text>')
        y += 29
    out.append(f'</g><text x="1110" y="606" font-family="{font}" font-size="18" text-anchor="end" fill="{ink}">smartsh</text></svg>')
    return "\n".join(out) + "\n"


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
                file.write(as_svg(year))
        except FileExistsError:
            print(f"{path} exists already. Choose another name.", file=sys.stderr)
            return 1
        except OSError as exc:
            print(f"Could not write {path}: {exc.strerror}", file=sys.stderr)
            return 1
        print(f"Wrote {path}. It opens in any browser.")
        return 0
    print(as_text(year, look.pick(cfg.get("theme"))))
    return 0
