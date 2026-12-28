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
GLASS_INK, GLASS_DIM = "#f3e9dd", "#c2b4a5"  # a little lighter than on the plain background
_ANSI = {"accent": "36", "dim": "90", "bad": "31", "good": "32", "bold": "1"}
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
            "auto-suggestion": c["dim"],
            "completion-menu": f"bg:{c['pick']} {c['ink']}",
            "completion-menu.completion": f"bg:{c['pick']} {c['ink']}",
            "completion-menu.completion.current": f"bg:{c['accent']} {c['base']} noreverse",
            "completion-menu.meta.completion": f"bg:{c['pick']} {c['dim']}",
            "completion-menu.meta.completion.current": f"bg:{c['accent']} {c['base']}",
            "scrollbar.background": f"bg:{c['pick']}", "scrollbar.button": f"bg:{c['dim']}",
        })
    return Style.from_dict({
        "accent": "ansicyan", "dim": "ansibrightblack", "bad": "ansired", "good": "ansigreen", "pick": "bold",
        "auto-suggestion": "ansibrightblack",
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
        sys.stdout.write("\x1b]104;8\x07\x1b]110\x07\x1b]111\x07\x1b]112\x07")
        sys.stdout.flush()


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
