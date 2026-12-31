"""The prompt of the smartsh shell: joined pieces of warm glass with the folder, the git branch, the project's
language and the time. The glass goes on behind the command and fades out.

What takes time (git, the version of a language) is asked in the background and shown when it is there.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from prompt_toolkit.layout.processors import Processor, Transformation, TransformationInput
from prompt_toolkit.utils import get_cwidth

from . import look
from .project import _find_git_dir, _git_branch

Fragments = list[tuple[str, str]]
PIECES = ("#8a6540", "#67513b", "#514234", "#3e342c")  # from the left, each one a little deeper
WIDEST = 110  # columns of glass; wider only gets in the way when the window shrinks
_LANGUAGES = (  # a file of the project, the program, its name here, its icon
    ("package.json", "node", "node", "\ue718"), ("pyproject.toml", "python3", "python", "\ue73c"), ("requirements.txt", "python3", "python", "\ue73c"),
    ("setup.py", "python3", "python", "\ue73c"), ("Cargo.toml", "rustc", "rust", "\ue7a8"), ("go.mod", "go", "go", "\ue627"),
)


def has_shapes() -> bool:
    """Whether the terminal draws the round ends and small icons itself, whatever the font is."""
    return "TMUX" not in os.environ and (os.environ.get("TERM") in {"xterm-kitty", "xterm-ghostty"} or os.environ.get("TERM_PROGRAM") == "WezTerm")


def _output(argv: list[str], folder: str | None = None) -> str:
    try:
        done = subprocess.run(argv, cwd=folder, capture_output=True, text=True, errors="replace", timeout=3, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


class Facts:
    """What is known about the folder. `look_again` starts the slow questions and calls `ready` after each answer."""

    def __init__(self) -> None:
        self.changed: dict[str, int] = {}  # repository -> files that are not committed
        self.versions: dict[tuple[str, str], str] = {}  # program and folder -> its version; pyenv has one per folder
        self._asked: dict[tuple[str, str], str] = {}  # and the path of the program that was asked
        self._counting: set[str] = set()  # repositories that git is looking at right now

    def look_again(self, folder: str, ready: Callable[[], None]) -> None:
        git_dir = _find_git_dir(Path(folder))
        if git_dir and str(git_dir.parent) not in self._counting:  # in a huge repository git may still be busy
            self._counting.add(str(git_dir.parent))
            threading.Thread(target=self._count, args=(str(git_dir.parent), ready), daemon=True).start()
        language = self._language(folder)
        if language:
            path = shutil.which(language[1])
            if path and self._asked.get((language[1], folder)) != path:
                self._asked[language[1], folder] = path
                threading.Thread(target=self._ask_version, args=(language[1], folder, ready), daemon=True).start()

    def _count(self, repository: str, ready: Callable[[], None]) -> None:
        try:
            text = _output(["git", "--no-optional-locks", "status", "--porcelain"], repository)
        finally:
            self._counting.discard(repository)
        now = len(text.splitlines())
        if self.changed.get(repository) != now:
            self.changed[repository] = now
            ready()

    def _ask_version(self, program: str, folder: str, ready: Callable[[], None]) -> None:
        text = _output([program, "version"] if program == "go" else [program, "--version"], folder)
        number = next((w.lstrip("vgo") for w in text.split() if w.lstrip("vgo")[:1].isdigit()), "")
        if number:
            self.versions[program, folder] = ".".join(number.split(".")[:2])
            ready()

    @staticmethod
    def _language(folder: str) -> tuple[str, str, str, str] | None:
        here = Path(folder)
        git_dir = _find_git_dir(here)
        places = [here] if not git_dir or git_dir.parent == here else [here, git_dir.parent]
        return next((lang for place in places for lang in _LANGUAGES if (place / lang[0]).is_file()), None)

    def pieces(self, folder: str, columns: int, shapes: bool) -> list[str]:
        """The texts, as many as fit in half of the window. The folder is always there."""
        found = [look.short_folder(folder, columns)]
        git_dir = _find_git_dir(Path(folder))
        branch = _git_branch(git_dir) if git_dir else None
        if git_dir and branch:
            count = self.changed.get(str(git_dir.parent), 0)
            found.append(("\ue0a0 " if shapes else "") + look.shorten(branch, 24) + (f" +{count}" if count else ""))
        language = self._language(folder)
        version = self.versions.get((language[1], folder)) if language else None
        if language and version:
            found.append(f"{language[3] if shapes else language[2]} {version}")
        found.append(time.strftime("%H:%M"))
        while len(found) > 1 and sum(get_cwidth(t) + 3 for t in found) > columns // 2:
            found.pop()  # the time goes first
        return found


def draw(pieces: list[str], failed: bool, shapes: bool) -> Fragments:
    """The pieces, joined, and the arrow. The glass behind the command starts where they end."""
    out: Fragments = []
    if shapes:
        out.append((PIECES[0], "\ue0b6"))
    for n, text in enumerate(pieces):
        behind = PIECES[min(n, len(PIECES) - 1)]
        after = PIECES[min(n + 1, len(PIECES) - 1)] if n + 1 < len(pieces) else PIECES[-1]
        out.append((f"bg:{behind} {'#fff6ea bold' if n == 0 else look.GLASS_INK}", f" {text} " if n or not shapes else f"{text} "))
        if shapes and after != behind:
            out.append((f"bg:{after} {behind}", "\ue0b0"))
    out.append((f"bg:{PIECES[-1]} {'#ff8f7a' if failed else '#f2b45c'} bold", f" {look.arrow()} "))
    return out


def width_of(fragments: Fragments) -> int:
    return sum(get_cwidth(text) for _, text in fragments)


class Glass(Processor):
    """Glass behind the command that is being typed, up to where it has faded into the background."""

    def __init__(
        self,
        prompt_width: Callable[[], int],
        on: Callable[[], bool],
        rprompt_width: Callable[[], int] = lambda: 0,
    ) -> None:
        self.prompt_width, self.on, self.rprompt_width = prompt_width, on, rprompt_width

    def apply_transformation(self, ti: TransformationInput) -> Transformation:
        if not self.on():
            return Transformation(ti.fragments)
        multiline_continuation = ti.lineno > 0
        start = 0 if multiline_continuation else self.prompt_width()
        end = fades = min(WIDEST, ti.width - 1)
        used = sum(get_cwidth(text) for _, text, *_ in ti.fragments)
        if multiline_continuation or start + used >= ti.width - 1:
            end = start  # wrap/continuation lines: glass behind typed text only
        else:
            reserve = self.rprompt_width()
            if reserve:
                end = min(end, ti.width - 1 - reserve - 2)
        out, place = [], start
        for style, text, *rest in ti.fragments:
            for ch in text:
                out.append((f"bg:{fade(place - start, fades - start)} {style}", ch, *rest))
                place += get_cwidth(ch)
        while place < end:
            out.append((f"bg:{fade(place - start, fades - start)}", " "))
            place += 1
        return Transformation(out)  # type: ignore[arg-type]


def fade(place: int, width: int, start: str = PIECES[-1]) -> str:
    """From the last piece to the background."""
    left = (1 - min(1.0, max(0, place) / max(1, width))) ** 1.25
    ends = [(int(a[i : i + 2], 16), int(b[i : i + 2], 16)) for a, b in [(start, look.BASE)] for i in (1, 3, 5)]
    return "#{:02x}{:02x}{:02x}".format(*(round(b + (a - b) * left) for a, b in ends))
