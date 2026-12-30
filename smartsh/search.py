"""Ctrl+K in the smartsh shell, or `smartsh search`: one short list right under the prompt.

It finds commands that worked before, this project's commands, saved commands and `how` recipes. Enter puts
the chosen one on the prompt; nothing is run from here. Tab shows what the selected command does.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Iterable

from prompt_toolkit.application import Application
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import FormattedTextControl, Layout, Window
from prompt_toolkit.output import create_output
from prompt_toolkit.utils import get_cwidth

from . import history, howto, look, saved, settings
from .config import ensure_config
from .defaults import BUILTINS, COMMAND_HINTS
from .dirs import current_folder
from .notice import human_time
from .parts import explain_command
from .project import ProjectCache
from .safety import risk_reason

ROWS = 8  # of the list
ROWS_EXPLAINED = 12
SIDE_BY_SIDE = 84  # columns; below this the explanation goes under the list
OFF = "The search is off. Turn it on with: smartsh set search_enabled on"

Fragments = list[tuple[str, str]]


@dataclass
class Item:
    section: str
    text: str
    note: str = ""
    line: str = ""  # what goes on the prompt
    past: history.Past | None = None


@dataclass
class Finder:
    folder: str
    cfg: dict
    past: list[history.Past]
    fix: tuple[str, str] | None = None  # the command that failed, and what fixed it before
    only_past: bool = False
    _tasks: list = field(default_factory=list)

    def __post_init__(self) -> None:
        self.project = {} if self.only_past or not self.cfg.get("folder_suggestions_enabled", True) else ProjectCache().get(self.folder).commands
        self.saved = {} if self.only_past or not self.cfg.get("saved_commands_enabled", True) else saved.load()
        self._tasks = [] if self.only_past else howto.load_tasks()

    def items(self, query: str, only_here: bool = False) -> list[Item]:
        """Sections in a fixed order. In each one, what starts with the query comes first."""
        words, start = query.lower().split(), query.strip().lower()

        def fits(*texts: str) -> bool:
            text = " ".join(texts).lower()
            return all(w in text for w in words)

        def closest(items: Iterable[Item]) -> list[Item]:
            return sorted(items, key=lambda i: not i.text.lower().startswith(start))

        sections: list[list[Item]] = []
        if self.fix and self.fix[1].lower().startswith(start):
            sections.append([Item("Fix", self.fix[1], f"fixed {self.fix[0]} before", self.fix[1])])
        here = [Item("Here", p.command, p.used, p.command, p) for p in self.past if p.here and fits(p.command)]
        project = [Item("Here", c, source, c) for c, source in self.project.items() if fits(c)]
        sections.append(closest([*here, *project] if words or self.only_past else [*here[:6], *project[:6]]))
        if not only_here:
            sections.append(closest(Item("Saved", f"@{n}", c, f"@{n}") for n, c in sorted(self.saved.items()) if fits(f"@{n}", c)))
            sections.append(closest(Item("Everywhere", p.command, p.used, p.command, p) for p in self.past if not p.here and fits(p.command)))
        if words and not only_here and not self.only_past:
            tasks = [t for score, t in howto.find_tasks(query, self._tasks) if score >= howto.CLOSE and t.command]
            sections.append([Item("Recipes", t.command, t.meaning, howto.line_for(t)) for t in tasks[:6]])
            sections.append(closest(Item("smartsh", c, m.lower(), c) for c, m in BUILTINS.items() if fits(c, m)))
        found, known = [], set()
        for section in sections:
            for item in section:
                if item.text not in known:
                    known.add(item.text)
                    found.append(item)
        return found


def _when(stamp: str) -> str:
    try:
        day = datetime.fromisoformat(stamp).astimezone().date()
    except ValueError:
        return ""
    days = (date.today() - day).days
    return "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"


def describe(item: Item) -> list[tuple[str, str]]:
    """The explanation: (role, text) lines, the first one is the command."""
    command = item.note if item.section == "Saved" else item.text
    out = [("bold", command), ("", "")]
    if item.section in {"Recipes", "smartsh"}:
        out.append(("", item.note[:1].upper() + item.note[1:] + "."))
    else:
        words = command.split()
        hint = next((COMMAND_HINTS[key] for n in (3, 2, 1) if (key := " ".join(words[:n])) in COMMAND_HINTS), "")
        if hint:
            out.append(("", hint[:1].upper() + hint[1:] + "."))
    if item.section == "Fix":
        out.append(("good", f"It {item.note} in this folder."))
    reason = risk_reason(command)
    if reason:
        out.append(("bad", f"Careful: {reason}."))
    known = [
        line.strip() for line in explain_command(command) or []
        if line.startswith("  -") and "(no note" not in line
    ]
    if known:
        out.append(("", ""))
        width = max(len(line.split(None, 1)[0]) for line in known)
        for line in known:
            flag, _, meaning = line.partition(" ")
            out.append(("flag", f"{flag:<{width}}  {meaning.strip()}"))
    facts = []
    if item.past:
        facts += [("Last run", _when(item.past.last_used)), ("Takes", f"about {human_time(item.past.seconds)}" if item.past.seconds >= 1 else "")]
        facts.append(("Used here", f"{item.past.here} time{'' if item.past.here == 1 else 's'}" if item.past.here else ""))
        facts.append(("Used", f"{item.past.count} times in all" if item.past.count > item.past.here else ""))
    elif item.section == "Here":
        facts.append(("From", item.note))
    facts = [f for f in facts if f[1]]
    if facts:
        out.append(("", ""))
        out += [("dim", f"{name:<11}{value}") for name, value in facts]
    return out


def fit(text: str, width: int) -> str:
    """Exactly `width` columns: cut with an ellipsis, or filled up."""
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    if get_cwidth(text) > width:
        while text and get_cwidth(text) > width - 1:
            text = text[:-1]
        text += "…" if width > 0 else ""
    return text + " " * (width - get_cwidth(text))


def _wrap(text: str, width: int) -> list[str]:
    lines, now = [], ""
    for word in text.split(" "):
        if now and get_cwidth(now) + 1 + get_cwidth(word) > width:
            lines.append(now)
            now = word
        else:
            now = f"{now} {word}" if now else word
    return [*lines, now]


def _wrap_flag(line: str, width: int) -> list[str]:
    """`-x  what it does`, with the next lines below the meaning."""
    flag = line[: len(line) - len(line.partition(" ")[2].lstrip())]
    first, *more = _wrap(line[len(flag):], max(10, width - len(flag)))
    return [flag + first, *(" " * len(flag) + part for part in more)]


class Screen:
    """The state while it is open, and how it is drawn."""

    def __init__(self, finder: Finder, query: str = "", explained: bool = False) -> None:
        self.finder, self.query, self.explained = finder, query, explained
        self.at = len(query)  # where the cursor is
        self.selected, self.only_here, self.warm = 0, False, False
        self.prompt: Fragments = []
        self.found = finder.items(query)

    def refresh(self) -> None:
        self.found, self.selected = self.finder.items(self.query, self.only_here), 0

    def edit(self, before: str, after: str) -> None:
        """The query, as the text on both sides of the cursor."""
        self.query, self.at = before + after, len(before)
        self.refresh()

    def move(self, step: int) -> None:
        self.selected = max(0, min(len(self.found) - 1, self.selected + step))

    def draw(self, columns: int, lines: int) -> Fragments:
        columns = max(20, columns - 1)
        prompt = f"{look.short_folder(self.finder.folder, columns)} {look.arrow()} "
        before, after = self.query[: self.at], self.query[self.at:]
        while get_cwidth(prompt + before) > columns - 2 and before:
            before = before[1:]
        after = after if get_cwidth(prompt + before + after) < columns - 1 else after[: max(0, columns - 2 - get_cwidth(prompt + before))]
        start = [("class:accent", prompt[:-2]), ("", prompt[-2:])]
        if self.prompt and sum(get_cwidth(t) for _, t in self.prompt) + get_cwidth(self.query) + 2 < columns:
            start, before, after = self.prompt, self.query[: self.at], self.query[self.at:]  # the same prompt as the one it was opened from
        out: Fragments = [*start, ("bold", before), ("bold reverse", after[:1] or " "), ("bold", after[1:]), ("", "\n")]
        edges = 2 if self.warm else 0
        if self.warm:
            columns = min(columns, 110)
        body = self._explained(columns, lines - edges) if self.explained else self._list(columns, min(ROWS, max(3, lines - 3 - edges)))
        if self.warm:
            body = self._on_glass(body, columns)
        for row in body:
            out += [*row, ("", "\n")]
        place = f"{self.selected + 1} of {len(self.found)}" if self.found else "nothing found"
        if self.only_here:
            place += " here"
        keys = [place, "Enter take it", "Tab hide" if self.explained else "Tab explain"]
        keys.append("Ctrl+F all folders" if self.only_here else "Ctrl+F this folder")
        out.append(("class:dim", fit("  " + "    ".join([*keys, "Esc close"]), columns)))
        return out

    @staticmethod
    def _on_glass(body: list[Fragments], width: int) -> list[Fragments]:
        """Every character gets the colour of the glass behind it. The selected line lets more light through."""
        def edge(block: str, part: str) -> Fragments:
            return [(look.glass(i / width, part), block) for i in range(width)]

        out = [edge("▄", "top")]
        for row in body:
            line, place = [], 0
            for style, text in row:
                picked = "class:pick" in style
                style = style.replace("class:pick", "bold" if picked and "accent" not in style and "dim" not in style else "").replace("class:dim", look.GLASS_INK if picked else "class:glass-dim")
                for ch in text:
                    behind = look.glass(place / width, "top" if picked else "middle")
                    line.append((f"{'' if 'class:' in style else look.GLASS_INK} {style} bg:{behind}", ch))
                    place += get_cwidth(ch)
            out.append(line)
        return [*out, edge("▀", "bottom")]

    def _row(self, item: Item, now: bool, width: int, text_width: int, with_note: bool = True) -> Fragments:
        pick = "class:pick" if now else ""
        row = [("class:accent " + pick, "▌" if now else " "), (pick, " " + fit(item.text, text_width))]
        rest = width - text_width - 2
        if with_note and rest > 6:
            row += [("class:dim " + pick, "  " + fit(item.note, rest - 2))]
        elif rest > 0:
            row += [(pick, " " * rest)]
        return row

    def _list(self, width: int, rows: int) -> list[Fragments]:
        first = max(0, self.selected - rows + 1)
        shown = self.found[first : first + rows]
        text_width = min(max((get_cwidth(i.text) for i in shown), default=0) + 2, max(16, width * 6 // 10))
        out = [self._row(i, n == self.selected, width, text_width) for n, i in enumerate(shown, start=first)]
        return out + [[("", " " * width)]] * (rows - len(out))  # always the same height, so nothing jumps

    def _sections(self, width: int, rows: int) -> list[Fragments]:
        lines: list[Fragments] = []
        at, before = 0, ""
        for n, item in enumerate(self.found):
            if item.section != before:
                if lines:
                    lines.append([("", " " * width)])
                lines.append([("class:dim", fit(f"  {item.section}", width))])
                before = item.section
            if n == self.selected:
                at = len(lines)
            lines.append(self._row(item, n == self.selected, width, width - 2, with_note=False))
        first = max(0, min(at - rows + 1, len(lines) - rows)) if at >= rows else 0
        lines = lines[first : first + rows]
        return lines + [[("", " " * width)]] * (rows - len(lines))

    def _explained(self, width: int, lines: int) -> list[Fragments]:
        wide = width >= SIDE_BY_SIDE
        rows = min(ROWS_EXPLAINED, max(4, lines - 3))
        left = min(46, width * 45 // 100) if wide else width
        room = width - left - 3 if wide else width - 2
        text: list[tuple[str, str]] = []
        if self.found:
            for role, line in describe(self.found[self.selected]):
                text += [(role, part) for part in (_wrap(line, room) if role != "flag" else _wrap_flag(line, room))]
        if not wide:
            rows_list = min(5, max(2, rows // 2))
            text = [t for t in text if t[1]][: rows - rows_list]
            return self._list(width, rows_list) + [[("", "  "), *self._words(*t, room)] for t in text] + [[("", " " * width)]] * (rows - rows_list - len(text))
        text += [("", "")] * (rows - len(text))
        return [[*row, ("class:dim", " │ "), *self._words(*t, room)] for row, t in zip(self._sections(left, rows), text[:rows])]

    @staticmethod
    def _words(role: str, text: str, width: int) -> Fragments:
        line = fit(text, width)
        if role == "flag" and not line.startswith(" "):
            flag = line.split(" ", 1)[0]
            return [("class:accent", flag), ("", line[len(flag):])]
        return [("bold" if role == "bold" else f"class:{role}" if role else "", line)]


def open_search(
    finder: Finder, query: str = "", input=None, output=None,
    prompt: Fragments | None = None,
) -> str | None:
    """Show it under the prompt. Returns the chosen line, or None when it was closed."""
    screen = Screen(finder, query, bool(finder.cfg.get("search_details_enabled", False)))
    kb = KeyBindings()

    @kb.add(Keys.Any)
    @kb.add(Keys.BracketedPaste)
    def _(event) -> None:
        typed = "".join(ch for ch in event.data.replace("\n", " ") if ch.isprintable())
        screen.edit(screen.query[: screen.at] + typed, screen.query[screen.at:])

    @kb.add("backspace")
    def _(event) -> None:
        screen.edit(screen.query[: max(0, screen.at - 1)], screen.query[screen.at:])

    @kb.add("delete")
    def _(event) -> None:
        screen.edit(screen.query[: screen.at], screen.query[screen.at + 1:])

    def go(place) -> Callable:
        def handler(event) -> None:
            screen.at = max(0, min(len(screen.query), place()))

        return handler

    for names, place in (
        (("left", "c-b"), lambda: screen.at - 1), (("right",), lambda: screen.at + 1),
        (("home", "c-a"), lambda: 0), (("end", "c-e"), lambda: len(screen.query)),
    ):
        for name in names:
            kb.add(name)(go(place))

    @kb.add("c-u")
    def _(event) -> None:
        screen.edit("", screen.query[screen.at:])

    @kb.add("c-w")
    def _(event) -> None:
        head, space, _ = screen.query[: screen.at].rstrip().rpartition(" ")
        screen.edit(head + space, screen.query[screen.at:])

    def step(by: int):
        return lambda event: screen.move(by)

    for names, by in ((("up", "c-p"), -1), (("down", "c-n"), 1), (("pageup",), -ROWS), (("pagedown",), ROWS)):
        for name in names:
            kb.add(name)(step(by))

    @kb.add("tab")
    def _(event) -> None:
        screen.explained = not screen.explained
        finder.cfg["search_details_enabled"] = screen.explained
        settings.store("search_details_enabled", screen.explained)  # it opens the same way next time

    @kb.add("c-f")
    def _(event) -> None:
        screen.only_here = not screen.only_here
        screen.refresh()

    @kb.add("enter")
    def _(event) -> None:
        if screen.found:
            event.app.exit(result=screen.found[screen.selected].line)

    @kb.add("escape", eager=True)
    @kb.add("c-c")
    @kb.add("c-g")
    @kb.add("c-k")
    def _(event) -> None:
        event.app.exit(result=None)

    def picture() -> Fragments:
        size = app.output.get_size()
        return screen.draw(size.columns, size.rows)

    theme = look.pick(finder.cfg.get("theme"))
    screen.warm = theme == look.WARM
    screen.prompt = prompt or []
    app: Application = Application(
        layout=Layout(Window(FormattedTextControl(picture, focusable=True, show_cursor=False), dont_extend_height=True)),  # type: ignore[arg-type]
        key_bindings=kb, style=look.style(theme), color_depth=look.depth(theme), erase_when_done=True, input=input, output=output,
    )
    app.ttimeoutlen = 0.05  # Esc closes it right away
    return app.run()


def search_main(args: list[str]) -> int:
    """In a normal terminal: the chosen command is printed."""
    cfg = ensure_config()
    if not cfg.get("search_enabled", True):
        print(OFF, file=sys.stderr)
        return 1
    screen = next((s for s in (sys.stdout, sys.stderr) if s.isatty()), None)
    if screen is None or not sys.stdin.isatty():
        print("smartsh search needs a terminal. In a script, use: smartsh history WORDS", file=sys.stderr)
        return 1
    patterns = cfg.get("learning_denylist_patterns", [])
    past = history.load(current_folder(), patterns if isinstance(patterns, list) else [])
    # drawn on stderr when stdout is captured, so that $(smartsh search) works
    chosen = open_search(Finder(current_folder(), cfg, past), " ".join(args), output=create_output(stdout=screen))
    if chosen is None:
        return 130
    print(chosen)
    return 0
