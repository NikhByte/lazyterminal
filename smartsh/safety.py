"""Which commands deserve a second look, and why.

`risk_reason` looks at every command on the line (split at &&, ||, ; and |), skips `sudo` and
VAR=value in front, and returns a short reason, or None when nothing on the line looks risky.
"""

from __future__ import annotations

import re
import shlex

from .defaults import DANGEROUS_PREFIXES

_SEPARATORS = re.compile(r"^[;&|()]+$")
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SUDO_WITH_VALUE = {"-u", "-g", "-h", "-p", "-C", "-T", "--user", "--group"}
# git options before the subcommand that take a value: git -C dir push --force
_GIT_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree"}


def split_commands(line: str) -> list[list[str]]:
    """The words of each command on the line; quotes are respected."""
    try:
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        words = list(lexer)
    except ValueError:  # an open quote: fall back to plain words
        words = line.split()
    commands: list[list[str]] = [[]]
    for word in words:
        if _SEPARATORS.match(word):
            commands.append([])
        else:
            commands[-1].append(word)
    return [c for c in commands if c]


def strip_prefixes(words: list[str]) -> tuple[list[str], bool]:
    """Drop VAR=value and sudo (with its options). The flag says whether sudo was there."""
    words, sudo = list(words), False
    while words:
        if _ASSIGNMENT.match(words[0]):
            words.pop(0)
        elif words[0] == "sudo":
            sudo = True
            words.pop(0)
            while words and words[0].startswith("-"):
                if words.pop(0) in _SUDO_WITH_VALUE and words:
                    words.pop(0)
        else:
            break
    return words, sudo


def _short_flags(words: list[str]) -> set[str]:
    return {ch for w in words if w.startswith("-") and not w.startswith("--") for ch in w[1:]}


def _git_reason(words: list[str]) -> str | None:
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        if rest.pop(0) in _GIT_WITH_VALUE and rest:
            rest.pop(0)
    if not rest:
        return None
    sub, args = rest[0], rest[1:]
    if sub == "push":
        if "--force" in args or "f" in _short_flags(args) or any(a.startswith("+") for a in args):
            return "a forced push can overwrite other people's commits (--force-with-lease is safer)"
    if sub == "reset" and "--hard" in args:
        return "this throws away uncommitted changes for good"
    if sub == "clean" and ("--force" in args or "f" in _short_flags(args)):
        return "this deletes untracked files for good"
    return None


def _command_reason(words: list[str]) -> str | None:
    words, sudo = strip_prefixes(words)
    if not words:
        return None
    cmd, args = words[0].rsplit("/", 1)[-1], words[1:]
    flags = _short_flags(args)

    if cmd == "rm":
        recursive = bool(flags & {"r", "R"}) or "--recursive" in args
        targets = [a for a in args if not a.startswith("-")]
        wide = {"~", "~/", ".", "./", "..", "../", "*", "./*", "$HOME", "${HOME}"}
        if recursive and any(t.startswith(("/", "~", "$HOME/", "${HOME}/")) or t in wide for t in targets):
            return "this deletes a whole folder tree"
        if sudo:
            return "deleting as root skips the usual permission checks"
    if cmd == "git":
        return _git_reason(words)
    if cmd == "chmod" and ("R" in flags or "--recursive" in args):
        if any(a.lstrip("0") == "777" or a in {"a+rwx", "ugo+rwx", "a=rwx"} for a in args):
            return "this lets every user change every file in the folder"
    if cmd == "docker" and args[:2] in (["system", "prune"], ["volume", "prune"]):
        return "this deletes unused Docker data, which can include volumes"
    if cmd == "dd" and any(a.startswith(("if=", "of=/dev/")) for a in args):
        return "dd overwrites its target without asking"

    line = " ".join([cmd, *args]).lower()
    if any(line.startswith(prefix) for prefix in DANGEROUS_PREFIXES):
        return "this can delete data or stop the machine"
    return None


def risk_reason(line: str) -> str | None:
    for words in split_commands(line):
        reason = _command_reason(words)
        if reason:
            return reason
    return None
