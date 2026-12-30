"""`smartsh stats`: what smartsh did for you this week, counted on this machine only.

Command arguments are never stored: a failure is counted as "npm test" or "make", not the whole line.
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from .safety import split_commands, strip_prefixes
from .storage import DATA_DIR, number, read_json, update_json
from .subcommands import SUBCOMMANDS

STATS_PATH = DATA_DIR / "stats.json"
KEEP_DAYS = 366  # a year, for smartsh year


def command_label(line: str) -> str:
    """The command without its arguments; a subcommand only when it is a known one."""
    commands = split_commands(line)
    words, _ = strip_prefixes(commands[-1]) if commands else ([], False)
    if not words:
        return ""
    tool = words[0].rsplit("/", 1)[-1]
    if len(words) > 1 and words[1] in SUBCOMMANDS.get(tool, ()):
        return f"{tool} {words[1]}"
    return tool


def fix_label(typed: str, fixed: str) -> str:
    """Only the words that changed, among the first two: "gti -> git", "git stauts -> git status"."""
    a, b = typed.split()[:2], fixed.split()[:2]
    if not a or not b:
        return ""
    if a[0] != b[0] and a[1:] == b[1:]:
        return f"{a[0]} -> {b[0]}"
    if len(a) == 2 and len(b) == 2 and b[1] in SUBCOMMANDS.get(b[0], ()):
        return f"{' '.join(a)} -> {' '.join(b)}"
    return f"{a[0]} -> {b[0]}"


def record(kind: str, name: str, cfg: dict | None = None, path: Path | None = None) -> None:
    """kind: "fixed" (typos), "failed" (commands) or "stopped" (risky commands not run)."""
    if not name or not (cfg or {}).get("stats_enabled", True):
        return

    def change(data: dict) -> None:
        days = data.get("days") if isinstance(data.get("days"), dict) else {}
        oldest = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
        days = {day: value for day, value in days.items() if day >= oldest and isinstance(value, dict)}
        today = days.setdefault(date.today().isoformat(), {})
        if not isinstance(today.get(kind), dict):
            today[kind] = {}
        today[kind][name] = int(number(today[kind].get(name))) + 1
        data["days"] = days

    update_json(path or STATS_PATH, change)


def totals(days: int = 7, path: Path | None = None) -> dict[str, Counter]:
    result = {"fixed": Counter(), "failed": Counter(), "stopped": Counter()}
    stored = read_json(path or STATS_PATH).get("days")
    since = (date.today() - timedelta(days=days - 1)).isoformat()
    for day, kinds in (stored.items() if isinstance(stored, dict) else ()):
        if day >= since and isinstance(kinds, dict):
            for kind, counter in result.items():
                if isinstance(kinds.get(kind), dict):
                    counter.update({name: int(number(n)) for name, n in kinds[kind].items()})
    return result


def active_days(path: Path | None = None) -> list[str]:
    """The days on which anything was counted."""
    stored = read_json(path or STATS_PATH).get("days")
    return [day for day, kinds in stored.items() if kinds] if isinstance(stored, dict) else []


def by_day(days: int = 7, path: Path | None = None) -> list[tuple[str, int]]:
    """(first letter of the weekday, everything counted), the oldest day first."""
    stored = read_json(path or STATS_PATH).get("days")
    result = []
    for back in range(days - 1, -1, -1):
        day = date.today() - timedelta(days=back)
        kinds = stored.get(day.isoformat()) if isinstance(stored, dict) else None
        counts = [c for c in kinds.values() if isinstance(c, dict)] if isinstance(kinds, dict) else []
        result.append(("MTWTFSS"[day.weekday()], sum(n for c in counts for n in c.values() if isinstance(n, int))))
    return result


def _times(n: int) -> str:
    return "once" if n == 1 else f"{n} times"


def report(days: int = 7, path: Path | None = None) -> str:
    t = totals(days, path)
    if not any(t.values()):
        return f"Nothing counted in the last {days} days yet."
    fixed, failed, stopped = (sum(t[k].values()) for k in ("fixed", "failed", "stopped"))
    lines = [f"Your last {days} days with smartsh:", f"  Typos fixed          {fixed}"]
    lines += [f"    {name}  ({_times(n)})" for name, n in t["fixed"].most_common(3)]
    lines.append(f"  Failures explained   {failed}")
    lines += [f"    {name}  ({_times(n)})" for name, n in t["failed"].most_common(3)]
    lines.append(f"  Risky commands not run  {stopped}")
    lines.append("Counted on this machine only. Forget it all: smartsh stats reset")
    return "\n".join(lines)


def stats_main(args: list[str]) -> int:
    if args == ["reset"]:
        update_json(STATS_PATH, lambda data: data.clear())
        print("Forgot all stats.")
        return 0
    if not args:
        print(report())
        return 0
    if len(args) == 1 and args[0].isdigit() and 1 <= int(args[0]) <= KEEP_DAYS:
        print(report(int(args[0])))
        return 0
    print(f"usage: smartsh stats [DAYS (1-{KEEP_DAYS}) | reset]", file=sys.stderr)
    return 2
