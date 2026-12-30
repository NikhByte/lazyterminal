"""What bash, zsh and fish show after a command failed. Called by the hooks of `smartsh init`.

It speaks only when it knows something that the command did not say itself: a fix that worked here before,
a mistyped subcommand, or an exit code with a hidden meaning. Otherwise nothing is printed.

The message goes to the terminal; the fix, if there is one, to stdout, for the shell to keep until a key is pressed.
Only a few small modules are loaded here, because this runs while the prompt waits.
"""

from __future__ import annotations

import os
import sys

from .config import ensure_config
from .explain import explain_failure
from .fixes import best_fix
from .safety import risk_reason
from .subcommands import SUBCOMMANDS

# codes that programs do not explain: not executable, stopped by a time limit, killed, crashed
_TELLING = {124, 126, 137, 139}


def _paint(text: str, code: str) -> str:
    plain = os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb" or not sys.stderr.isatty()
    return text if plain else f"\x1b[{code}m{text}\x1b[0m"


def meaning_of(line: str, code: int, folder: str) -> tuple[str, str]:
    """(what to say, the corrected command). Both empty when the command's own message is enough."""
    words = line.split()
    if code in _TELLING:
        return explain_failure(line, code, folder), ""
    if code < 124 and any(w in SUBCOMMANDS for w in words[:6]):
        text = explain_failure(line, code, folder)
        meant = text.partition("Did you mean: ")[2]
        if meant and meant != line:
            return f"Did you mean: {meant}", meant
    return "", ""


def after_main(args: list[str]) -> int:
    """`smartsh after CODE KEY` with "folder NUL command" on stdin. KEY says how the fix is taken in this shell."""
    if len(args) != 2 or not args[0].isdigit():
        return 2
    code, key = int(args[0]), args[1]
    folder, _, line = sys.stdin.read().partition("\0")
    line = line.strip().rstrip("\0")
    cfg = ensure_config()
    if not line or code in {0, 130} or not cfg.get("terminal_help_enabled", True):
        return 0
    patterns = cfg.get("learning_denylist_patterns", [])
    fix, worked = "", 0
    if cfg.get("fix_memory_enabled", True):
        fix, worked = best_fix(line, folder, patterns if isinstance(patterns, list) else [])
    if fix:
        text = f"{fix} fixed this here {worked} times" if worked > 1 else f"This may help: {fix}"
    else:
        text, fix = meaning_of(line, code, folder)
    if not text:
        return 0
    fix = "" if "\n" in fix or not all(ch.isprintable() for ch in fix) else fix
    hint = _paint(f"   {key}", "2") if fix and key else ""
    print(f"{_paint('✗' if 'utf' in (sys.stderr.encoding or '').lower() else 'x', '91')} {text}{hint}", file=sys.stderr)
    reason = risk_reason(fix) if fix else None
    if reason:
        print(f"  Careful with that one: {reason}.", file=sys.stderr)
    if fix:
        print(fix)
    return 0
