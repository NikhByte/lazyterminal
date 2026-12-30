"""Undo for `rm` in the smartsh shell: files are moved to a trash folder, and `undo` moves them back.

The same folder and list serve `mv` and `cp`, see moves.py.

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
from .storage import DATA_DIR, number, read_json, update_json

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


def plain_words(line: str) -> list[str] | None:
    """The words of a line that needs no shell to be understood, or None."""
    if _SHELL_SYNTAX.search(line) or (_quoted(line) and re.search(r"[*?\[~]", line)):
        return None  # also when a quoted * cannot be told from a real one
    try:
        return shlex.split(line)
    except ValueError:
        return None


def _quoted(line: str) -> bool:
    return re.search(r"['\"\\]", line) is not None


def expand(word: str, line: str) -> list[str]:
    """The files that a word of the line stands for."""
    return [word] if _quoted(line) else sorted(glob.glob(os.path.expanduser(word))) or [os.path.expanduser(word)]


def parse_rm(line: str) -> Removal | None:
    """The files a plain `rm` line names, or None when the real rm has to do it."""
    words = plain_words(line)
    if not words or len(words) < 2 or words[0] != "rm":
        return None

    flags, paths, only_paths = set(), [], False
    for word in words[1:]:
        if only_paths or not word.startswith("-") or word == "-":
            paths += expand(word, line)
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


def index_path() -> Path:
    return TRASH_DIR / "index.json"


def batches(data: dict) -> list[dict]:
    stored = data.get("batches")
    return [b for b in stored if _is_whole(b)] if isinstance(stored, list) else []


def _is_whole(batch: object) -> bool:
    """False for an entry of a damaged list, that nothing can be done with."""
    if not isinstance(batch, dict) or not batch.get("id") or not isinstance(batch.get("items"), list) or not batch["items"]:
        return False
    needed = ("source", "target") if batch.get("kind") in ("mv", "cp") else ("from", "name")
    return all(isinstance(item, dict) and all(isinstance(item.get(key), str) for key in needed) for item in batch["items"])


def move_to_trash(paths: list[str], undone: bool = False) -> tuple[list[str], list[str]]:
    """Returns the paths that were moved and those that could not be. `undone`: undo put it there, and passes it by."""
    batch_id = str(time.time_ns())
    folder = TRASH_DIR / batch_id
    items = [{"from": os.path.abspath(path), "name": str(n)} for n, path in enumerate(paths)]
    batch = {"id": batch_id, "when": time.time(), "kind": "undone" if undone else "rm", "items": items}
    try:
        TRASH_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(TRASH_DIR, 0o700)
        folder.mkdir()
    except OSError:
        return [], paths
    # written before anything moves, so a crash halfway never loses track of a file
    if not update_json(index_path(), lambda data: data.update(batches=[*batches(data), batch])):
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
        changed = [{**b, "items": items} if b.get("id") == batch_id else b for b in batches(data)]
        data["batches"] = [b for b in changed if b["items"]]

    update_json(index_path(), change)


def free_name(path: str) -> str:
    if not os.path.lexists(path):
        return path
    root, ext = os.path.splitext(path)
    n = 1
    while os.path.lexists(f"{root} (restored{'' if n == 1 else f' {n}'}){ext}"):
        n += 1
    return f"{root} (restored{'' if n == 1 else f' {n}'}){ext}"


def undo() -> int:
    """Take back the last rm, mv or cp. A file that is there again is never overwritten."""
    known = [b for b in batches(read_json(index_path())) if b.get("kind") != "undone"]
    if not known:
        print("Nothing to undo. It covers plain rm, mv and cp lines in the smartsh shell.")
        return 1
    batch, left = known[-1], []
    if batch.get("kind") in {"mv", "cp"}:
        from . import moves

        left = moves.undo(batch)
        _replace(str(batch["id"]), left)
        if not left:
            shutil.rmtree(TRASH_DIR / str(batch["id"]), ignore_errors=True)
        return 1 if left else 0
    folder = TRASH_DIR / str(batch["id"])
    for item in batch["items"]:
        stored = folder / item["name"]
        if not os.path.lexists(stored):
            print(f"undo: {item['from']} is no longer in the trash", file=sys.stderr)
            continue
        target = free_name(item["from"])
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
    old = [b for b in batches(read_json(index_path())) if 0 < number(b.get("when")) < limit]
    for batch in old:
        shutil.rmtree(TRASH_DIR / str(batch["id"]), ignore_errors=True)
        _replace(str(batch["id"]), [])


def trash_main(args: list[str]) -> int:
    known = batches(read_json(index_path()))
    if args == ["empty"]:
        count = sum(len(b["items"]) for b in known)
        for batch in known:
            shutil.rmtree(TRASH_DIR / str(batch["id"]), ignore_errors=True)
            _replace(str(batch["id"]), [])
        print(f"Deleted {count} item{'' if count == 1 else 's'} for good.")
        return 0
    if args:
        print("usage: smartsh trash [empty]", file=sys.stderr)
        return 2
    if not known:
        print("The trash is empty.")
    for batch in reversed(known[-20:]):
        when = time.strftime("%d %b %H:%M", time.localtime(number(batch.get("when"))))
        kind = batch.get("kind", "rm")
        names = [item["from"] if "from" in item else f"{item['source']} -> {item['target']}" for item in batch["items"]]
        print(f"  {when}  {kind:<6}  {', '.join(names[:3])}{f' and {len(names) - 3} more' if len(names) > 3 else ''}")
    if known:
        print("undo takes back the first rm, mv or cp listed. smartsh trash empty deletes them all for good.")
    return 0
