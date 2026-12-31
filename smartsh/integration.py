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
from .dirs import current_folder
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
# Typo fixing needs bash 4 or newer (macOS ships bash 3.2, where only `why`, `how` and `j` work).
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

# Help after an error in your normal terminal, unless terminal_help_enabled is off. Each shell keeps
# the failed commands and what worked since then in variables. smartsh is only started, in the background, when
# a failed command is run again after something else. The commands go through a pipe, so other users cannot
# see them in the list of running programs.
_RAN = r'''# Fix memory: remembers what made a failed command work again.
__smartsh_answer() {  # for these, code 1 is an answer ("nothing found"), not a failure
  case "$1" in *[\;\&\|]*) return 1 ;; esac
  case "${1%% *}" in grep|egrep|fgrep|rg|diff|cmp|test|\[|\[\[|false|pgrep) return 0 ;; esac
  return 1
}
__smartsh_ran() {  # exit code, folder it was typed in, command
  local code="$1" dir="$2" line="$3" n="${#__smartsh_failed[@]}" i=0 k from
  local -a failed froms ats between
  failed=() froms=() ats=()
  while [ "$i" -lt "$n" ]; do
    if [ "${__smartsh_failed[@]:$i:1}" = "$dir|$line" ]; then
      between=() k="${__smartsh_from[@]:$i:1}"
      if [ "$((SECONDS - ${__smartsh_at[@]:$i:1}))" -lt 3600 ]; then
        between=("${__smartsh_worked[@]:$k}")
      fi
      if [ "${#between[@]}" -gt 0 ]; then
        (printf '%s\0' "$code" "$dir" "$line" "${between[@]}" | command smartsh fixes learn >/dev/null 2>&1 &)
      fi
    else
      failed+=("${__smartsh_failed[@]:$i:1}") froms+=("${__smartsh_from[@]:$i:1}") ats+=("${__smartsh_at[@]:$i:1}")
    fi
    i=$((i + 1))
  done
  if [ "$code" -ne 0 ] && [ "$code" -ne 130 ]; then
    failed+=("$dir|$line") froms+=("${#__smartsh_worked[@]}") ats+=("$SECONDS")
  elif [ "$code" -eq 0 ] && [ "${#failed[@]}" -gt 0 ]; then
    __smartsh_worked+=("$dir|$line")
  fi
  if [ "${#failed[@]}" -eq 0 ] || [ "${#__smartsh_worked[@]}" -gt 200 ] || [ "${#failed[@]}" -gt 20 ]; then
    failed=() froms=() ats=() __smartsh_worked=()
  fi
  __smartsh_failed=("${failed[@]}") __smartsh_from=("${froms[@]}") __smartsh_at=("${ats[@]}")
}
__smartsh_failed=() __smartsh_from=() __smartsh_at=() __smartsh_worked=()
'''

