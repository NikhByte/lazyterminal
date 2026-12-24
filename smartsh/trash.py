"""Undo for `rm` in the smartsh shell: files are moved to a trash folder, and `undo` moves them back.

Only a plain `rm` line is handled here. Anything with pipes, variables, sudo or unusual options goes to
the real rm. A file on another disk cannot simply be moved, so the shell asks before deleting it for good.
"""

from __future__ import annotations

import glob
import os
import re
import shlex
import shutil
import sys
import time
from pathlib import Path
from typing import NamedTuple

from .safety import split_commands, strip_prefixes
from .storage import DATA_DIR, read_json, update_json

TRASH_DIR = DATA_DIR / "trash"
DAY = 86400.0
_SHELL_SYNTAX = re.compile(r"[;&|<>$`(){}#!\n]")
_LONG = {"--recursive": "r", "--force": "f", "--verbose": "v"}


class Removal(NamedTuple):
    paths: list[str]
    recursive: bool
    force: bool


def uses_rm(line: str) -> bool:
    commands = [strip_prefixes(words)[0] for words in split_commands(line)]
    return any(words and words[0].rsplit("/", 1)[-1] == "rm" for words in commands)


def parse_rm(line: str) -> Removal | None:
    """The files a plain `rm` line names, or None when the real rm has to do it."""
    if _SHELL_SYNTAX.search(line):
        return None
    try:
        words = shlex.split(line)
    except ValueError:
        return None
    if len(words) < 2 or words[0] != "rm":
        return None
    quoted = re.search(r"['\"\\]", line) is not None
    if quoted and re.search(r"[*?\[~]", line):
        return None  # cannot tell a quoted * from a real one any more

    flags, paths, only_paths = set(), [], False
    for word in words[1:]:
        if only_paths or not word.startswith("-") or word == "-":
            paths += (sorted(glob.glob(os.path.expanduser(word))) or [word]) if not quoted else [word]
        elif word == "--":
            only_paths = True
        elif word in _LONG:
            flags.add(_LONG[word])
        elif not word.startswith("--") and set(word[1:]) <= set("rRfv"):
            flags |= set(word[1:].lower())
        else:
            return None
    trash = os.path.realpath(TRASH_DIR)
    for path in paths:
        if os.path.basename(path.rstrip("/")) in {"", ".", ".."} or (path.endswith("/") and os.path.islink(path[:-1])):
            return None  # rm has its own rules for these
        real = os.path.join(os.path.realpath(os.path.dirname(path.rstrip("/")) or "."), os.path.basename(path.rstrip("/")))
        if real == trash or real.startswith(trash + os.sep):
            return None
    return Removal(list(dict.fromkeys(p.rstrip("/") for p in paths)), "r" in flags, "f" in flags) if paths else None


def _index() -> Path:
    return TRASH_DIR / "index.json"


def _batches(data: dict) -> list[dict]:
    batches = data.get("batches")
    return [b for b in batches if isinstance(b, dict) and b.get("items")] if isinstance(batches, list) else []


def move_to_trash(paths: list[str]) -> tuple[list[str], list[str]]:
    """Returns the paths that were moved and those that could not be."""
    batch_id = str(time.time_ns())
    folder = TRASH_DIR / batch_id
    items = [{"from": os.path.abspath(path), "name": str(n)} for n, path in enumerate(paths)]
    batch = {"id": batch_id, "when": time.time(), "items": items}
    try:
        TRASH_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(TRASH_DIR, 0o700)
        folder.mkdir()
    except OSError:
        return [], paths
    # written before anything moves, so a crash halfway never loses track of a file
    if not update_json(_index(), lambda data: data.update(batches=[*_batches(data), batch])):
        folder.rmdir()
        return [], paths
    moved, failed = [], []
    for path, item in zip(paths, items):
        try:
            os.rename(path, folder / item["name"])
            moved.append(path)
        except OSError:
            failed.append(path)
    if failed:
        gone = {os.path.abspath(p) for p in failed}
        kept = [item for item in items if item["from"] not in gone]
        _replace(batch_id, kept)
        if not kept:
            folder.rmdir()
    return moved, failed


def _replace(batch_id: str, items: list[dict]) -> None:
    def change(data: dict) -> None:
        batches = [{**b, "items": items} if b.get("id") == batch_id else b for b in _batches(data)]
        data["batches"] = [b for b in batches if b["items"]]

    update_json(_index(), change)


def _free_name(path: str) -> str:
    if not os.path.lexists(path):
        return path
    root, ext = os.path.splitext(path)
    n = 1
    while os.path.lexists(f"{root} (restored{'' if n == 1 else f' {n}'}){ext}"):
        n += 1
    return f"{root} (restored{'' if n == 1 else f' {n}'}){ext}"


def undo() -> int:
    """Move the files of the last rm back. A file that is there again is never overwritten."""
    batches = _batches(read_json(_index()))
    if not batches:
        print("Nothing to undo. It covers files deleted with rm in the smartsh shell.")
        return 1
    batch, left = batches[-1], []
    folder = TRASH_DIR / str(batch["id"])
    for item in batch["items"]:
        stored = folder / item["name"]
        if not os.path.lexists(stored):
            print(f"undo: {item['from']} is no longer in the trash", file=sys.stderr)
            continue
        target = _free_name(item["from"])
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.rename(stored, target)
            print(f"Restored {target}")
        except OSError as exc:
            left.append(item)
            print(f"undo: could not restore {item['from']}: {exc.strerror}", file=sys.stderr)
    _replace(str(batch["id"]), left)
    if not left:
        shutil.rmtree(folder, ignore_errors=True)
    return 1 if left else 0


def purge(days: float) -> None:
    """Really delete what has been in the trash for longer than `days`. 0 keeps everything."""
    if days <= 0:
        return
    limit = time.time() - days * DAY
    old = [b for b in _batches(read_json(_index())) if float(b.get("when", 0)) < limit]
    for batch in old:
        shutil.rmtree(TRASH_DIR / str(batch["id"]), ignore_errors=True)
        _replace(str(batch["id"]), [])


def trash_main(args: list[str]) -> int:
    batches = _batches(read_json(_index()))
    if args == ["empty"]:
        count = sum(len(b["items"]) for b in batches)
        for batch in batches:
            shutil.rmtree(TRASH_DIR / str(batch["id"]), ignore_errors=True)
            _replace(str(batch["id"]), [])
        print(f"Deleted {count} item{'' if count == 1 else 's'} for good.")
        return 0
    if args:
        print("usage: smartsh trash [empty]", file=sys.stderr)
        return 2
    if not batches:
        print("The trash is empty.")
    for batch in reversed(batches[-20:]):
        when = time.strftime("%d %b %H:%M", time.localtime(float(batch.get("when", 0))))
        names = [item["from"] for item in batch["items"]]
        print(f"  {when}  {', '.join(names[:3])}{f' and {len(names) - 3} more' if len(names) > 3 else ''}")
    if batches:
        print("undo brings back the first one listed. smartsh trash empty deletes them all for good.")
    return 0
