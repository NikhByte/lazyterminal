"""Autocorrect helpers for smartsh command inputs."""

from __future__ import annotations

import difflib
import os
import re
from shutil import which
from typing import Iterable

from .defaults import EVERYDAY, SHELL_WORDS
from .packages import known_program
from .subcommands import SUBCOMMANDS, fix_subcommand


# neighbours on a QWERTY keyboard, row by row
_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
_SBIN = os.pathsep.join(("/usr/local/sbin", "/usr/sbin", "/sbin"))


def _is_executable(cmd: str) -> bool:
    # admin tools such as fdisk may be missing from a user's PATH and still work with sudo
    return which(cmd) is not None or which(cmd, path=_SBIN) is not None


def _near_keys(a: str, b: str) -> bool:
    spots = {ch: (y, x) for y, row in enumerate(_ROWS) for x, ch in enumerate(row)}
    if a not in spots or b not in spots:
        return False
    (y1, x1), (y2, x2) = spots[a], spots[b]
    return abs(y1 - y2) <= 1 and abs(x1 - x2) <= 1


def typing_cost(typed: str, meant: str) -> float:
    """How many slips turn `meant` into `typed`. Swaps, doubled letters and neighbouring keys cost less than 1."""
    before: list[float] = []
    row = [float(j) for j in range(len(meant) + 1)]
    for i in range(1, len(typed) + 1):
        older, before, row = before, row, [float(i)]
        for j in range(1, len(meant) + 1):
            a, b = typed[i - 1], meant[j - 1]
            doubled = 0.7 if i > 1 and a == typed[i - 2] else 1.0
            missed = 0.8 if j > 1 and b == meant[j - 2] else 1.0
            change = 0.0 if a == b else 0.8 if _near_keys(a, b) else 1.0
            best = min(before[j] + doubled, row[j - 1] + missed, before[j - 1] + change)
            if i > 1 and j > 1 and a == meant[j - 2] and typed[i - 2] == b and a != b:
                best = min(best, older[j - 2] + 0.6)
            row.append(best)
    return row[-1] + (0.2 if typed[:1] != meant[:1] else 0.0)  # the first letter is rarely wrong


def suggest_command(first_token: str, candidates: Iterable[str], threshold: float) -> str | None:
    """The command that was most likely meant, or None. Everyday commands win over obscure ones."""
    word = first_token.lower()
    size = len(word)
    if size < 2:
        return None
    allowed = 0.8 if size == 2 else 1.2 if size < 6 else 2.0
    best: tuple[float, int, str] | None = None
    for name in candidates:
        if not name or " " in name or abs(len(name) - size) > 2:
            continue
        place = EVERYDAY.get(name)
        if place is None:
            # an obscure program needs a close match that starts the same: connect is not aconnect
            if size < 4 or (name[0] != word[0] and name[:2] != word[1::-1]):
                continue
            if difflib.SequenceMatcher(None, name, word).ratio() < threshold:
                continue
        cost = typing_cost(word, name)
        if place is None:
            if cost > allowed:
                continue
            cost += 0.5
        elif cost > allowed and not (size == 2 and len(name) == 3 and cost <= 1.0):
            continue
        rank = (cost, len(EVERYDAY) if place is None else place, name)
        if best is None or rank < best:
            best = rank
    return best[2] if best else None


def _split_word(word: str) -> str | None:
    """A missing space: gitstatus -> git status, ls-la -> ls -la."""
    for tool, known in SUBCOMMANDS.items():
        if word.startswith(tool) and word[len(tool):] in known and len(word) - len(tool) > 1:
            return f"{tool} {word[len(tool):]}"
    head, dash, flags = word.partition("-")
    if dash and head in EVERYDAY and flags.isalpha() and len(flags) <= 4:
        return f"{head} -{flags}"
    return None


def join_words(head: str, second: str, candidates: Iterable[str]) -> str | None:
    """A space too many: smart sh -> smartsh, gi t -> git."""
    joined = head + second
    if head in SHELL_WORDS or _is_executable(head) or not second.isalnum():
        return None
    if joined in EVERYDAY:
        return joined
    # `go fmt` without go installed is not a typo of gofmt
    return joined if len(joined) > 3 and not known_program(head) and joined in set(candidates) else None


_SHELL_SIGNS = re.compile(r"[;&|<>()$`'\"{}=*?\[\]\\!#]")


def _fix_first_word(
    stripped: str, typo_map: dict, command_cache: Iterable[str], threshold: float
) -> tuple[str, str | None]:
    head = stripped.split(None, 1)[0]
    rest = stripped[len(head):]  # exactly as typed, so quotes and spacing survive

    if _SHELL_SIGNS.search(head) and head not in typo_map:
        return stripped, None  # (cd /tmp && ls), ls&: more than a mistyped name

    second = rest.split(None, 1)[0] if rest.strip() else ""
    joined = join_words(head, second, command_cache) if second else None
    if joined:
        after = rest.lstrip()[len(second):]
        return f"{joined}{after}", f"joined '{head} {second}' -> '{joined}'"

    mapped = typo_map.get(head)
    if mapped and not _is_executable(head):  # sl is a program too, for those who installed it
        return f"{mapped}{rest}", f"mapped '{head}' -> '{mapped}'"

    # a real program that is just not installed is not a typo: `rg` must not become `rev`
    if head in SHELL_WORDS or _is_executable(head) or known_program(head):
        return stripped, None

    split = _split_word(head)
    if split:
        return f"{split}{rest}", f"split '{head}' -> '{split}'"
    suggestion = suggest_command(head, command_cache, threshold)
    if suggestion and suggestion != head:
        return f"{suggestion}{rest}", f"fuzzy '{head}' -> '{suggestion}'"
    return stripped, None


# sudo with its options, some of which take a value: sudo -E -u root apt ...
_SUDO = re.compile(r"sudo\s+(?:(?:-[CDghpRrTtUu]\s*[^\s-]\S*|--?[A-Za-z][\w-]*(?:=\S+)?|[A-Za-z_]\w*=\S*)\s+)*(?=[A-Za-z])")


def is_guess(reason: str | None) -> bool:
    """True when the command name was worked out rather than known, so it may be a different program."""
    return bool(reason) and reason.startswith(("fuzzy ", "joined ", "split "))


def maybe_autocorrect(
    line: str, typo_map: dict, command_cache: Iterable[str], threshold: float
) -> tuple[str, str | None]:
    """Fix a typo in the command, then in its subcommand. Returns the line and why it changed."""
    stripped = line.strip()
    if not stripped:
        return line, None
    sudo = _SUDO.match(stripped)  # sudo atp update: the typo is in the word after it
    before = sudo.group() if sudo else ""
    fixed, reason = _fix_first_word(stripped[len(before):], typo_map, command_cache, threshold)
    fixed = before + fixed
    fixed, sub_reason = fix_subcommand(fixed)
    reasons = [r for r in (reason, sub_reason) if r]
    if not reasons:
        return line, None
    return fixed, ", ".join(reasons)
