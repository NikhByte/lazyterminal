"""Autocorrect helpers for smartsh command inputs."""

from __future__ import annotations

import difflib
from shutil import which
from typing import Iterable

from .defaults import SHELL_WORDS
from .packages import known_program
from .subcommands import fix_subcommand


def _is_executable(cmd: str) -> bool:
    return which(cmd) is not None


def suggest_command(first_token: str, candidates: Iterable[str], threshold: float) -> str | None:
    options = [c for c in candidates if c]
    matches = difflib.get_close_matches(first_token, options, n=1, cutoff=threshold)
    return matches[0] if matches else None


def _fix_first_word(
    stripped: str, typo_map: dict, command_cache: Iterable[str], threshold: float
) -> tuple[str, str | None]:
    head = stripped.split(None, 1)[0]
    rest = stripped[len(head):]  # exactly as typed, so quotes and spacing survive

    mapped = typo_map.get(head)
    if mapped:
        return f"{mapped}{rest}", f"mapped '{head}' -> '{mapped}'"

    # a real program that is just not installed is not a typo: `rg` must not become `rev`
    if head in SHELL_WORDS or _is_executable(head) or known_program(head):
        return stripped, None

    suggestion = suggest_command(head, command_cache, threshold)
    if suggestion and suggestion != head:
        return f"{suggestion}{rest}", f"fuzzy '{head}' -> '{suggestion}'"
    return stripped, None


def is_guess(reason: str | None) -> bool:
    """True when the command name was only matched by similarity, so it may be a different program."""
    return bool(reason) and reason.startswith("fuzzy ")


def maybe_autocorrect(
    line: str, typo_map: dict, command_cache: Iterable[str], threshold: float
) -> tuple[str, str | None]:
    """Fix a typo in the command, then in its subcommand. Returns the line and why it changed."""
    stripped = line.strip()
    if not stripped:
        return line, None
    fixed, reason = _fix_first_word(stripped, typo_map, command_cache, threshold)
    fixed, sub_reason = fix_subcommand(fixed)
    reasons = [r for r in (reason, sub_reason) if r]
    if not reasons:
        return line, None
    return fixed, ", ".join(reasons)