# What `smartsh after` prints is kept in __smartsh_fix until the next command. The right arrow is only taken while
# a fix waits and the line is empty; the rest of the time it is bound to whatever it was before.
BASH_FIXES = _RAN + r'''__smartsh_take() {  # the right arrow, while a fix waits
  if [ -z "$READLINE_LINE" ]; then
    READLINE_LINE=$__smartsh_fix READLINE_POINT=${#__smartsh_fix}
  elif [ "$READLINE_POINT" -lt "${#READLINE_LINE}" ]; then
    READLINE_POINT=$((READLINE_POINT + 1))
  fi
}
__smartsh_key() {  # on: the right arrow takes the fix; off: it is as before
  local key
  [ "${__smartsh_keys:-off}" = "$1" ] && return
  __smartsh_keys=$1
  for key in '\e[C' '\eOC'; do
    if [ "$1" = on ]; then bind -x "\"$key\": __smartsh_take"; else bind -r "$key"; bind "\"$key\": forward-char"; fi 2>/dev/null
  done
  if [ "$1" = off ] && [ -n "$__smartsh_bound" ]; then bind "$__smartsh_bound" 2>/dev/null; fi
  if [ "$1" = off ] && [ -n "$__smartsh_bound_o" ]; then bind "$__smartsh_bound_o" 2>/dev/null; fi
}
__smartsh_after() {
  local code=$? last line dir="${__smartsh_dir:-$PWD}" ran="${__smartsh_enter:-}" new=
  last="$(HISTTIMEFORMAT= builtin history 1)"
  __smartsh_enter= __smartsh_fix=
  if [ -n "${__smartsh_last+x}" ] && [ "$last" != "$__smartsh_last" ]; then new=1; fi
  line="${last#"${last%%[0-9]*}"}" line="${line#*[ *] }"
  [ -n "$new" ] && __smartsh_ran "$code" "$dir" "$line"
  # the same command again is not always added to the history; then it is the same line only if it failed the same way
  if [ -n "$new" ] || { [ -n "$ran" ] && [ -n "${__smartsh_last+x}" ] && [ "$code" = "${__smartsh_code:-}" ]; }; then
    case $code in
      0|129|13[0-68]|14[0-9]) ;;  # it worked, or a signal such as Ctrl+C or Ctrl+Z
      1) __smartsh_answer "$line" || __smartsh_help "$code" "$dir" "$line" ;;
      *) __smartsh_help "$code" "$dir" "$line" ;;
    esac
  fi
  if [ "${BASH_VERSINFO[0]:-0}" -ge 4 ]; then
    if [ -n "$__smartsh_fix" ]; then __smartsh_key on; else __smartsh_key off; fi
  fi
  __smartsh_last=$last __smartsh_dir=$PWD __smartsh_code=$code
  return $code
}
__smartsh_help() {
  local key=
  [ "${BASH_VERSINFO[0]:-0}" -ge 4 ] && key='→ takes it'
  __smartsh_fix="$(printf '%s\0%s' "$2" "$3" | command smartsh after "$1" "$key")"
}
__smartsh_bound="$(bind -p 2>/dev/null | command grep -m1 '^"\\e\[C":')"
__smartsh_bound_o="$(bind -p 2>/dev/null | command grep -m1 '^"\\eOC":')"
__smartsh_none=
# in front: what a terminal put there may end in a backslash, which would spoil the $ after it
case "${PS0:-}" in
  *__smartsh_enter*) ;;
  *) PS0='${__smartsh_none:$((__smartsh_enter=1, 0))}'"${PS0:-}" ;;
esac
case "${PROMPT_COMMAND:-}" in
  *__smartsh_after*) ;;
  *) PROMPT_COMMAND="__smartsh_after${PROMPT_COMMAND:+;$PROMPT_COMMAND}" ;;
esac
'''

ZSH_FIXES = _RAN + r'''__smartsh_before() { __smartsh_line=$1 __smartsh_dir=$PWD }
__smartsh_after() {
  local code=$?
  emulate -L zsh
  __smartsh_fix=
  # a line that starts with a space is meant to be forgotten
  if [[ -n ${__smartsh_line:-} && $__smartsh_line != ' '* ]]; then
    __smartsh_ran $code "$__smartsh_dir" "$__smartsh_line"
    if (( code != 0 && (code < 129 || code == 137 || code == 139) )) && ! { (( code == 1 )) && __smartsh_answer "$__smartsh_line" }; then
      __smartsh_fix="$(printf '%s\0%s' "$__smartsh_dir" "$__smartsh_line" | command smartsh after $code '→ takes it')"
    fi
  fi
  __smartsh_line=
  return $code
}
__smartsh_show() {  # the fix in grey on the empty line
  [[ -n ${__smartsh_fix:-} && -z $BUFFER && ${CONTEXT:-start} == start ]] || return 0
  POSTDISPLAY=$__smartsh_fix
  __smartsh_grey="0 ${#__smartsh_fix} fg=$(( ${terminfo[colors]:-8} >= 256 ? 245 : 8 ))"
  region_highlight+=("$__smartsh_grey")
}
__smartsh_typed() {
  [[ -n ${__smartsh_grey:-} && -n $BUFFER ]] || return 0
  [[ $POSTDISPLAY == "$__smartsh_fix" ]] && POSTDISPLAY=
  region_highlight=("${(@)region_highlight:#$__smartsh_grey}")
  __smartsh_grey=
}
__smartsh_take() {
  if [[ -n ${__smartsh_fix:-} && -z $BUFFER ]]; then
    BUFFER=$__smartsh_fix CURSOR=${#__smartsh_fix}
    __smartsh_typed
  else
    zle ${__smartsh_right:-forward-char}
  fi
}
__smartsh_bind() {  # at the first prompt, when the other plugins have set their keys
  add-zsh-hook -d precmd __smartsh_bind
  local key
  for key in '^[[C' '^[OC'; do
    __smartsh_right=${"$(bindkey $key)"##* }
    [[ $__smartsh_right == (undefined-key|__smartsh_take) ]] && __smartsh_right=forward-char
    bindkey $key __smartsh_take
  done
}
if [[ -o zle ]]; then
  zle -N __smartsh_take
  autoload -Uz add-zle-hook-widget && add-zle-hook-widget line-init __smartsh_show && add-zle-hook-widget line-pre-redraw __smartsh_typed
fi
autoload -Uz add-zsh-hook && add-zsh-hook preexec __smartsh_before && add-zsh-hook precmd __smartsh_after && add-zsh-hook precmd __smartsh_bind
'''

