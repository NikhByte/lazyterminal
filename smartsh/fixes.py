"""Fix memory: `npm start` fails, `npm install` runs, `npm start` works. Next time, say what helped.

What helped is kept per folder in ~/.local/share/smartsh/fixes.json, on this machine only. A suggestion is
only ever shown, never run. Sensitive-looking commands are not remembered, neither as failure nor as fix.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from .config import ensure_config
from .personalization import is_sensitive_command
from .safety import risk_reason, split_commands, strip_prefixes
from .storage import DATA_DIR, read_json, update_json

FIXES_PATH = DATA_DIR / "fixes.json"
MAX_REMEMBERED = 300  # failed commands, over all folders
MAX_WAITING = 20
WAIT_SECONDS = 60 * 60.0  # a success hours later was probably not because of the commands in between

# commands that only look, or only open an editor: running them again fixes nothing
_ONLY_LOOKS = set(
    "ls cd pwd cat less more head tail bat echo printf clear history man which type whereis file stat tree wc diff cmp "
    "grep egrep fgrep rg ag find fd du df free ps top htop uptime date cal whoami id groups uname hostname env printenv "
    "ping dig nslookup host lsof ss netstat sleep time watch jq sort uniq cut test [ true false exit help why how j undo "
    "smartsh lazyterminal vim vi nvim nano emacs micro code subl gedit open xdg-open jobs".split()
)
_ONLY_LOOKS_SUB = {
    "git": set("status log diff show blame grep reflog shortlog describe rev-parse ls-files help".split()),
    "docker": set("ps images logs inspect stats top version info events port history search".split()),
    "npm": set("ls list ll view info outdated audit why explain search help version root prefix whoami".split()),
    "pip": set("list show freeze check search help index".split()),
    "cargo": set("tree search metadata help version".split()),
    "kubectl": set("get describe logs explain top version cluster-info api-resources".split()),
    "systemctl": set("status list-units list-timers list-unit-files is-active is-enabled is-failed show cat".split()),
    "apt": set("list search show policy".split()),
    "brew": set("list search info outdated doctor deps".split()),
}
_ONLY_LOOKS_SUB["pip3"] = _ONLY_LOOKS_SUB["pip"]
_ASKS_ONLY = {"--help", "--version"}
# exit code 1 of these means "no" or "nothing found", so it is no failure to fix
_NO_IS_FINE = {"grep", "egrep", "fgrep", "rg", "ag", "diff", "cmp", "test", "["}


def _only_looks(words: list[str]) -> bool:
    words, _ = strip_prefixes(words)
    if not words:
        return True
    if any(w.lstrip("12&").startswith(">") for w in words) and "/dev/null" not in words:
        return False  # it writes a file
    name, args = words[0].rsplit("/", 1)[-1], words[1:]
    if name in _ONLY_LOOKS or _ASKS_ONLY & set(args):
        return True
    return bool(args) and args[0] in _ONLY_LOOKS_SUB.get(name, ())


def changes_something(line: str) -> bool:
    """False for commands that only show things, such as `ls` and `git status`."""
    return any(not _only_looks(words) for words in split_commands(line))


def worth_watching(line: str, code: int) -> bool:
    """Whether a failure is one that another command could fix."""
    commands = split_commands(line)
    if code in {0, 130} or not commands or not changes_something(line):
        return False
    last, _ = strip_prefixes(commands[-1])
    return not (code == 1 and last and last[0].rsplit("/", 1)[-1] in _NO_IS_FINE)


def _dicts(value: object) -> dict[str, dict]:
    """Only the entries that are what they should be, so a damaged file never breaks the shell."""
    return {k: v for k, v in value.items() if isinstance(v, dict)} if isinstance(value, dict) else {}


def _folders(data: dict) -> dict[str, dict[str, dict]]:
    """folder -> failed command -> fix -> its counts"""
    folders = _dicts(data.get("folders"))
    return {f: {cmd: _dicts(known) for cmd, known in _dicts(failed).items()} for f, failed in folders.items()}


def _trim(folders: dict[str, dict[str, dict]]) -> dict[str, dict[str, dict]]:
    def last_used(fixes: dict) -> float:
        return max((float(e.get("last", 0)) for e in fixes.values()), default=0.0)

    all_failed = [(last_used(fixes), f, cmd) for f, failed in folders.items() for cmd, fixes in failed.items()]
    for _, folder, cmd in sorted(all_failed, reverse=True)[MAX_REMEMBERED:]:
        del folders[folder][cmd]
    return {f: failed for f, failed in folders.items() if failed}


def _count(folder: str, failed: str, fixes: list[str], kind: str, path: Path | None) -> None:
    def change(data: dict) -> None:
        folders, now = _folders(data), time.time()
        known = folders.setdefault(folder, {}).setdefault(failed, {})
        for n, fix in enumerate(fixes):
            if kind == "missed" and fix not in known:
                continue
            entry = known.setdefault(fix, {"worked": 0, "missed": 0})
            entry[kind] = int(entry.get(kind, 0)) + 1
            if kind == "worked":
                entry["last"] = now + n / 1000  # of several, the one right before the success is the likeliest
        if not known:
            del folders[folder][failed]
        data["folders"] = _trim(folders)

    update_json(path or FIXES_PATH, change)


class FixTracker:
    """Watches the commands of one shell for: fails, something else runs, works."""

    def __init__(self) -> None:
        self._waiting: dict[tuple[str, str], tuple[float, list[str]]] = {}

    def ran(self, line: str, code: int, folder: str, denylist: list[str], path: Path | None = None) -> None:
        """Call after every command, with the folder it was typed in."""
        line, now = line.strip(), time.monotonic()
        self._waiting = {k: v for k, v in self._waiting.items() if now - v[0] < WAIT_SECONDS}
        if is_sensitive_command(line, denylist):
            return
        key = (folder, line)
        if code == 0:
            tried = self._waiting.pop(key, (now, []))[1]
            if tried:
                _count(folder, line, tried, "worked", path)
            elif changes_something(line):
                for (where, _), (_, between) in self._waiting.items():
                    if where == folder:
                        if line in between:
                            between.remove(line)
                        between.append(line)
        elif worth_watching(line, code):
            tried = self._waiting.pop(key, (now, []))[1]
            if tried:  # it did not help this time
                _count(folder, line, tried, "missed", path)
            self._waiting[key] = (now, [])
            while len(self._waiting) > MAX_WAITING:
                self._waiting.pop(next(iter(self._waiting)))


def learn(text: str, denylist: list[str], path: Path | None = None) -> None:
    """From the hooks of bash, zsh and fish: exit code, folder, the command that failed before, and what
    worked since then as `folder|command`, each ended by \\0."""
    fields = text.split("\0")[:-1]
    if len(fields) < 4 or not fields[0].isdigit():
        return
    code, folder, line, *worked = fields
    tracker = FixTracker()
    tracker.ran(line, 1, folder, denylist, path)
    for item in worked:
        if item.startswith(f"{folder}|"):
            tracker.ran(item[len(folder) + 1 :], 0, folder, denylist, path)
    tracker.ran(line, int(code), folder, denylist, path)


def _best(known: dict) -> tuple[str, dict] | None:
    good = [(fix, e) for fix, e in known.items() if int(e.get("worked", 0)) > int(e.get("missed", 0))]
    return max(good, key=lambda item: (int(item[1]["worked"]), float(item[1].get("last", 0))), default=None)


def best_fix(line: str, folder: str, denylist: list[str], path: Path | None = None) -> tuple[str, int]:
    """The command that helped before and how often, or ("", 0)."""
    found = _best(_folders(read_json(path or FIXES_PATH)).get(folder, {}).get(line.strip(), {}))
    return (found[0], int(found[1]["worked"])) if found and not is_sensitive_command(f"{line} {found[0]}", denylist) else ("", 0)


def suggestion(line: str, folder: str, denylist: list[str], path: Path | None = None) -> list[str]:
    """What to print after `line` failed in `folder`: nothing, the fix, or the fix and why to be careful."""
    line = line.strip()
    found = _best(_folders(read_json(path or FIXES_PATH)).get(folder, {}).get(line, {}))
    if not found or is_sensitive_command(f"{line} {found[0]}", denylist):
        return []
    fix, entry = found
    verb = "this fixed it" if int(entry["worked"]) >= 2 else "this may help"
    lines = [f"Last time {line} failed here, {verb}: {fix}"]
    reason = risk_reason(fix)
    if reason:
        lines.append(f"Careful with that one: {reason}.")
    return lines


def fixes_main(args: list[str]) -> int:
    if args == ["learn"]:
        cfg = ensure_config()
        if cfg.get("fix_memory_enabled", True) and cfg.get("fix_memory_in_terminal_enabled", False):
            learn(sys.stdin.read(), cfg.get("learning_denylist_patterns", []))
        return 0
    if args == ["reset"]:
        update_json(FIXES_PATH, lambda data: data.clear())
        print("Forgot all fixes.")
        return 0
    if args:
        print("usage: smartsh fixes [reset]", file=sys.stderr)
        return 2
    folders = _folders(read_json(FIXES_PATH))
    here, shown = os.getcwd(), 0
    for folder in sorted(folders, key=lambda f: (f != here, f)):
        found = [(cmd, best) for cmd, fixes in folders[folder].items() if (best := _best(fixes))]
        if found:
            print(f"{folder}{'  (this folder)' if folder == here else ''}")
        for cmd, (fix, entry) in found:
            worked = int(entry["worked"])
            print(f"  {cmd}  <-  {fix}  (worked {'once' if worked == 1 else f'{worked} times'})")
            shown += 1
    print("Forget them all: smartsh fixes reset" if shown else "No fixes yet. They are noticed in the smartsh shell.\n"
          "For your normal terminal too: smartsh set fix_memory_in_terminal_enabled on, then open a new one.")
    return 0
