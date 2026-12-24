"""Use smartsh from bash, zsh, or fish: `eval "$(smartsh init bash)"` or `smartsh init fish | source`.

It adds four things and does not replace your shell:
  - typo fixing: when a command is not found, the fixed command is offered or run
  - `why`: explains the last failed command
  - `how`: finds a command in plain words, `how unzip a file` (skipped when you already have a `how`)
  - `j`: jumps to a folder you use often, `j api` (skipped when you already have a `j`)
"""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

from .autocorrect import is_guess, join_words, maybe_autocorrect
from .config import ensure_config
from .errors import explain_error_text
from .explain import explain_failure
from .howto import answer
from .packages import install_command
from .parts import explain_command, looks_like_command
from .personalization import discover_path_commands, is_sensitive_command
from .safety import risk_reason
from .subcommands import fix_subcommand
from . import fixes, stats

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
# j: jump to a folder you use often. Folders are counted in the background, when you change folder.
__smartsh_chpwd() {
  local code=$?
  if [ "$PWD" != "${__smartsh_pwd:-}" ]; then
    __smartsh_pwd=$PWD
    (command smartsh dirs add -- "$PWD" >/dev/null 2>&1 &)
  fi
  return $code
}
case "${PROMPT_COMMAND:-}" in
  *__smartsh_chpwd*) ;;
  *) PROMPT_COMMAND="__smartsh_chpwd${PROMPT_COMMAND:+;$PROMPT_COMMAND}" ;;
esac
if ! type j >/dev/null 2>&1; then
  eval 'j() { local d; d="$(command smartsh dirs find -- "$@")" && builtin cd -- "$d" && pwd; }'
fi
if ! type how >/dev/null 2>&1; then
  eval 'how() { local c; c="$(command smartsh how --pick -- "$@")" || return 1; history -s -- "$c"; eval "$c"; }'
fi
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
# j: jump to a folder you use often. Folders are counted in the background, when you change folder.
__smartsh_chpwd() { (command smartsh dirs add -- "$PWD" >/dev/null 2>&1 &) }
autoload -Uz add-zsh-hook && add-zsh-hook chpwd __smartsh_chpwd
if ! type j >/dev/null 2>&1; then
  eval 'j() { local d; d="$(command smartsh dirs find -- "$@")" && builtin cd -- "$d" && pwd; }'
fi
if ! type how >/dev/null 2>&1; then
  eval 'how() { local c; c="$(command smartsh how --pick -- "$@")" || return 1; print -rs -- "$c"; eval "$c"; }'
fi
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
# j: jump to a folder you use often. Folders are counted in the background, when you change folder.
function __smartsh_chpwd --on-variable PWD
  command smartsh dirs add -- "$PWD" >/dev/null 2>&1 &
  disown 2>/dev/null
end
if not type -q j
  function j
    set -l d (command smartsh dirs find -- $argv)
    and builtin cd -- "$d"
    and pwd
  end
end
if not type -q how
  function how
    set -l c (command smartsh how --pick -- $argv)
    and eval $c
  end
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
    return risk_reason(line) is not None or is_sensitive_command(line, denylist)


def _read_tty(question: str) -> str:
    """Ask on the terminal itself, since stdout is captured. No terminal, or Ctrl+C, gives an empty answer."""
    try:
        # opened twice: Python cannot open a terminal for reading and writing at once ("r+" needs seeking)
        with open("/dev/tty", "w", encoding="utf-8") as screen, open("/dev/tty", encoding="utf-8") as keyboard:
            screen.write(question)
            screen.flush()
            return keyboard.readline().strip()
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return ""
    except (OSError, UnicodeDecodeError):
        return ""


def _ask_tty(question: str) -> bool:
    return _read_tty(question).lower() in {"y", "yes"}


def how_main(args: list[str]) -> int:
    """`how WORDS` shows the command. `--pick`, used by the shell function, also fills it in and prints it."""
    pick = args[:1] == ["--pick"]
    words = [a for a in args[1 if pick else 0:] if a != "--"]
    if not words:
        print("Say what you want to do: how unzip a file", file=sys.stderr)
        return 2
    if not pick:
        answer(" ".join(words), print)
        return 0

    def ask_yes(question: str) -> bool:
        reason = risk_reason(question.partition(": ")[2])
        if reason:
            print(f"Careful: {reason}.", file=sys.stderr)
        return _ask_tty(f"{question}  [y/N] ")

    line = answer(" ".join(words), lambda text: print(text, file=sys.stderr), _read_tty, ask_yes)
    if line is None:
        return 1
    print(line)
    return 0