FISH_FIXES = r'''# Fix memory: remembers what made a failed command work again.
set -g __smartsh_failed
set -g __smartsh_from
set -g __smartsh_at
set -g __smartsh_worked
function __smartsh_before --on-event fish_preexec
  set -g __smartsh_dir $PWD
end
function __smartsh_after --on-event fish_postexec
  set -l code $status
  __smartsh_key off
  # nothing to do for most commands, and a line that starts with a space is meant to be forgotten
  test $code -eq 0 -a (count $__smartsh_failed) -eq 0; and return
  string match -q -- ' *' "$argv[1]"; and return
  set -l key "$__smartsh_dir|$argv[1]"
  set -l now (date +%s)
  if set -l i (contains -i -- "$key" $__smartsh_failed)
    set -l first (math $__smartsh_from[$i] + 1)
    if test $first -le (count $__smartsh_worked) -a (math $now - $__smartsh_at[$i]) -lt 3600
      printf '%s\0' $code "$__smartsh_dir" "$argv[1]" $__smartsh_worked[$first..-1] | command smartsh fixes learn >/dev/null 2>&1 &
      disown 2>/dev/null
    end
    set -e __smartsh_failed[$i]
    set -e __smartsh_from[$i]
    set -e __smartsh_at[$i]
  end
  if test $code -ne 0 -a $code -ne 130
    set -a __smartsh_failed "$key"
    set -a __smartsh_from (count $__smartsh_worked)
    set -a __smartsh_at $now
  else if test $code -eq 0 -a (count $__smartsh_failed) -gt 0
    set -a __smartsh_worked "$key"
  end
  if test (count $__smartsh_failed) -eq 0 -o (count $__smartsh_failed) -gt 20 -o (count $__smartsh_worked) -gt 200
    set -g __smartsh_failed
    set -g __smartsh_from
    set -g __smartsh_at
    set -g __smartsh_worked
  end
  # for these, code 1 is an answer ("nothing found"), not a failure
  if test $code -eq 1; and string match -qr '^([ef]?grep|rg|diff|cmp|test|\\[|false|pgrep)( [^;&|]*)?$' -- "$argv[1]"
    return
  end
  if test $code -ne 0; and test $code -lt 129 -o $code -eq 137 -o $code -eq 139
    set -g __smartsh_fix (printf '%s\0%s' "$__smartsh_dir" "$argv[1]" | command smartsh after $code '→ takes it')
    test -n "$__smartsh_fix"; and __smartsh_key on
  end
end
function __smartsh_take  # the right arrow, while a fix waits
  if test -z (commandline | string collect)
    commandline -r -- $__smartsh_fix
  else
    commandline -f forward-char
  end
end
function __smartsh_key  # on: the right arrow takes the fix; off: it is as before
  test "$__smartsh_keys" = $argv[1]; and return
  set -g __smartsh_keys $argv[1]
  for mode in default insert
    if test $argv[1] = on
      set -g __smartsh_bound_$mode (bind --user -M $mode \e\[C 2>/dev/null | string collect)
      bind -M $mode \e\[C __smartsh_take 2>/dev/null
    else
      bind -e -M $mode \e\[C 2>/dev/null
      set -l before __smartsh_bound_$mode
      test -n "$$before"; and eval $$before
    end
  end
end
set -g __smartsh_keys off
'''
SNIPPETS = {
    "bash": (BASH_SNIPPET, BASH_FIXES), "zsh": (ZSH_SNIPPET, ZSH_FIXES), "fish": (FISH_SNIPPET, FISH_FIXES),
}


def detect_shell() -> str:
    name = Path(os.environ.get("SHELL", "")).name
    if name == "zsh":
        return "zsh"
    if name == "fish":
        return "fish"
    return "bash"


def init_main(args: list[str]) -> int:
    shell = args[0] if args else detect_shell()
    if shell in SNIPPETS:
        snippet, fix_memory = SNIPPETS[shell]
        print(snippet, end="")
        cfg = ensure_config()
        if cfg.get("terminal_help_enabled", True):
            print(fix_memory, end="")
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
    reason: str | None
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
    print(f"explain: {explain_failure(line, code, cwd=current_folder())}")
    cfg = ensure_config()
    if cfg.get("fix_memory_enabled", True):
        for text in fixes.suggestion(line, current_folder(), cfg.get("learning_denylist_patterns", [])):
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
