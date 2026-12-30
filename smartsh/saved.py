"""Your own commands with a short name, and blanks to fill in.

    save deploy ssh {server} ./deploy.sh      @deploy web1      @deploy  (asks for the server)
"""

from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path
from typing import Callable

from .config import ensure_config
from .personalization import is_sensitive_command
from .storage import DATA_DIR, read_json, update_json

SAVED_PATH = DATA_DIR / "saved.json"
OFF = "Saved commands are off. Turn them on with: smartsh set saved_commands_enabled on"
_NAME = re.compile(r"[A-Za-z0-9][\w.-]*$")
# a word in braces, but not ${HOME}, @{u}, HEAD^{tree} or what is inside single quotes, as in awk '{print}'
_BLANK = re.compile(r"'[^']*'|(?<![$@^\\])\{([A-Za-z][\w-]*)\}")


def load(path: Path | None = None) -> dict[str, str]:
    stored = read_json(path or SAVED_PATH).get("commands")
    return {n: c for n, c in stored.items() if isinstance(c, str)} if isinstance(stored, dict) else {}


def blanks(command: str) -> list[str]:
    return list(dict.fromkeys(m[1] for m in _BLANK.finditer(command) if m[1]))


def fill(command: str, values: dict[str, str]) -> str:
    """Every value is quoted, so a space or a ; in it stays part of the value."""
    return _BLANK.sub(lambda m: shlex.quote(values[m[1]]) if m[1] in values else m[0], command)


def save(name: str, command: str, denylist: list[str], path: Path | None = None) -> str:
    """Returns what to tell the user."""
    name, command = name.lstrip("@"), command.strip()
    if not _NAME.match(name) or name in {"remove"}:
        return "The name can have letters, digits, - and _: save deploy ssh {server} ./deploy.sh"
    if not command or "\n" in command:
        return "Say which command: save deploy ssh {server} ./deploy.sh"
    if is_sensitive_command(command, denylist):
        return "Not saved: it looks like it holds a password or key. Use a blank for it, like {pw}, or a variable."
    before = load(path).get(name)

    def change(data: dict) -> None:
        commands = data.get("commands") if isinstance(data.get("commands"), dict) else {}
        data["commands"] = {**commands, name: command}

    if not update_json(path or SAVED_PATH, change):
        return "Could not write the file with saved commands."
    return f"Saved. Use it with: @{name}{' ' + ' '.join(b.upper() for b in blanks(command)) if blanks(command) else ''}" + (
        f"\nIt was: {before}" if before and before != command else ""
    )


def expand(line: str, ask: Callable[[str], str] | None, path: Path | None = None) -> tuple[str | None, str]:
    """`@deploy web1` -> (the command, ""), or (None, why not)."""
    try:
        words = shlex.split(line)
    except ValueError:
        return None, "The quotes in that line do not match up."
    name, given = words[0].lstrip("@"), words[1:]
    command = load(path).get(name)
    if command is None:
        close = [n for n in load(path) if n.startswith(name[:2])] if name else []
        return None, f"No saved command called {name}." + (f" There is: {', '.join(close)}" if close else " List them with: smartsh saved")
    wanted = blanks(command)
    if len(given) > len(wanted):
        if wanted:
            return None, f"@{name} has {len(wanted)} blank{'' if len(wanted) == 1 else 's'}: {', '.join(wanted)}"
        return f"{command} {shlex.join(given)}", ""  # as with an alias
    values = dict(zip(wanted, given))
    for blank in wanted[len(given):]:
        value = ask(f"{blank.replace('_', ' ')} (Enter to stop): ").strip() if ask else ""
        if not value:
            return None, "" if ask else f"@{name} needs: {', '.join(wanted)}"
        values[blank] = value
    return fill(command, values), ""


def _is_off() -> bool:
    off = not ensure_config().get("saved_commands_enabled", True)
    if off:
        print(OFF, file=sys.stderr)
    return off


def save_main(args: list[str]) -> int:
    if len(args) < 2:
        print("usage: smartsh save NAME COMMAND, for example: smartsh save deploy 'ssh {server} ./deploy.sh'", file=sys.stderr)
        return 2
    if _is_off():
        return 1
    # one argument is a line as typed; several were split by the shell
    message = save(args[0], args[1] if len(args) == 2 else " ".join(a if a in map("{{{}}}".format, blanks(a)) else shlex.quote(a) for a in args[1:]), ensure_config().get("learning_denylist_patterns", []))
    print(message)
    return 0 if message.startswith("Saved") else 1


def saved_main(args: list[str]) -> int:
    """List them, remove one, or print one with its blanks filled in."""
    if _is_off():
        return 1
    commands = load()
    if len(args) == 2 and args[0] == "remove":
        name = args[1].lstrip("@")
        if name not in commands:
            print(f"No saved command called {name}.", file=sys.stderr)
            return 1
        update_json(SAVED_PATH, lambda data: data["commands"].pop(name, None))
        print(f"Removed {name}. It was: {commands[name]}")
        return 0
    if args == ["remove"]:
        print("usage: smartsh saved remove NAME", file=sys.stderr)
        return 2
    if args:
        line, problem = expand(shlex.join(args), None)
        print(line if line else problem, file=sys.stdout if line else sys.stderr)
        return 0 if line else 1
    if not commands:
        print("No saved commands yet. Save one with: save deploy ssh {server} ./deploy.sh")
    width = max(map(len, commands), default=0) + 1
    for name in sorted(commands):
        print(f"  {'@' + name:<{width}}  {commands[name]}")
    if commands:
        print("Use one in the smartsh shell by its name. Remove one: smartsh saved remove NAME")
    return 0
