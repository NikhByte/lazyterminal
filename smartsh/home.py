"""`smartsh home`, or Ctrl+K in the smartsh shell: what went wrong, this project, and one search for everything.

The search covers past commands, this project's commands, remembered fixes, `how` recipes, themes and
settings. Enter puts the chosen command on the prompt; nothing is run from here.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from prompt_toolkit.application import Application
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import FormattedTextControl, Layout, Window
from prompt_toolkit.output import ColorDepth, create_output

from . import checks, glass, history, howto, saved, settings, stats
from .config import ensure_config
from .defaults import BUILTINS
from .project import ProjectCache

SMALLEST = (44, 14)  # columns and lines
WIDE = 98
STILL_AFTER = 8.0  # seconds without a key until the lights stop moving
FRAME = 0.1
OFF = "The home screen is off. Turn it on with: smartsh set home_enabled on"


@dataclass
class Failure:
    line: str
    code: int
    meaning: str
    advice: str = ""
    fix: str = ""


@dataclass
class Item:
    text: str
    note: str = ""
    line: str = ""  # what goes on the prompt
    theme: str = ""  # or the theme
    setting: str = ""  # or the setting that Enter changes


@dataclass
class Git:
    branch: str = ""
    changed: int = 0
    ahead: int = 0
    behind: int = 0


def read_git(folder: str) -> Git | None:
    try:
        done = subprocess.run(
            ["git", "--no-optional-locks", "status", "--porcelain=v2", "--branch"],
            cwd=folder, capture_output=True, text=True, errors="replace", timeout=3, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode:
        return None
    git = Git()
    for line in done.stdout.splitlines():
        if line.startswith("# branch.head "):
            git.branch = line[14:]
        elif line.startswith("# branch.ab "):
            git.ahead, git.behind = (abs(int(n)) for n in line.split()[2:4])
        elif not line.startswith("#"):
            git.changed += 1
    return git


def _files(n: int) -> str:
    return f"{n} file{'' if n == 1 else 's'}"


@dataclass
class Home:
    """What the screen knows, apart from how it is drawn."""

    folder: str
    cfg: dict
    failure: Failure | None = None
    learning_path: Path | None = None
    git: Git | None = None
    health: list[tuple[bool, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        patterns = self.cfg.get("learning_denylist_patterns", [])
        self.past = history.load(self.folder, patterns if isinstance(patterns, list) else [], self.learning_path)
        self.project = ProjectCache().get(self.folder)
        self.health = checks.health(self.folder)
        self.week = stats.totals(7)
        self.days = stats.by_day(7)

    def items(self, query: str, only_here: bool = False, limit: int = 200) -> list[Item]:
        words = query.lower().split()

        def fits(*texts: str) -> bool:
            text = " ".join(texts).lower()
            return all(w in text for w in words)

        found: list[Item] = []
        if self.failure and self.failure.fix and fits(self.failure.fix, self.failure.line):
            found.append(Item(self.failure.fix, f"fixed {self.failure.line}", self.failure.fix))
        if self.cfg.get("saved_commands_enabled", True):
            found += [Item(f"@{n}", c, f"@{n}") for n, c in sorted(saved.load().items()) if words and fits(f"@{n}", c)]
        commands = [
            Item(p.command, p.used, p.command)
            for p in self.past if fits(p.command) and (p.here or not only_here)
        ]
        known = {i.line for i in found}
        here = [i for i in commands if i.note.startswith("here")]
        project = [Item(c, src, c) for c, src in self.project.commands.items() if fits(c)]
        # without a question: a few of each, so that everything there is can be seen
        ordered = [*here, *project, *commands] if words else [*here[:5], *project[:8], *commands]
        for item in ordered:
            if item.line not in known:
                known.add(item.line)
                found.append(item)
        if not words or only_here:
            return found[:limit]
        for name in glass.NAMES:
            if fits("theme", name):
                found.append(Item(f"theme {name}", "in use" if name == self.cfg.get("theme") else "change the look", theme=name))
        for name, meaning in settings.SWITCHES.items():
            if fits("setting", name.replace("_", " "), meaning):
                found.append(Item(meaning, "on, Enter turns it off" if self.cfg.get(name) else "off, Enter turns it on", setting=name))
        for command, meaning in BUILTINS.items():
            if fits(command, meaning) and command not in known:
                found.append(Item(command, meaning, command))
        for score, task in howto.find_tasks(query)[:5]:
            if score >= howto.CLOSE and task.command and task.command not in known:
                found.append(Item(task.command, task.meaning, howto.line_for(task)))
        return found[:limit]


class Screen:
    """The state while it is open, and one method per part of the picture."""

    def __init__(self, home: Home, query: str = "") -> None:
        self.home, self.query = home, query
        self.selected, self.only_here = 0, False
        self.theme = glass.pick_theme(home.cfg.get("theme"))
        self.found = home.items(query)
        self.moment = 0.0

    def refresh(self) -> None:
        self.found, self.selected = self.home.items(self.query, self.only_here), 0

    def move(self, step: int) -> None:
        self.selected = max(0, min(len(self.found) - 1, self.selected + step))

    def draw(self, columns: int, lines: int) -> list[tuple[str, str]]:
        c = glass.Canvas(columns, lines, self.theme, self.moment)
        width = min(columns - (4 if columns >= 60 else 2), 128)
        x = (columns - width) // 2
        self._header(c, x, width)
        two = columns >= WIDE and lines >= 24
        left = width - 36 if two else width
        top = 3 if lines >= 20 else 2
        tall = 8 if two else 7
        show_top = two or (self.home.failure is not None and lines >= 20)
        if show_top:
            self._news(c, x, top, left, tall)
        y = top + tall + 1 if show_top else top
        self._search(c, x, y, left, lines - y - 2)
        if two:
            self._health(c, x + left + 2, top, 34, tall)
            self._week(c, x + left + 2, y, 34, min(14, lines - y - 2))
        keys = "Enter: take it   Tab: this folder/all   Ctrl+T: theme   Esc: close"
        c.bar(x, lines - 1, width, "tint", 0.5)
        c.put(x + 1, lines - 1, keys, "soft", room=width - 2)
        return c.fragments()

    def _header(self, c: glass.Canvas, x: int, width: int) -> None:
        c.bar(x, 1, width, "tint", 0.5)
        end = c.put(x + 1, 1, "smartsh", "ink", bold=True)
        folder = self.home.folder.replace(str(Path.home()), "~", 1)
        git = self.home.git
        right = f"{git.branch}  {_files(git.changed)} changed" if git else ""
        c.put(end + 2, 1, folder, "soft", room=width - 14 - len(right))
        if right and width > len(right) + 24:
            c.put(x + width - len(right) - 1, 1, right, "soft")

    def _news(self, c: glass.Canvas, x: int, y: int, width: int, height: int) -> None:
        f = self.home.failure
        c.panel(x, y, width, height, "Latest failure" if f else "All good")
        inner, room = x + 3, width - 6
        if not f:
            c.put(inner, y + 3, "No open failures in this shell.", "ink", room=room)
            c.put(inner, y + 4, "Type below to search commands, recipes and settings.", "soft", room=room)
            return
        code = f"exit {f.code}"
        c.put(inner, y + 2, f.line, "ink", bold=True, room=room - len(code) - 2)
        c.put(x + width - 3 - len(code), y + 2, code, "soft")
        c.put(inner, y + 3, f.meaning, "warn", room=room)
        if f.advice:
            c.put(inner, y + 4, f"Try: {f.advice}", "soft", room=room)
        if f.fix:
            end = c.put(inner, y + 5, "This fixed it before: ", "soft", room=room)
            c.bar(end, y + 5, min(len(f.fix) + 2, x + width - 3 - end), "accent", 0.26)
            c.put(end + 1, y + 5, f.fix, "ink", bold=True, room=x + width - 4 - end)

    def _health(self, c: glass.Canvas, x: int, y: int, width: int, height: int) -> None:
        c.panel(x, y, width, height, "This project")
        git, rows = self.home.git, list(self.home.health)
        if git:
            rows.append((not git.changed, f"{_files(git.changed)} not committed" if git.changed else "everything committed"))
            if git.ahead:
                rows.append((False, f"{git.ahead} commit{'' if git.ahead == 1 else 's'} to push"))
            if git.behind:
                rows.append((False, f"{git.behind} commit{'' if git.behind == 1 else 's'} to pull"))
        rows.sort(key=lambda row: row[0])  # what needs attention first
        for n, (good, text) in enumerate(rows[: height - 3]):
            c.put(x + 3, y + 2 + n, "●" if good else "▲", "good" if good else "warn")  # not by colour alone
            c.put(x + 5, y + 2 + n, text, "ink", room=width - 7)
        if not rows:
            c.put(x + 3, y + 2, "No project here.", "soft", room=width - 5)

    def _search(self, c: glass.Canvas, x: int, y: int, width: int, height: int) -> None:
        c.panel(x, y, width, height, "Search this folder" if self.only_here else "Search anything")
        inner, room = x + 3, width - 6
        c.bar(inner, y + 2, room, "accent", 0.14)
        shown = self.query
        while len(shown) > room - 4:
            shown = shown[1:]
        end = c.put(inner + 1, y + 2, shown, "ink", bold=True) if shown else inner + 1
        c.put(end, y + 2, "█", "accent")
        rows = height - 5
        first = max(0, self.selected - rows + 1)
        for n, item in enumerate(self.found[first : first + rows], start=first):
            line, now = y + 4 + n - first, n == self.selected
            if now:
                c.bar(x + 2, line, width - 4, "accent", 0.24)
                c.put(x + 1, line, ">", "accent", bold=True)
            note = item.note if len(item.note) <= room // 2 else item.note[: room // 2 - 1] + "…"
            c.put(inner, line, item.text, "ink", bold=now, room=room - len(note) - 2)
            c.put(x + width - 3 - len(note), line, note, "ink" if now else "soft")
        if not self.found:
            c.put(inner, y + 4, "Nothing found. Try fewer or simpler words.", "soft", room=room)

    def _week(self, c: glass.Canvas, x: int, y: int, width: int, height: int) -> None:
        if height < 7:
            return
        c.panel(x, y, width, height, "Your week")
        totals = self.home.week
        rows = (("fixed", "typos fixed"), ("failed", "failures explained"), ("stopped", "risky ones stopped"))
        for n, (kind, label) in enumerate(rows):
            c.put(x + 3, y + 2 + n, f"{sum(totals[kind].values()):>4}", "accent", bold=True)
            c.put(x + 9, y + 2 + n, label, "ink", room=width - 11)
        space = height - 8  # lines for the bars
        most = max((count for _, count in self.home.days), default=0)
        if space < 1:
            return
        for d, (day, count) in enumerate(self.home.days):
            eighths = round(count / most * space * 8) if most else 0
            for k in range(space):
                part = min(8, max(1 if count and not k else 0, eighths - k * 8))
                if part > 0:
                    c.put(x + 3 + d * 4, y + height - 3 - k, "▁▂▃▄▅▆▇█"[part - 1] * 3, "accent")
            c.put(x + 4 + d * 4, y + height - 2, day, "soft")


def open_home(home: Home, query: str = "", input=None, output=None) -> str | None:
    """Show it. Returns the chosen command, or None when it was closed."""
    screen = Screen(home, query)
    last_key = time.monotonic()
    kb = KeyBindings()

    def lively() -> bool:
        return bool(home.cfg.get("home_motion_enabled", True)) and screen.theme != glass.PLAIN

    def touched() -> None:
        nonlocal last_key
        last_key = time.monotonic()

    def typed(text: str) -> None:
        screen.query += "".join(ch for ch in text.replace("\n", " ") if ch.isprintable())
        screen.refresh()

    @kb.add(Keys.Any)
    def _(event) -> None:
        touched()
        typed(event.data)

    @kb.add(Keys.BracketedPaste)
    def _(event) -> None:
        touched()
        typed(event.data)

    @kb.add("backspace")
    def _(event) -> None:
        touched()
        screen.query = screen.query[:-1]
        screen.refresh()

    @kb.add("c-u")
    @kb.add("c-w")
    def _(event) -> None:
        touched()
        cut = screen.query.rstrip().rpartition(" ") if event.key_sequence[0].key == Keys.ControlW else ("", "", "")
        screen.query = cut[0] + cut[1]
        screen.refresh()

    def step(by: int):
        def handler(event) -> None:
            touched()
            screen.move(by)

        return handler

    for names, by in ((("up", "c-p"), -1), (("down", "c-n"), 1), (("pageup",), -8), (("pagedown",), 8)):
        for name in names:
            kb.add(name)(step(by))

    @kb.add("tab")
    def _(event) -> None:
        touched()
        screen.only_here = not screen.only_here
        screen.refresh()

    def use_theme(name: str) -> None:
        home.cfg["theme"] = name
        settings.store("theme", name)
        screen.theme = glass.pick_theme(name)

    @kb.add("c-t")
    def _(event) -> None:
        touched()
        now = home.cfg.get("theme")
        use_theme(glass.NAMES[(glass.NAMES.index(now) + 1) % len(glass.NAMES)] if now in glass.NAMES else glass.NAMES[0])

    @kb.add("enter")
    def _(event) -> None:
        touched()
        if not screen.found:
            return
        item = screen.found[screen.selected]
        if item.line:
            event.app.exit(result=item.line)
            return
        if item.theme:
            use_theme(item.theme)
        else:
            home.cfg[item.setting] = not home.cfg.get(item.setting)
            settings.store(item.setting, home.cfg[item.setting])
        place = screen.selected
        screen.refresh()
        screen.move(place)

    @kb.add("escape", eager=True)
    @kb.add("c-c")
    @kb.add("c-g")
    @kb.add("c-k")
    def _(event) -> None:
        event.app.exit(result=None)

    def picture() -> list[tuple[str, str]]:
        size = app.output.get_size()
        if size.columns < SMALLEST[0] or size.rows < SMALLEST[1]:
            return [("", "Please make the window bigger. Esc closes this.")]
        return screen.draw(size.columns, size.rows)

    app: Application = Application(
        layout=Layout(Window(FormattedTextControl(picture, focusable=True, show_cursor=False))),
        key_bindings=kb,
        full_screen=True,
        color_depth=ColorDepth.TRUE_COLOR if screen.theme != glass.PLAIN else None,
        input=input,
        output=output,
    )
    app.ttimeoutlen = 0.05  # Esc closes it right away

    async def move_lights() -> None:
        while True:
            await asyncio.sleep(FRAME)
            if lively() and time.monotonic() - last_key < STILL_AFTER:
                screen.moment += FRAME
                app.invalidate()

    def look_at_git() -> None:
        home.git = read_git(home.folder)
        app.invalidate()

    def begin() -> None:
        app.create_background_task(move_lights())
        threading.Thread(target=look_at_git, daemon=True).start()

    return app.run(pre_run=begin)


def too_small() -> bool:
    size = shutil.get_terminal_size()
    return size.columns < SMALLEST[0] or size.lines < SMALLEST[1]


def home_main(args: list[str]) -> int:
    """In a normal terminal: the chosen command is printed."""
    cfg = ensure_config()
    if not cfg.get("home_enabled", True):
        print(OFF, file=sys.stderr)
        return 1
    screen = next((s for s in (sys.stdout, sys.stderr) if s.isatty()), None)
    if screen is None or not sys.stdin.isatty():
        print("smartsh home needs a terminal.", file=sys.stderr)
        return 1
    if too_small():
        return history.history_main(args)
    # drawn on stderr when stdout is captured, so that $(smartsh home) works
    chosen = open_home(Home(os.getcwd(), cfg), " ".join(args), output=create_output(stdout=screen))
    if chosen is None:
        return 130
    print(chosen)
    return 0
