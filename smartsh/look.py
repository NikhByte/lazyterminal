"""How smartsh looks: one flat background, one accent, and red only for problems.

The warm theme asks the terminal for its background and text colours while the smartsh shell is open, and gives
the old ones back at the end. Terminals that are not known to do that keep their own colours (theme "terminal").
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

WARM, TERMINAL = "warm", "terminal"
NAMES = [WARM, TERMINAL]
_WARM = {
    "base": "#1f1b18", "ink": "#eadfd2", "dim": "#a3968a", "accent": "#f2b45c", "bad": "#ff8f7a", "good": "#a8d08d", "pick": "#322b26",
}
# warm glass: light falls in from the left, the upper edge catches it, and on the right it melts into the background
_GLASS_LIT = {"top": (104, 80, 54), "middle": (74, 57, 41), "bottom": (58, 46, 35)}
_GLASS_END = (31, 27, 24)  # the background
BASE = "#1f1b18"
GLASS_INK, GLASS_DIM = "#f3e9dd", "#c2b4a5"  # a little lighter than on the plain background
_ANSI = {"accent": "36", "dim": "90", "bad": "31", "good": "32", "bold": "1"}
# these fill the window with a theme of their own, made for the colours that you chose
_FULL_SCREEN = set(
    "vim vi nvim nano emacs micro hx helix kak less more man most bat top htop btop atop k9s lazygit lazydocker tig ranger yazi nnn mc "
    "fzf tmux screen zellij ssh mosh".split()
)
_KNOWN_VARIABLES = ("VTE_VERSION", "KITTY_WINDOW_ID", "GHOSTTY_RESOURCES_DIR", "KONSOLE_VERSION", "ALACRITTY_WINDOW_ID", "WEZTERM_PANE")
_KNOWN_PROGRAMS = {"iTerm.app", "WezTerm", "ghostty", "vscode"}


def glass(place: float, part: str = "middle") -> str:
    """The colour of the glass, from 0 (left) to 1 (right). part: middle, top or bottom."""
    glow = (1 - min(1.0, max(0.0, place))) ** 1.25
    return "#{:02x}{:02x}{:02x}".format(*(round(end + (lit - end) * glow) for lit, end in zip(_GLASS_LIT[part], _GLASS_END)))


def can_be_warm() -> bool:
    """Whether this terminal shows 24-bit colour and lets a program set, and give back, its colours."""
    if os.environ.get("NO_COLOR") or os.environ.get("TMUX") or os.environ.get("STY") or os.environ.get("TERM") in {None, "", "dumb"}:
        return False
    return any(os.environ.get(name) for name in _KNOWN_VARIABLES) or os.environ.get("TERM_PROGRAM") in _KNOWN_PROGRAMS


def pick(name: object) -> str:
    """The theme that is really used. An unknown name, also from an older version, means the default."""
    return WARM if name != TERMINAL and can_be_warm() else TERMINAL


def paint(text: str, role: str, theme: str) -> str:
    """For print(). Plain when the output is not a terminal."""
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return text
    if theme == WARM and role != "bold":
        r, g, b = (int(_WARM[role][i : i + 2], 16) for i in (1, 3, 5))
        return f"\x1b[38;2;{r};{g};{b}m{text}\x1b[39m"
    return f"\x1b[{_ANSI[role]}m{text}\x1b[0m"


def style(theme: str):
    """The same roles for prompt_toolkit."""
    from prompt_toolkit.styles import Style

    if theme == WARM:
        c = _WARM
        return Style.from_dict({
            "accent": c["accent"], "dim": c["dim"], "bad": c["bad"], "good": c["good"], "glass-dim": GLASS_DIM, "pick": f"bg:{c['pick']}",
            "auto-suggestion": GLASS_DIM, "bottom-toolbar": "noreverse",
            "completion-menu": f"bg:{c['pick']} {c['ink']}",
            "completion-menu.completion": f"bg:{c['pick']} {c['ink']}",
            "completion-menu.completion.current": f"bg:{c['accent']} {c['base']} noreverse",
            "completion-menu.meta.completion": f"bg:{c['pick']} {c['dim']}",
            "completion-menu.meta.completion.current": f"bg:{c['accent']} {c['base']}",
            "scrollbar.background": f"bg:{c['pick']}", "scrollbar.button": f"bg:{c['dim']}",
        })
    return Style.from_dict({
        "accent": "ansicyan", "dim": "ansibrightblack", "bad": "ansired", "good": "ansigreen", "pick": "bold",
        "auto-suggestion": "ansibrightblack", "bottom-toolbar": "noreverse",
    })


def depth(theme: str):
    from prompt_toolkit.output import ColorDepth

    return ColorDepth.TRUE_COLOR if theme == WARM else None


def dress(theme: str) -> None:
    """Ask the terminal for the warm colours: text, background, cursor and grey."""
    if theme == WARM and sys.stdout.isatty():
        sys.stdout.write(f"\x1b]10;{_WARM['ink']}\x07\x1b]11;{_WARM['base']}\x07\x1b]12;{_WARM['accent']}\x07")
        # the grey that many programs use for details would be too faint on this background
        sys.stdout.write(f"\x1b]4;8;{_WARM['dim']}\x07")
        sys.stdout.flush()


def undress(theme: str) -> None:
    """Give the terminal its own colours back."""
    if theme == WARM and sys.stdout.isatty():
        try:
            sys.stdout.write("\x1b]104;8\x07\x1b]110\x07\x1b]111\x07\x1b]112\x07")
            sys.stdout.flush()
        except OSError:  # the window is gone already
            pass


def fills_the_window(words: list[str]) -> bool:
    return bool(words) and (words[0].rsplit("/", 1)[-1] in _FULL_SCREEN or words[:2] in (["git", "log"], ["git", "diff"], ["git", "show"]))


def shorten(text: str, width: int) -> str:
    """Cut in the middle, so that both ends of a long branch name can be read."""
    if len(text) <= width:
        return text
    return f"{text[: width // 2]}…{text[-(width - width // 2 - 1):]}"


def _wrap_spans(row: list[tuple[str, str]], room: int, indent: str = "  ") -> list[list[tuple[str, str]]]:
    """Wrap (role, text) spans by display width so wide characters fit and keep their colours."""
    from prompt_toolkit.utils import get_cwidth

    cells = [(role, ch) for role, text in row for ch in text]
    if not cells or sum(get_cwidth(ch) for _, ch in cells) <= room:
        return [cells]
    # Split into runs of spaces and non-space words; drop whitespace at wrap boundaries.
    runs: list[tuple[bool, list[tuple[str, str]]]] = []
    for item in cells:
        space = item[1].isspace()
        if not runs or runs[-1][0] != space:
            runs.append((space, [item]))
        else:
            runs[-1][1].append(item)

    def width(part: list[tuple[str, str]]) -> int:
        return sum(get_cwidth(ch) for _, ch in part)

    indent_cells = [("", ch) for ch in indent]
    indent_width = width(indent_cells)
    lines: list[list[tuple[str, str]]] = []
    line: list[tuple[str, str]] = []
    used = 0
    has_word = False
    pending: list[tuple[str, str]] = []

    def finish() -> None:
        nonlocal line, used, has_word, pending
        lines.append(line)
        line, used, has_word, pending = list(indent_cells), indent_width, False, []

    for space, run in runs:
        if space:
            if has_word:
                pending += run
            else:
                # Keep leading spaces on the first line.
                line += run
                used += width(run)
            continue
        gap = width(pending)
        if has_word and used + gap + width(run) > room:
            finish()
            gap = 0
        else:
            line += pending
            used += gap
            pending = []
        for item in run:
            ch_w = get_cwidth(item[1])
            if has_word and used + ch_w > room:
                finish()
            line.append(item)
            used += ch_w
            has_word = True
    if line or not lines:
        lines.append(line)
    return lines


def card(rows: list[list[tuple[str, str]]], theme: str, right: str = "") -> list[str]:
    """Lines of (role, text) on reddish glass that fades out, for print(). `right` is shown at the end of the first."""
    import shutil

    from prompt_toolkit.utils import get_cwidth

    width = min(110, shutil.get_terminal_size().columns - 1)
    if theme != WARM or not sys.stdout.isatty() or width < 30:
        plain = ["".join(paint(text, role, theme) if role else text for role, text in row) for row in rows]
        return [plain[0] + (paint(f"  {right}", "dim", theme) if right else ""), *plain[1:]] if plain else []

    def behind(place: int) -> tuple[int, int, int]:
        glow = (1 - min(1.0, place / (width * 0.8))) ** 1.25
        return tuple(round(end + (lit - end) * glow) for lit, end in zip((78, 45, 38), _GLASS_END))

    colours = {"": GLASS_INK, "bold": GLASS_INK, "dim": GLASS_DIM, "bad": _WARM["bad"], "accent": _WARM["accent"], "good": _WARM["good"]}
    out = []
    for n, row in enumerate(rows):
        room = width - 2 - (get_cwidth(right) + 2 if right and n == 0 else 0)
        for m, wrapped in enumerate(_wrap_spans(row, max(1, room))):
            cells = [("", " "), *wrapped]
            used = sum(get_cwidth(ch) for _, ch in cells)
            tail = right if n == 0 and m == 0 else ""
            cells += [("", " ")] * max(0, width - used - get_cwidth(tail) - bool(tail)) + [("dim", ch) for ch in tail] + [("", " ")] * bool(tail)
            line, last, place = "", None, 0
            for role, ch in cells:
                r, g, b = (int(colours[role][i : i + 2], 16) for i in (1, 3, 5))
                now = ("1" if role == "bold" else "22", r, g, b, *behind(place))
                if now != last:
                    line += "\x1b[{};38;2;{};{};{};48;2;{};{};{}m".format(*now)
                    last = now
                line += ch
                place += get_cwidth(ch)
            out.append(line + "\x1b[0m")
    return out


def arrow() -> str:
    return "❯" if "utf" in (sys.stdout.encoding or "").lower() else ">"


def cross() -> str:
    return "✗" if "utf" in (sys.stdout.encoding or "").lower() else "x"


def short_folder(folder: str, columns: int = 80) -> str:
    """~/work/shop, and only the end of a deep one: …/shop/src/api. At most half of the window."""
    from prompt_toolkit.utils import get_cwidth

    home = str(Path.home())
    folder = "".join(ch if ch.isprintable() else "?" for ch in folder)
    if folder == home:
        return "~"
    if folder.startswith(home + os.sep):
        folder = "~" + folder[len(home):]
    parts = folder.split(os.sep)
    if len(parts) > 4:
        folder = "…/" + "/".join(parts[-3:])
    while get_cwidth(folder) > max(8, columns // 2):
        folder = "…" + folder.lstrip("…")[1:]
    return folder
