"""Tab after the first word in the smartsh shell: subcommands, files and folders."""

from __future__ import annotations

import os
import re
from typing import NamedTuple

from .defaults import COMMAND_HINTS
from .subcommands import SUBCOMMANDS

MOST = 200
_ONLY_FOLDERS = {"cd", "pushd", "rmdir"}
_SPECIAL = re.compile(r"([\s'\"\\$`&|;<>(){}\[\]*?!#])")


class Found(NamedTuple):
    text: str
    note: str = ""


def split_last(typed: str) -> tuple[list[str], str]:
    """The words of the last command on the line before the cursor, and its last word exactly as typed."""
    words: list[str] = []
    word, quote, escaped = "", "", False
    for ch in typed:
        if escaped:
            word, escaped = word + ch, False
        elif ch == "\\" and quote != "'":
            word, escaped = word + ch, True
        elif quote:
            word, quote = word + ch, "" if ch == quote else quote
        elif ch in "'\"":
            word, quote = word + ch, ch
        elif ch.isspace():
            words, word = words + ([word] if word else []), ""
        elif ch in ";|&(":
            words, word = [], ""
        else:
            word += ch
    return words, word


def _files(raw: str, only_folders: bool) -> list[Found]:
    quote = raw[0] if raw[:1] in {"'", '"'} else ""
    if quote and raw.count(quote) > 1:
        return []  # closed already, or more than plain quoting
    head, slash, base = raw[len(quote):].rpartition("/")
    before = quote + head + slash
    if quote != "'":
        head, base = (re.sub(r"\\(.)" if not quote else r"\\([\\\"$`])", r"\1", part) for part in (head, base))
    if not quote:
        head = os.path.expanduser(head)
    folder = head + slash or "."
    try:
        with os.scandir(folder) as entries:
            found = sorted((e.name, e.is_dir()) for e in entries if e.name.startswith(base) and (base[:1] == "." or e.name[0] != "."))
    except (OSError, ValueError):
        return []
    result = []
    for name, is_folder in found:
        if (only_folders and not is_folder) or not name.isprintable() or (quote == "'" and "'" in name):
            continue
        text = name if quote == "'" else re.sub(r'([\\"$`])', r"\\\1", name) if quote else _SPECIAL.sub(r"\\\1", name)
        result.append(Found(before + text + ("/" if is_folder else quote), "folder" if is_folder else ""))
    return result[:MOST]


def after_first_word(typed: str) -> tuple[list[Found], int]:
    """What the last word can become, and how many typed characters that replaces."""
    words, last = split_last(typed)
    if not words:
        return [], 0
    if words[0] == "sudo" and len(words) > 1:
        words = words[1:]
    tool = words[0]
    if len(words) == 1 and last and not last.startswith("-"):
        known = [Found(name, COMMAND_HINTS.get(f"{tool} {name}", "")) for name in sorted(SUBCOMMANDS.get(tool, ())) if name.startswith(last)]
        if known:
            return known, len(last)
    return ([] if last.startswith("-") else _files(last, tool in _ONLY_FOLDERS)), len(last)
