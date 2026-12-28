"""Undo for `mv` and `cp` in the smartsh shell.

The command itself runs as typed. Before it, a file that it would overwrite is kept in the trash folder;
after it, what went where is written down there, and `undo` puts it back. Only plain lines are covered.
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import trash
from .storage import update_json

COPY_LIMIT = 200_000_000  # bytes: a bigger file that would be overwritten is not worth copying first
MAX_LOOK = 20_000  # files in a copied folder
_FLAGS = {"mv": set("fv"), "cp": set("rRafvp")}


@dataclass
class Pair:
    source: str
    target: str
    backup: str = ""  # name in the batch folder of what stood there before


@dataclass
class Change:
    kind: str  # "mv" or "cp"
    pairs: list[Pair]
    folder: Path = field(default_factory=Path)


def parse(line: str) -> Change | None:
    """What a plain `mv` or `cp` line will do, or None when it cannot be told for sure."""
    words = trash.plain_words(line)
    if not words or words[0] not in _FLAGS:
        return None
    kind, flags, paths, only_paths = words[0], set(), [], False
    for word in words[1:]:
        if only_paths or not word.startswith("-") or word == "-":
            paths += trash.expand(word, line)
        elif word == "--":
            only_paths = True
        elif not word.startswith("--") and set(word[1:]) <= _FLAGS[kind]:
            flags |= set(word[1:])
        else:
            return None  # -n, -i, -t, -u ... change what happens
    if len(paths) < 2:
        return None
    *sources, last = paths
    into = os.path.isdir(last)
    if (len(sources) > 1 or last.endswith("/")) and not into:
        return None
    pairs = []
    for source in sources:
        if source.endswith("/") and (kind == "cp" or os.path.islink(source.rstrip("/"))):
            return None  # `cp -r dir/ x` copies the folder on Linux, and what is in it on macOS
        source = source.rstrip("/")
        if os.path.basename(source) in {"", ".", ".."} or not os.path.lexists(source):
            return None
        folder = os.path.isdir(source) and not os.path.islink(source)
        if kind == "cp" and folder and not flags & set("rRa"):
            return None
        target = os.path.join(last, os.path.basename(source)) if into else last
        if os.path.lexists(target):
            if folder or not os.path.isfile(target) or os.path.samefile(source, target) or (kind == "cp" and os.path.islink(target)):
                return None  # merges folders, or writes through a link
        elif not os.path.isdir(os.path.dirname(os.path.abspath(target))):
            return None
        pairs.append(Pair(os.path.abspath(source), os.path.abspath(target)))
    return Change(kind, pairs) if len({p.target for p in pairs}) == len(pairs) else None


def begin(line: str) -> Change | None:
    """Keep what the line would overwrite. None: undo will not cover it, and nothing was touched."""
    try:
        change = parse(line)
        if not change:
            return None
        trash.TRASH_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(trash.TRASH_DIR, 0o700)
        change.folder = trash.TRASH_DIR / str(time.time_ns())
        change.folder.mkdir()
    except OSError:
        return None
    try:
        for n, pair in enumerate(change.pairs):
            if os.path.lexists(pair.target):
                if os.path.getsize(pair.target) > COPY_LIMIT:
                    raise OSError("too big")
                shutil.copy2(pair.target, change.folder / str(n), follow_symlinks=False)
                pair.backup = str(n)
    except OSError:
        shutil.rmtree(change.folder, ignore_errors=True)
        return None
    return change


def _look(path: str) -> list | None:
    """Enough to see later whether a copy was changed since."""
    try:
        if not os.path.isdir(path) or os.path.islink(path):
            info = os.lstat(path)
            return [info.st_size, info.st_mtime_ns]
        count = size = newest = 0
        for root, folders, files in os.walk(path):
            for name in (*folders, *files):
                info = os.lstat(os.path.join(root, name))
                count, newest = count + 1, max(newest, info.st_mtime_ns)
                size += info.st_size if name in files else 0
                if count > MAX_LOOK:
                    return None
        return [count, size, newest]
    except OSError:
        return None


def finish(change: Change) -> int:
    """Write down what was done, also after a command that failed halfway. Returns how many files were replaced."""
    done = []
    for pair in change.pairs:
        there = os.path.lexists(pair.target)
        if change.kind == "mv":
            happened = there and not os.path.lexists(pair.source)
        else:  # a copy that broke off is still something to undo
            happened = there and (not pair.backup or _look(pair.target) != _look(str(change.folder / pair.backup)))
        if happened:
            done.append({"source": pair.source, "target": pair.target, "backup": pair.backup, "look": _look(pair.target)})
    if not done:
        shutil.rmtree(change.folder, ignore_errors=True)
        return 0
    batch = {"id": change.folder.name, "when": time.time(), "kind": change.kind, "items": done}
    if not update_json(trash.index_path(), lambda data: data.update(batches=[*trash.batches(data), batch])):
        shutil.rmtree(change.folder, ignore_errors=True)
        return 0
    return sum(bool(item["backup"]) for item in done)


def undo(batch: dict) -> list[dict]:
    """Put it back, the last one first. Returns the items that could not be."""
    folder, left = trash.TRASH_DIR / str(batch["id"]), []
    for item in reversed(batch["items"]):
        source, target, backup = item["source"], item["target"], item.get("backup")
        try:
            if not os.path.lexists(target):
                print(f"undo: {target} is not there any more")
            elif batch["kind"] == "mv":
                back = trash.free_name(source)
                os.makedirs(os.path.dirname(back), exist_ok=True)
                shutil.move(target, back)
                print(f"Moved back to {back}")
            elif item.get("look") is None or _look(target) != item["look"]:
                print(f"undo: {target} was changed since, so it stays")
                if backup:
                    beside = trash.free_name(target)
                    shutil.move(str(folder / backup), beside)
                    print(f"What it replaced is now {beside}")
                continue
            else:
                moved, _ = trash.move_to_trash([target], undone=True)
                if not moved:
                    raise OSError(0, "the copy is on another disk")
                print(f"Removed the copy {target}")
            if backup and not os.path.lexists(target):
                shutil.move(str(folder / backup), target)
                print(f"Restored {target}")
        except OSError as exc:
            left.append(item)
            print(f"undo: could not put back {target}: {exc.strerror}")
    return left[::-1]
