"""`smartsh history [words]`: search the commands that worked before.

It reads what the smartsh shell learned (learning.json). In the smartsh shell the chosen command lands on
the prompt for editing; in a normal terminal it is printed. It is never run from here.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from .config import ensure_config
from .notice import human_time
from .personalization import LEARNING_PATH, NOT_SUGGESTED, extract_base_command, is_sensitive_command
from .storage import read_json

ROWS = 10
EMPTY = "No commands yet. Commands that work in the smartsh shell show up here."
OFF = "History search is off. Turn it on with: smartsh set history_search_enabled on"


@dataclass(frozen=True)
class Past:
    command: str
    here: int  # how often it worked in this folder
    count: int  # and everywhere
    last_used: str
    seconds: float = 0.0  # its usual time, when it takes more than a second

    @property
    def used(self) -> str:
        times = f"here {self.here}x" if self.here else f"{self.count}x"
        return f"{times}, {human_time(self.seconds)}" if self.seconds >= 5 else times


def _number(value: object) -> int:
    return value if isinstance(value, int) else 0


def _seconds(entry: dict) -> float:
    value = entry.get("seconds")
    return float(value) if isinstance(value, (int, float)) else 0.0


def load(folder: str, denylist: list[str], path: Path | None = None) -> list[Past]:
    """This folder's commands first, then the others, each with the latest on top."""
    commands = read_json(path or LEARNING_PATH).get("commands")
    found = []
    for command, entry in commands.items() if isinstance(commands, dict) else ():
        if not isinstance(entry, dict) or extract_base_command(command) in NOT_SUGGESTED:
            continue
        if is_sensitive_command(command, denylist):  # the pattern may be newer than the command
            continue
        folders = entry.get("cwd_counts")
        here = _number(folders.get(folder)) if isinstance(folders, dict) else 0
        found.append(Past(command, here, _number(entry.get("count")), str(entry.get("last_used") or ""), _seconds(entry)))
    found.sort(key=lambda p: p.last_used, reverse=True)
    return sorted(found, key=lambda p: p.here == 0)


def matching(past: list[Past], query: str, only_here: bool = False) -> list[Past]:
    """The commands that contain every word, in any order."""
    words = query.lower().split()
    return [p for p in past if (p.here or not only_here) and all(w in p.command.lower() for w in words)]


def search(past: list[Past], query: str = "", input=None, output=None) -> str | None:
    """Open the list. Returns the chosen command, or None when it was cancelled."""
    from prompt_toolkit.application import Application
    from prompt_toolkit.buffer import Buffer
    from prompt_toolkit.document import Document
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import BufferControl, FormattedTextControl, HSplit, Layout, VSplit, Window

    selected, only_here = 0, False
    found = matching(past, query)

    def refresh(_=None) -> None:
        nonlocal found, selected
        found, selected = matching(past, typed.text, only_here), 0

    typed = Buffer(document=Document(query), multiline=False, on_text_changed=refresh)

    def rows() -> list[tuple[str, str]]:
        if not found:
            return [("ansibrightblack", "  nothing found")]
        first = max(0, selected - ROWS + 1)
        text = []
        for n, p in enumerate(found[first : first + ROWS], start=first):
            command = " ".join(p.command.splitlines())
            text.append(("reverse" if n == selected else "", f"{'>' if n == selected else ' '} {command}"))
            text.append(("ansibrightblack", f"  {p.used}\n"))
        return text

    def footer() -> list[tuple[str, str]]:
        where = "this folder" if only_here else "all folders, this one first"
        return [("ansibrightblack", f"{len(found)} in {where}.  Enter: take it  Tab: this folder/all  Esc: cancel")]

    kb = KeyBindings()

    def move(step: int):
        def handler(event) -> None:
            nonlocal selected
            selected = max(0, min(len(found) - 1, selected + step))

        return handler

    for keys, step in ((("up", "c-p"), -1), (("down", "c-n"), 1), (("pageup",), -ROWS), (("pagedown",), ROWS)):
        for key in keys:
            kb.add(key)(move(step))

    @kb.add("tab")
    def _(event) -> None:
        nonlocal only_here
        only_here = not only_here
        refresh()

    @kb.add("enter")
    def _(event) -> None:
        if found:
            event.app.exit(result=found[selected].command)

    @kb.add("escape", eager=True)
    @kb.add("c-c")
    @kb.add("c-g")
    def _(event) -> None:
        event.app.exit(result=None)

    label = "search: "
    app: Application = Application(
        layout=Layout(
            HSplit(
                [
                    VSplit([Window(FormattedTextControl(label), width=len(label)), Window(BufferControl(typed))], height=1),
                    Window(FormattedTextControl(rows), height=lambda: max(1, min(ROWS, len(found)))),
                    Window(FormattedTextControl(footer), height=1),
                ]
            )
        ),
        key_bindings=kb,
        erase_when_done=True,
        input=input,
        output=output,
    )
    app.ttimeoutlen = 0.05  # Esc closes it right away
    return app.run()


def history_main(args: list[str]) -> int:
    cfg = ensure_config()
    if not cfg.get("history_search_enabled", True):
        print(OFF, file=sys.stderr)
        return 1
    patterns = cfg.get("learning_denylist_patterns", [])
    past = load(os.getcwd(), patterns if isinstance(patterns, list) else [])
    if not past:
        print(EMPTY, file=sys.stderr)
        return 1
    query = " ".join(args)
    screen = next((s for s in (sys.stdout, sys.stderr) if s.isatty()), None)
    if screen is None or not sys.stdin.isatty():  # in a script: nobody can choose, so list them
        found = matching(past, query)
        for p in found:
            print(p.command)
        return 0 if found else 1

    from prompt_toolkit.output import create_output

    # drawn on stderr when stdout is captured, so that $(smartsh history) works
    chosen = search(past, query, output=create_output(stdout=screen))
    if chosen is None:
        return 130
    print(chosen)
    return 0