def fix_main(args: list[str]) -> int:
    """Print the fixed command line on stdout (for the shell to eval). Exit 1 means no fix."""
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        return 1
    cfg = ensure_config()
    if not cfg.get("autocorrect_enabled", True):
        return 1
    typed = " ".join(args)
    head = args[0]
    known = sorted(set(cfg.get("custom_commands", [])) | discover_path_commands())
    joined = join_words(head, args[1], known) if len(args) > 1 else None
    if joined:
        fixed_head, reason = joined, f"joined '{head} {args[1]}' -> '{joined}'"
        args = args[1:]  # the second word is now part of the command
    else:
        fixed_head, reason = maybe_autocorrect(
            head, cfg.get("typo_map", {}), known, float(cfg.get("autocorrect_threshold", 0.78))
        )
    if fixed_head == head:
        install = install_command(head)
        if install:
            print(f"smartsh: {head} is not installed. Install it with: {install}", file=sys.stderr)
        return 1
    line = " ".join([fixed_head, *(shlex.quote(a) for a in args[1:])])
    guess = is_guess(reason) and cfg.get("confirm_guesses", True)
    if not guess:
        print(f"autocorrect [{reason}]: {head} -> {fixed_head}", file=sys.stderr)
    line, sub_reason = fix_subcommand(line)
    if sub_reason and not guess:
        print(f"autocorrect [{sub_reason}]", file=sys.stderr)

    first = fixed_head.split()[0]
    if shutil.which(first) is None:
        # a shell builtin such as cd: a handler runs in a subshell, so it cannot change your folder
        print(f"Did you mean: {line}", file=sys.stderr)
        return 1
    risky = cfg.get("confirm_dangerous", True) and _is_risky(line, cfg.get("learning_denylist_patterns", []))
    if risky:
        reason = risk_reason(line)
        if reason:
            print(f"Careful: {reason}.", file=sys.stderr)
    if (guess or risky) and not _ask_tty(f"Did you mean: {line}  [y/N] " if guess else f"Run `{line}`? [y/N] "):
        if risky:
            stats.record("stopped", stats.command_label(line), cfg)
        return 1
    stats.record("fixed", stats.fix_label(typed, line), cfg)
    print(line)
    return 0


def explain_main(args: list[str]) -> int:
    """`explain CODE [CMD]` for an exit code, `explain "message"` or `explain -` (stdin) for an error text."""
    if not args:
        print('usage: smartsh explain CODE [COMMAND]   or   smartsh explain "error message"', file=sys.stderr)
        return 2
    try:
        code = int(args[0])
    except ValueError:
        if args == ["-"]:
            return _explain_text(sys.stdin.read())
        return _explain_text(" ".join(args), command=args[0] if len(args) == 1 else shlex.join(args))
    line = " ".join(args[1:]).strip()
    if code == 0:
        print("The last command succeeded, so there is nothing to explain.")
        return 0
    stats.record("failed", stats.command_label(line), ensure_config())
    print(f"explain: {explain_failure(line, code, cwd=os.getcwd())}")
    cfg = ensure_config()
    if cfg.get("fix_memory_enabled", True):
        for text in fixes.suggestion(line, os.getcwd(), cfg.get("learning_denylist_patterns", [])):
            print(text)
    return 0


def _explain_text(text: str, command: str = "") -> int:
    found = explain_error_text(text)
    if not found and command and looks_like_command(command):
        lines = explain_command(command)
        print("\n".join(lines) if lines else "explain: The quotes in that command do not match up.")
        return 0 if lines else 1
    if not found:
        print("explain: Not an error smartsh knows. Try the line that starts with 'error' or names the problem.")
        return 1
    meaning, fix = found
    print(f"explain: {meaning}")
    print(f"try:     {fix}")
    return 0
