"""What the flags you are typing mean: `tar -xzvf` -> x = unpack, z = gzip (.gz) and so on.

Only flags in the table are explained. Unknown ones are left out rather than guessed.
"""

from __future__ import annotations

from .safety import split_commands, strip_prefixes

MAX_LENGTH = 90

_TAR = {
    "x": "unpack", "c": "create", "t": "list contents", "z": "gzip (.gz)", "j": "bzip2 (.bz2)", "J": "xz (.xz)",
    "v": "show each file", "f": "archive name next", "C": "into folder", "p": "keep permissions",
}

# "tool" or "tool subcommand" -> flag without its dashes -> meaning
FLAGS: dict[str, dict[str, str]] = {
    "tar": _TAR,
    "ls": {
        "l": "details", "a": "hidden too", "A": "hidden too", "h": "readable sizes", "t": "newest first",
        "r": "reverse order", "R": "subfolders too", "S": "biggest first", "1": "one per line",
        "d": "folders themselves",
    },
    "rm": {
        "r": "folders and contents", "R": "folders and contents", "f": "never ask", "i": "ask each time",
        "v": "show each", "recursive": "folders and contents", "force": "never ask",
    },
    "cp": {
        "r": "folders and contents", "R": "folders and contents", "a": "exact copy", "v": "show each",
        "i": "ask before overwriting", "n": "never overwrite", "u": "only newer", "p": "keep dates and rights",
    },
    "mv": {"i": "ask before overwriting", "n": "never overwrite", "v": "show each", "f": "never ask"},
    "mkdir": {"p": "make parents too", "v": "show each"},
    "grep": {
        "r": "search folders", "R": "search folders", "i": "ignore case", "n": "line numbers",
        "v": "lines that do not match", "l": "file names only", "c": "count matches", "w": "whole words",
        "E": "extended patterns", "F": "plain text", "o": "matched part only", "A": "lines after",
        "B": "lines before", "C": "lines around", "include": "only these files",
    },
    "find": {
        "name": "by name", "iname": "by name, ignoring case", "type": "only files (f) or folders (d)",
        "size": "by size", "mtime": "by days since the last change", "empty": "only empty ones",
        "maxdepth": "how many folders deep", "delete": "delete what is found", "exec": "run a command on each",
        "not": "leave out what matches next",
    },
    "chmod": {"R": "everything inside too", "v": "show each"},
    "chown": {"R": "everything inside too", "v": "show each"},
    "curl": {
        "f": "fail on HTTP errors", "s": "quiet", "S": "still show errors", "L": "follow redirects",
        "o": "save to file", "O": "save under its own name", "I": "headers only", "X": "HTTP method",
        "H": "add header", "d": "send data", "u": "user and password", "v": "show the whole exchange",
        "k": "skip certificate check", "i": "show headers too",
    },
    "wget": {"O": "save to file", "q": "quiet", "c": "continue a download", "r": "follow links"},
    "ssh": {"i": "key file", "p": "port", "L": "forward a local port", "N": "no command", "v": "show details"},
    "scp": {"r": "folders and contents", "P": "port", "i": "key file"},
    "rsync": {
        "a": "exact copy", "v": "list files", "z": "compress", "P": "progress, resumable", "n": "dry run",
        "h": "readable sizes", "delete": "delete extras at the target", "dry-run": "change nothing",
    },
    "du": {"s": "total only", "h": "readable sizes", "a": "files too", "c": "grand total"},
    "df": {"h": "readable sizes", "T": "file system type", "i": "inodes"},
    "ps": {"e": "all processes", "f": "full details", "u": "of a user", "p": "by process id"},
    "kill": {"9": "force, no cleanup", "15": "ask it to stop", "l": "list signals"},
    "ln": {"s": "symbolic link", "f": "replace existing"},
    "head": {"n": "number of lines", "c": "number of bytes"},
    "tail": {"n": "number of lines", "f": "keep following", "F": "keep following, even if replaced"},
    "sort": {"n": "by number", "r": "reverse order", "u": "drop duplicates", "k": "by column", "h": "by readable size"},
    "wc": {"l": "count lines", "w": "count words", "c": "count bytes"},
    "unzip": {"l": "list contents", "d": "into folder", "o": "overwrite, never ask"},
    "zip": {"r": "folders and contents", "e": "with password"},
    "python3": {"m": "run a module", "c": "run this code", "V": "show version"},
    "git add": {"A": "all changes", "p": "choose parts", "u": "tracked files only"},
    "git commit": {
        "m": "message", "a": "all tracked changes", "amend": "redo the last commit", "no-verify": "skip hooks",
        "no-edit": "keep the message",
    },
    "git push": {
        "u": "remember this remote branch", "f": "overwrite the remote", "force": "overwrite the remote",
        "force-with-lease": "overwrite if nobody else pushed", "tags": "send tags", "delete": "delete remote branch",
    },
    "git pull": {"rebase": "put your commits on top", "ff-only": "only if no merge is needed"},
    "git log": {
        "oneline": "one line each", "graph": "draw branches", "all": "all branches", "p": "show changes",
        "stat": "files changed",
    },
    "git reset": {"hard": "throw changes away", "soft": "keep changes staged", "mixed": "keep changes unstaged"},
    "git checkout": {"b": "create the branch"},
    "git switch": {"c": "create the branch"},
    "git branch": {"d": "delete if merged", "D": "delete, merged or not", "a": "remote ones too", "m": "rename"},
    "git clean": {"f": "really delete", "d": "folders too", "x": "ignored files too", "n": "dry run"},
    "git stash": {"u": "untracked files too"},
    "docker run": {
        "d": "in the background", "i": "keep input open", "t": "give it a terminal", "p": "publish a port",
        "v": "mount a folder", "e": "set a variable", "rm": "delete it when it stops", "name": "container name",
    },
    "docker build": {"t": "name the image", "f": "which Dockerfile", "no-cache": "build from scratch"},
    "docker exec": {"i": "keep input open", "t": "give it a terminal"},
    "docker ps": {"a": "stopped ones too", "q": "ids only"},
    "docker compose": {"f": "which compose file"},
    "docker compose up": {"d": "run in the background", "build": "build the images first"},
    "docker compose down": {"v": "delete the volumes too"},
    "docker compose logs": {"f": "keep showing new lines"},
    "npm install": {"g": "for the whole system", "D": "for development only", "save-dev": "for development only"},
}
FLAGS["egrep"] = FLAGS["grep"]
FLAGS["pip install"] = {
    "r": "from a requirements file", "e": "editable, linked to the source", "U": "upgrade", "upgrade": "upgrade",
    "user": "for your user only",
}
FLAGS["pip3 install"] = FLAGS["pip install"]
FLAGS["npm i"] = FLAGS["npm install"]


