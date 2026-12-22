"""Use smartsh from bash, zsh, or fish: `eval "$(smartsh init bash)"` or `smartsh init fish | source`.

It adds two things and does not replace your shell:
  - typo fixing: when a command is not found, the fixed command is offered or run
  - `why`: explains the last failed command
"""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

from .autocorrect import maybe_autocorrect
from .config import ensure_config
from .defaults import DANGEROUS_PREFIXES
from .explain import explain_failure
from .personalization import discover_path_commands, is_sensitive_command

BASH_SNIPPET = r'''# smartsh integration (bash)
# Typo fixing needs bash 4 or newer (macOS ships bash 3.2, where only `why` is available).
if [ "${BASH_VERSINFO[0]:-0}" -ge 4 ]; then
  command_not_found_handle() {
    local fixed
    fixed="$(command smartsh fix -- "$@")" || { printf 'bash: %s: command not found\n' "$1" >&2; return 127; }
    eval "$fixed"
  }
fi
why() {
  local code=$?
  command smartsh explain "$code" "$(fc -ln -1 -1 2>/dev/null)"
}
'''

ZSH_SNIPPET = r'''# smartsh integration (zsh)
command_not_found_handler() {
  local fixed
  fixed="$(command smartsh fix -- "$@")" || { printf 'zsh: command not found: %s\n' "$1" >&2; return 127; }
  eval "$fixed"
}
why() {
  local code=$?
  command smartsh explain "$code" "$(fc -ln -1 -1 2>/dev/null)"
}
'''

FISH_SNIPPET = r'''# smartsh integration (fish)
function fish_command_not_found
  set -l fixed (command smartsh fix -- $argv)
  if test $status -ne 0
    printf 'fish: Unknown command: %s\n' "$argv[1]" >&2
    return 127
  end
  eval $fixed
end
function why
  set -l code $status
  command smartsh explain $code "$history[1]"
end
'''


def detect_shell() -> str:
    name = Path(os.environ.get("SHELL", "")).name
    if name == "zsh":
        return "zsh"
    if name == "fish":
        return "fish"
    return "bash"


def init_main(args: list[str]) -> int:
    shell = args[0] if args else detect_shell()
    if shell == "bash":
        print(BASH_SNIPPET, end="")
        return 0
    if shell == "zsh":
        print(ZSH_SNIPPET, end="")
        return 0
    if shell == "fish":
        print(FISH_SNIPPET, end="")
        return 0
    print(
        f"smartsh: unknown shell '{shell}'. Use: smartsh init bash, zsh, or fish",
        file=sys.stderr,
    )
    return 2


def _is_risky(line: str, denylist: list[str]) -> bool:
    lowered = line.strip().lower()
    while lowered.startswith("sudo "):
        lowered = lowered[5:].lstrip()
    return any(lowered.startswith(p) for p in DANGEROUS_PREFIXES) or is_sensitive_command(line, denylist)


def _ask_tty(question: str) -> bool:
    try:
        with open("/dev/tty", "r+") as tty:
            tty.write(question)
            tty.flush()
            return tty.readline().strip().lower() in {"y", "yes"}
    except OSError:
        return False


def fix_main(args: list[str]) -> int:
    """Print the fixed command line on stdout (for the shell to eval). Exit 1 means no fix."""
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        return 1
    cfg = ensure_config()
    if not cfg.get("autocorrect_enabled", True):
        return 1
    head = args[0]
    fixed_head, reason = maybe_autocorrect(
        head,
        cfg.get("typo_map", {}),
        sorted(set(cfg.get("custom_commands", [])) | discover_path_commands()),
        float(cfg.get("autocorrect_threshold", 0.78)),
    )
    if fixed_head == head:
        return 1
    line = " ".join([fixed_head, *(shlex.quote(a) for a in args[1:])])
    print(f"autocorrect [{reason}]: {head} -> {fixed_head}", file=sys.stderr)

    first = fixed_head.split()[0]
    if shutil.which(first) is None:
        # a shell builtin such as cd: a handler runs in a subshell, so it cannot change your folder
        print(f"Did you mean: {line}", file=sys.stderr)
        return 1
    if cfg.get("confirm_dangerous", True) and _is_risky(line, cfg.get("learning_denylist_patterns", [])):
        if not _ask_tty(f"Run `{line}`? [y/N] "):
            return 1
    print(line)
    return 0


def explain_main(args: list[str]) -> int:
    if not args:
        print("usage: smartsh explain <exit-code> [command line]", file=sys.stderr)
        return 2
    try:
        code = int(args[0])
    except ValueError:
        print("smartsh: the exit code must be a number", file=sys.stderr)
        return 2
    line = " ".join(args[1:]).strip()
    if code == 0:
        print("The last command succeeded, so there is nothing to explain.")
        return 0
    print(f"explain: {explain_failure(line, code, cwd=os.getcwd())}")
    return 0
