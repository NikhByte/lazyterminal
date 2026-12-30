"""Small JSON files under ~/.local/share/smartsh, safe with several terminals open.

`update_json` takes a lock, re-reads the file, applies a change and swaps the new file in, so two
terminals never overwrite each other's counts and a crash never leaves half a file.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Callable

try:
    import fcntl
except ImportError:  # not a POSIX system
    fcntl = None  # type: ignore[assignment]

DATA_DIR = Path.home() / ".local" / "share" / "smartsh"


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def number(value: object) -> float:
    """A number from a file that may be damaged; anything else counts as 0."""
    return value if isinstance(value, (int, float)) and math.isfinite(value) else 0


def update_json(path: Path, change: Callable[[dict], None]) -> bool:
    """Apply `change` to the file's data. Returns False when the file cannot be written."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_name(path.name + ".lock"), "w", encoding="utf-8") as lock:
            if fcntl is not None:
                fcntl.flock(lock, fcntl.LOCK_EX)
            data = read_json(path)
            change(data)
            real = path.resolve()  # a link, as in a dotfiles folder, stays a link
            fd, tmp = tempfile.mkstemp(dir=real.parent, prefix=real.name)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as out:
                    json.dump(data, out, indent=2)
                    out.write("\n")
                os.replace(tmp, real)
            except BaseException:
                os.unlink(tmp)
                raise
        return True
    except OSError:
        return False