def word_meanings(word: str, table: dict[str, str]) -> list[tuple[str, str]]:
    if word.startswith("--"):
        name = word[2:].split("=", 1)[0]
        return [(f"--{name}", table[name])] if name in table else []
    body = word[1:]
    if body in table:
        return [(body, table[body])]
    found: list[tuple[str, str]] = []
    for letter in body:  # -xzvf is four flags; a letter we do not know may start a value, so stop there
        if letter not in table:
            break
        found.append((letter, table[letter]))
    return found


def table_for(words: list[str]) -> tuple[dict[str, str] | None, list[str]]:
    """The flag table for `tool` or `tool subcommand`, and the words after it."""
    tool, args = words[0], words[1:]
    if " ".join(words[:3]) in FLAGS:
        return FLAGS[" ".join(words[:3])], words[3:]
    if args and f"{tool} {args[0]}" in FLAGS:
        return FLAGS[f"{tool} {args[0]}"], args[1:]
    return FLAGS.get(tool), args


def flag_meanings(line: str) -> list[tuple[str, str]]:
    """(flag, meaning) for the command being typed (the last one on a pipeline)."""
    commands = split_commands(line)
    if not commands:
        return []
    words, _ = strip_prefixes(commands[-1])
    if not words:
        return []
    tool = words[0]
    table, args = table_for(words)
    if table is None:
        return []

    meanings: list[tuple[str, str]] = []
    if tool == "tar" and args and not args[0].startswith("-") and set(args[0]) <= set(_TAR):
        meanings += word_meanings("-" + args[0], table)  # tar xzf works without the dash
        args = args[1:]
    for word in args:
        if word == "--":
            break
        if word.startswith("-") and len(word) > 1:
            meanings += word_meanings(word, table)
    return list(dict.fromkeys(meanings))


def explain_flags(line: str, room: int = MAX_LENGTH) -> str | None:
    """One line for the hint on the right: `x = unpack, z = gzip (.gz)`. Cut at a comma when there is no room."""
    parts = [f"{flag} = {meaning}" for flag, meaning in flag_meanings(line)]
    if not parts:
        return None
    text = ", ".join(parts)
    while len(text) > room and len(parts) > 1:
        parts.pop()
        text = ", ".join(parts) + ", ..."
    return text
