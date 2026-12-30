"""`how unzip a file` -> the command for it, in plain words. Works offline from the list in tasks.py."""

from __future__ import annotations

import difflib
import math
import re
import shlex
import sys
from shutil import which
from typing import Callable, NamedTuple

from .packages import MANAGERS, install_command
from .tasks import TASKS

GOOD, CLOSE = 0.6, 0.4  # how much of the question must fit: to answer, and to be listed as "maybe"
BLANK = re.compile(r"\{([\w.@:]+)\}")
_PATHS = {"file", "folder", "destination", "new_name", "other_file", "link_name"}
# typed as they are: the shell has to see them as words or as code, not as one quoted value
_RAW = {"command", "NAME"}

_STOP = set(
    "a an the to of in on is it i my me do does did how can could you we please want need with for from this that "
    "am are be been was what when which there here some any all into by way using use have has get at if and or "
    "about one just new".split()
)
_SAME = {
    word: group.split()[0]
    for group in (
        "folder directory dir folders directories",
        "delete remove erase rm trash",
        "list show see view display print",
        "find search look locate",
        "big large huge largest biggest bigger heavy",
        "create make generate",
        "extract unpack uncompress decompress untar unzip",
        "zip compress pack",
        "program app application software tool",
        "computer pc machine laptop system mac",
        "internet network web online connection",
        "stop kill quit end terminate close",
        "start launch begin",
        "running run runs processes process execute",
        "update upgrade",
        "text word words string",
        "copy duplicate cp",
        "rename name",
        "size space storage",
        "website site url webpage",
        "memory ram",
        "picture image photo",
        "github git",
        "undo revert discard",
        "restart reboot",
        "administrator admin root superuser",
        "edit change modify changed",
        "wifi wireless",
        "lines line", "files file", "commits commit", "changes changed-lines", "disk drive disks drives",
        "password passwd",
    )
    for word in group.split()
}


class Task(NamedTuple):
    asks: list[list[str]]
    command: str
    meaning: str


def _words(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower().replace("tar.gz", "tar").replace("tgz", "tar"))]
    kept = [w for w in words if w not in _STOP] or words
    return list(dict.fromkeys(_SAME.get(w, w[:-1] if w.endswith("s") and len(w) > 3 else w) for w in kept))


def _fits_here(tag: str) -> bool:
    if tag in {"linux", "mac"}:
        return (tag == "mac") == (sys.platform == "darwin")
    return next((manager for manager, _ in MANAGERS if which(manager)), None) == tag


def load_tasks() -> list[Task]:
    tasks = []
    for line in TASKS.strip().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        tag = re.match(r"(linux|mac|apt|dnf|pacman|brew): ", line)
        if tag:
            if not _fits_here(tag[1]):
                continue
            line = line[tag.end():]
        asks, _, answer = line.partition(" => ")
        command, _, meaning = answer.rpartition(":: ")
        tasks.append(Task([_words(ask) for ask in asks.split(",")], command.strip(), meaning.strip()))
    return tasks


def find_tasks(question: str, tasks: list[Task] | None = None) -> list[tuple[float, Task]]:
    """Tasks that fit, best first. The score is the shared share of the words, rare words counting more."""
    tasks = load_tasks() if tasks is None else tasks
    asks = [ask for task in tasks for ask in task.asks]
    seen: dict[str, int] = {}
    for ask in asks:
        for word in ask:
            seen[word] = seen.get(word, 0) + 1

    def weight(word: str) -> float:
        return math.log(1 + len(asks) / seen.get(word, 1))

    typed = []
    for word in _words(question):
        if word not in seen and len(word) > 3:
            close = difflib.get_close_matches(word, seen, n=1, cutoff=0.8)
            word = close[0] if close else word
        typed.append(word)
    total = sum(map(weight, typed))
    if not total:
        return []
    found = []
    for task in tasks:
        best = max(
            2 * sum(weight(w) for w in set(ask) & set(typed)) / (sum(map(weight, ask)) + total) for ask in task.asks
        )
        if best >= CLOSE:
            found.append((best, task))
    return sorted(found, key=lambda item: -item[0])


def line_for(task: Task) -> str:
    """What to type for this task: the command, or when it has blanks the `how` question that asks for them."""
    if not BLANK.search(task.command):
        return task.command
    for ask in task.asks:
        question = " ".join(ask)
        found = find_tasks(question)
        if found and found[0][1].command == task.command:
            return f"how {question}"
    return task.command


def split_question(words: list[str]) -> tuple[str, str | None]:
    """`how unzip photos.zip` names a file: take it out of the question and use it for the first blank."""
    if len(words) == 2 and words[0].lower() in {"install", "uninstall"} and _SAME.get(words[1].lower()) != "program":
        return f"{words[0]} program", words[1]  # how install vlc
    for word in words:
        if re.search(r"^[~.]?/|\w/\w|^\*\.\w+$|\w\.[A-Za-z]\w{1,4}$|://", word) and word.lower() not in {"tar.gz"}:
            rest = " ".join("file" if w is word else w for w in words)
            return rest, word
    return " ".join(words), None


def fill(command: str, values: dict[str, str]) -> str:
    """Put the answers in, quoted, so a space or a ; in a name stays part of the name."""

    def put(match: re.Match) -> str:
        name, value = match[1], values[match[1]]
        if name in _RAW:
            return value
        if name in {"old", "new"}:  # inside sed's quotes
            return re.sub(r"([/\\&.*\[\]^$])", r"\\\1", value).replace("'", "'\\''")
        if name in _PATHS and value.startswith("-"):
            value = "./" + value
        if value == "~" or value.startswith("~/"):
            return "~" + (("/" + shlex.quote(value[2:])) if value[2:] else "")
        return shlex.quote(value)

    return BLANK.sub(put, command)


def answer(
    question: str,
    say: Callable[[str], None],
    ask_text: Callable[[str], str] | None = None,
    ask_yes: Callable[[str], bool] | None = None,
) -> str | None:
    """Show the command for the question. With the two askers, also fill it in; returns the line to run."""
    question, value = split_question(question.split())
    found = find_tasks(question)
    if not found or found[0][0] < GOOD:
        say("I don't know that one." + (" Did you mean one of these?" if found else " Try fewer, simpler words: how unzip a file"))
        for _, task in found[:4]:
            say(f"  {task.command or '(no command)':<34} {task.meaning}")
        return None

    task = found[0][1]
    command, blanks = task.command, list(dict.fromkeys(BLANK.findall(task.command)))
    if not command:
        say(f"  {task.meaning}")
        return None
    values = {}
    if value and blanks:
        values[blanks[0]] = value
        command = command.replace("{" + blanks[0] + "}", fill("{" + blanks[0] + "}", values))
        blanks = blanks[1:]
    say(f"  {command}")
    say(f"  {task.meaning}")
    others = [t for score, t in found[1:4] if score >= max(GOOD, found[0][0] - 0.25)]
    if others:
        say("Also:")
        for other in others:
            say(f"  {other.command:<34} {other.meaning}")
    words = [w for w in command.split() if w != "sudo"]
    install = None if which(words[0]) else install_command(words[0])
    if install:
        say(f"{words[0]} is not installed. Install it with: {install}")
        return None
    if ask_text is None or ask_yes is None:
        return None

    for blank in blanks:
        values[blank] = ask_text(f"{blank.replace('_', ' ')} (Enter to stop): ").strip()
        if not values[blank]:
            return None
    if values:
        command = fill(task.command, values)  # all at once, so an answer is never filled in itself
    return command if ask_yes(f"Run: {command}") else None
