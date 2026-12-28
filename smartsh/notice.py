"""Tell when a long command has finished: how long it took, and a desktop notification.

Only the command's name goes into the notification, never its arguments.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from .safety import split_commands, strip_prefixes
from .stats import command_label

# these take as long as you want them to, so their end is no news
_YOURS = set(
    "vim vi nvim nano emacs micro hx less more man top htop btop watch ssh mosh tmux screen bash zsh fish sh python "
    "python3 ipython node irb psql mysql sqlite3 redis-cli mongosh fzf ranger yazi lazygit lazydocker tail smartsh "
    "sleep serve http-server gdb lldb mc".split()
)
_SERVES = {"dev", "start", "serve", "runserver", "http.server", "up", "logs", "watch", "attach"}


def is_yours(line: str) -> bool:
    """Whether the line is something that you use or stop by hand: an editor, a login, a server."""
    commands = split_commands(line)
    words = strip_prefixes(commands[-1])[0] if commands else []
    if not words:
        return True
    name = words[0].rsplit("/", 1)[-1]
    if name in {"python", "python3", "node", "bash", "sh", "zsh"} and any(not w.startswith("-") for w in words[1:]):
        return bool(_SERVES & set(words[1:]))  # a script, not the prompt
    return name in _YOURS or bool(_SERVES & set(words[1:4]))


def human_time(seconds: float) -> str:
    whole = round(seconds)
    if whole < 60:
        return f"{whole}s"
    minutes, rest = divmod(whole, 60)
    return f"{minutes}m {rest}s" if minutes < 60 else f"{minutes // 60}h {minutes % 60}m"


def _desktop(title: str, text: str) -> list[str] | None:
    if os.environ.get("SSH_CONNECTION"):
        return None  # it would pop up on the other computer
    if sys.platform == "darwin":
        quoted = (part.replace("\\", " ").replace('"', "'") for part in (text, title))
        return ["osascript", "-e", 'display notification "{}" with title "{}"'.format(*quoted)]
    if shutil.which("notify-send") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return ["notify-send", "--app-name=smartsh", "--", title, text]
    return None


def finished(line: str, seconds: float, code: int) -> None:
    """Say it here, ring the bell (terminals mark the tab), and show it on the desktop when that is possible."""
    label = command_label(line) or "The command"
    took = human_time(seconds)
    print(f"{'Done' if code == 0 else 'Failed'} after {took}.")
    if not sys.stdout.isatty():
        return
    print("\a", end="", flush=True)
    command = _desktop(f"{label} {'is done' if code == 0 else 'failed'}", f"It took {took}.")
    if command:
        try:  # not waited for: a slow desktop must not hold up the prompt
            subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass
