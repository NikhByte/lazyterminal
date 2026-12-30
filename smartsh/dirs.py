"""Folder jump: `j api` goes to the folder you use most whose path matches "api".

Folders you visit are counted in ~/.local/share/smartsh/dirs.json, on this machine only.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from .storage import DATA_DIR, number, read_json, update_json

DIRS_PATH = DATA_DIR / "dirs.json"
MAX_FOLDERS = 500
DAY = 86400.0


def current_folder() -> str:
    """Also when the folder was deleted: then the path it had."""
    try:
        return os.getcwd()
    except OSError:
        return os.environ.get("PWD") or "/"


def _score(entry: dict, now: float) -> float:
    """Often and lately both count: a visit is worth less as it gets older."""
    age_days = max(now - number(entry.get("last")), 0.0) / DAY
    weight = 4.0 if age_days < 1 else 2.0 if age_days < 7 else 1.0 if age_days < 30 else 0.25
    return number(entry.get("count")) * weight


def _entries(data: dict) -> dict[str, dict]:
    folders = data.get("folders")
    return {p: e for p, e in folders.items() if isinstance(e, dict)} if isinstance(folders, dict) else {}


def add_folder(folder: str, path: Path | None = None) -> None:
    folder = os.path.abspath(folder)
    if folder in {"/", str(Path.home())} or not os.path.isdir(folder):
        return

    def change(data: dict) -> None:
        folders, now = _entries(data), time.time()
        entry = folders.setdefault(folder, {"count": 0, "last": now})
        entry["count"], entry["last"] = int(number(entry.get("count"))) + 1, now
        if len(folders) > MAX_FOLDERS:
            keep = sorted(folders, key=lambda p: -_score(folders[p], now))[:MAX_FOLDERS]
            folders = {p: folders[p] for p in keep}
        data["folders"] = folders

    update_json(path or DIRS_PATH, change)


def _matches(folder: str, words: list[str]) -> int:
    """0: no match. 2: the last word is in the folder's own name. 1: only higher up the path."""
    lowered, start = folder.lower(), 0
    for word in words:  # every word, in order
        at = lowered.find(word.lower(), start)
        if at < 0:
            return 0
        start = at + len(word)
    return 2 if words[-1].lower() in os.path.basename(lowered) else 1


def ranked_folders(path: Path | None = None) -> list[tuple[str, dict]]:
    now, entries = time.time(), _entries(read_json(path or DIRS_PATH))
    return sorted(entries.items(), key=lambda item: -_score(item[1], now))


def find_folder(words: list[str], cwd: str | None = None, path: Path | None = None) -> str | None:
    """The best folder for the words, skipping the current one and folders that are gone."""
    words = [w for w in words if w]
    if not words:
        return None
    if len(words) == 1 and os.path.isdir(os.path.expanduser(words[0])):
        return os.path.abspath(os.path.expanduser(words[0]))
    best: tuple[int, str] | None = None
    for folder, _ in ranked_folders(path):  # best score first, so the first of each quality wins
        quality = _matches(folder, words)
        if quality and folder != cwd and (best is None or quality > best[0]) and os.path.isdir(folder):
            best = (quality, folder)
    return best[1] if best else None


def dirs_main(args: list[str]) -> int:
    from .config import ensure_config

    action, rest = (args[0], [a for a in args[1:] if a != "--"]) if args else ("list", [])
    if action == "add" and rest:
        if ensure_config().get("folder_jump_enabled", True):
            add_folder(rest[0])
        return 0
    if action == "find":
        found = find_folder(rest, cwd=current_folder())
        if found:
            print(found)
            return 0
        message = f"no visited folder matches '{' '.join(rest)}'" if rest else "say part of a folder's name: j api"
        print(f"j: {message}", file=sys.stderr)
        return 1
    if action == "reset":
        update_json(DIRS_PATH, lambda data: data.clear())
        print("Forgot all visited folders.")
        return 0
    if action == "list":
        folders = [(p, e) for p, e in ranked_folders() if os.path.isdir(p)][:20]
        if not folders:
            print("No folders yet. They are counted as you cd around.")
        for folder, entry in folders:
            print(f"  {int(number(entry.get('count'))):>4}x  {folder}")
        return 0
    print("usage: smartsh dirs [list | find WORDS | add FOLDER | reset]", file=sys.stderr)
    return 2
