"""What a risky `rm` or `git clean` would delete: `214 files, 1.2 GB, 3 with changes not saved in git`.

Nothing here deletes or runs the typed command. `~`, `$HOME` and wildcards are expanded in Python, and
`git clean` is asked for its own dry run. The work happens in a thread with a time limit, so a huge folder
or a network disk that does not answer cannot hold up the question. When a line cannot be read safely
(other variables, `$(...)`, a `cd` first), there is no preview and the normal warning stands alone.
"""

from __future__ import annotations

import codecs
import glob
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field

from .safety import strip_prefixes

TIME_LIMIT = 1.0
COUNT_SHARE = 0.6  # of the time limit; the rest is for asking git
MAX_REPOS = 5  # nested repositories to look into
MAX_NAMES = 3  # ignored files to mention by name
# ignored by git and easy to make again, so not worth a mention
_MADE_AGAIN = set(
    "node_modules bower_components .venv venv __pycache__ .pytest_cache .mypy_cache .ruff_cache .tox .nox .eggs htmlcov "
    ".coverage coverage dist build out target .next .nuxt .svelte-kit .turbo .parcel-cache .cache .gradle .DS_Store "
    "Thumbs.db tmp temp log logs".split()
)
_MADE_AGAIN_ENDINGS = (".log", ".pyc", ".pyo", ".o", ".obj", ".so", ".a", ".class", ".tmp", ".swp", ".tsbuildinfo", ".egg-info")
_MOVES_ON = {"cd", "pushd", "popd", "source", ".", "eval", "exec", "set", "shopt", "unset", "export", "alias"}
_HOME = re.compile(r"\$HOME(?![A-Za-z0-9_])|\$\{HOME\}")


class _Unclear(Exception):
    """The line needs a real shell to be understood."""


@dataclass
class _Found:
    files: int = 0
    folders: int = 0
    size: int = 0
    complete: bool = False
    git_checked: bool = True
    unsaved: int | None = None
    ignored: list[str] = field(default_factory=list)  # git has no copy of these either
    repos: list[str] = field(default_factory=list)
    stop: threading.Event = field(default_factory=threading.Event)


class _Word:
    """A word as typed: `text` for reading it, `pattern` for matching files, with quoted wildcards escaped."""

    def __init__(self) -> None:
        self.text = self.pattern = ""
        self.wild = self.quoted_start = False

    def add(self, text: str, quoted: bool) -> None:
        if not self.text and quoted:
            self.quoted_start = True
        self.text += text
        self.pattern += glob.escape(text) if quoted else text
        self.wild = self.wild or (not quoted and any(ch in text for ch in "*?["))


def _read_line(line: str) -> list[list[_Word]]:
    """The words of each command, keeping track of what was quoted."""
    home = os.path.expanduser("~")
    commands: list[list[_Word]] = [[]]
    word: _Word | None = None
    quote, i = "", 0
    while i < len(line):
        ch = line[i]
        if ch == "$" and quote != "'":
            match = _HOME.match(line, i)
            if not match:
                raise _Unclear
            word = word or _Word()
            word.add(home, True)
            i = match.end()
            continue
        if ch == "`" and quote != "'":
            raise _Unclear
        if quote and word:
            if ch == quote:
                quote = ""
            elif ch == "\\" and quote == '"' and line[i + 1:i + 2] in set('"\\$`'):
                i += 1
                word.add(line[i], True)
            else:
                word.add(ch, True)
        elif ch in "'\"":
            quote = ch
            word = word or _Word()
            word.add("", True)
        elif ch == "\\":
            i += 1
            if i >= len(line):
                raise _Unclear
            word = word or _Word()
            word.add(line[i], True)
        elif ch in " \t":
            if word:
                commands[-1].append(word)
            word = None
        elif ch in ";&|\n":
            if word:
                commands[-1].append(word)
            word = None
            commands.append([])
        elif ch in "(){}<>!" or (ch == "#" and word is None):
            raise _Unclear
        else:
            if ch == "~" and word is None:
                name = re.findall(r"^~[\w.-]*", line[i:])[0]
                folder = os.path.expanduser(name)
                if folder == name:
                    raise _Unclear
                word = _Word()
                word.add(folder, True)
                i += len(name)
                continue
            word = word or _Word()
            word.add(ch, False)
        i += 1
    if quote:
        raise _Unclear
    if word:
        commands[-1].append(word)
    return [c for c in commands if c]


def _expand(word: _Word) -> list[str]:
    if not word.wild:
        return [word.text]
    if "[^" in word.pattern:
        raise _Unclear  # Python spells it [!
    return glob.glob(word.pattern) or [word.text]


def _rm_targets(words: list[_Word]) -> list[str]:
    recursive = only_paths = False
    paths: list[str] = []
    for word in words:
        if only_paths or not word.text.startswith("-") or word.text == "-":
            paths += _expand(word)
        elif word.text == "--":
            only_paths = True
        elif word.text == "--recursive" or (not word.text.startswith("--") and set("rR") & set(word.text)):
            recursive = True
    targets = []
    for path in paths:
        name = os.path.basename(path.rstrip("/"))
        if name in {".", ".."} or path in {".", ".."}:
            continue  # rm refuses these
        # resolve the folder, never the last part: a link is deleted, not what it points to
        path = os.path.join(os.path.realpath(os.path.dirname(path.rstrip("/")) or "."), name) if name else "/"
        if os.path.lexists(path) and (recursive or os.path.islink(path) or not os.path.isdir(path)):
            targets.append(path)
    if paths and all(os.path.basename(p.rstrip("/")) in {".", ".."} for p in paths):
        raise _Unclear
    return targets


def _unquote(name: str) -> str:
    if name.startswith('"') and name.endswith('"'):
        return os.fsdecode(codecs.escape_decode(name[1:-1].encode("utf-8", "surrogateescape"))[0])
    return name


def _git(args: list[str], cwd: str, deadline: float, own_env: bool = False) -> tuple[bytes, bool]:
    """Output, and whether git finished well. Read-only: no lock files, no file-system monitor."""
    env = {k: v for k, v in os.environ.items() if own_env or k not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"}}
    env.update(GIT_OPTIONAL_LOCKS="0", LC_ALL="C", LANGUAGE="C")
    if not own_env:
        env["GIT_LITERAL_PATHSPECS"] = "1"
    try:
        done = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=max(deadline - time.monotonic(), 0.01), check=False,
        )
    except subprocess.TimeoutExpired as slow:
        return slow.stdout or b"", False
    except (OSError, ValueError):
        return b"", False
    return done.stdout, done.returncode == 0


def _clean_targets(words: list[_Word], deadline: float) -> tuple[list[str], bool] | None:
    """What `git clean` says it would remove, from its own dry run. None for another git command."""
    options: list[str] = []
    folder, i = os.getcwd(), 1
    while i < len(words) and words[i].text.startswith("-"):
        if words[i].text not in {"-C", "-c"} or i + 1 >= len(words):
            raise _Unclear
        if words[i].text == "-C":
            folder = os.path.join(folder, words[i + 1].text)
        else:
            options += ["-c", words[i + 1].text]
        i += 2
    if i >= len(words) or words[i].text != "clean":
        return None
    args: list[str] = []
    only_paths = False
    for word in words[i + 1:]:
        if not only_paths and word.text.startswith("-"):
            only_paths = word.text == "--"
            text = word.text
            if not text.startswith("--") and "e" not in text:
                text = "-" + text[1:].replace("i", "")  # never open git's own menu
            if text not in {"-", "--interactive"}:
                args.append(text)
        else:
            args += _expand(word)
    # -n first: git clean never deletes when it is there, whatever else is given
    out, ok = _git([*options, "clean", "-n", *args], folder, deadline, own_env=True)
    start = "Would remove "
    lines = os.fsdecode(out).splitlines()
    names = [_unquote(line[len(start):]) for line in lines if line.startswith(start)]
    if not ok and not names:
        raise _Unclear
    return [os.path.join(folder, name) for name in names], ok


def _top_level(paths: list[str]) -> list[str]:
    """Without doubles and without what is inside another one."""
    chosen: set[str] = set()
    for path in sorted({p.rstrip("/") or "/" for p in paths}, key=len):
        parent, inside = os.path.dirname(path), False
        while not inside:
            inside = parent in chosen and parent != path
            if parent == os.path.dirname(parent):
                break
            parent = os.path.dirname(parent)
        if not inside:
            chosen.add(path)
    return sorted(chosen)


def _count(targets: list[str], found: _Found, deadline: float) -> bool:
    """Add up files and sizes. Links count as one file and are not followed. False when not everything was seen."""
    folders, complete, seen = [], True, 0
    for path in targets:
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                folders.append(path)
            else:
                found.size += os.lstat(path).st_size
                found.files += 1
        except OSError:
            complete = False
    while folders:
        folder = folders.pop()
        found.folders += 1
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    seen += 1
                    if seen % 200 == 0 and (found.stop.is_set() or time.monotonic() > deadline):
                        return False
                    if entry.name == ".git" and len(found.repos) < MAX_REPOS:
                        found.repos.append(folder)
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            folders.append(entry.path)
                        else:
                            found.size += entry.stat(follow_symlinks=False).st_size
                            found.files += 1
                    except OSError:
                        complete = False
        except OSError:
            complete = False  # not ours to read, for example before sudo rm
        if time.monotonic() > deadline or found.stop.is_set():
            return complete and not folders
    return complete


def _repo_of(path: str) -> str | None:
    folder = os.path.dirname(path)
    while True:
        if os.path.lexists(os.path.join(folder, ".git")):
            return folder
        if folder == os.path.dirname(folder):
            return None
        folder = os.path.dirname(folder)


def _easily_made_again(name: str) -> bool:
    return any(part in _MADE_AGAIN or part.endswith(_MADE_AGAIN_ENDINGS) for part in name.split("/"))


def _unsaved(targets: list[str], nested: list[str], deadline: float) -> tuple[int | None, bool, list[str]]:
    """Files among the targets that are changed or new, so git has no copy of them. None outside git.

    Then whether git answered in time, and what it ignores (such as .env), without what is easily made again.
    """
    by_repo: dict[str, list[str]] = {}
    owners: dict[str, str | None] = {}
    for path in targets:
        folder = os.path.dirname(path)
        if folder not in owners:
            owners[folder] = _repo_of(path)
        owner = owners[folder]
        if owner:
            by_repo.setdefault(owner, []).append(os.path.relpath(path, owner))
    for repo in nested:
        by_repo.setdefault(repo, ["."])
    if not by_repo:
        return None, True, []
    total, checked = 0, True
    ignored: list[str] = []
    for repo, paths in by_repo.items():
        if os.path.join(repo, ".git") in targets:
            continue
        out, ok = _git(["status", "--porcelain", "-z", "--no-renames", "-uall", "--ignored=matching", "--", *paths], repo, deadline)
        checked = checked and ok
        for item in out.split(b"\0"):  # "XY name"
            if item.startswith(b"!! "):
                name = os.fsdecode(item[3:])
                if not _easily_made_again(name):
                    ignored.append(name)
            # a file that is already gone (D) cannot be lost again
            elif len(item) > 3 and b"D" not in item[:2] and not item.endswith(b"/"):
                total += 1
    return total, checked, ignored


def _plural(count: int, one: str) -> str:
    return f"{count:,} {one}{'' if count == 1 else 's'}"


def human_size(size: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1000:
            return f"{size:.0f} {unit}" if unit == "bytes" or size >= 10 else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} TB"


def _summary(found: _Found) -> str:
    if not found.complete:
        text = f"more than {_plural(found.files, 'file')}, over {human_size(found.size)}"
    elif found.files:
        text = f"{_plural(found.files, 'file')}, {human_size(found.size)}"
    elif found.folders:
        return _plural(found.folders, "empty folder")
    else:
        return "nothing"
    if not found.git_checked:
        text += ", git changes not checked"
    elif found.unsaved:
        text += f", {found.unsaved:,} with changes not saved in git"
    if found.ignored:
        names = ", ".join(name.encode("utf-8", "replace").decode() for name in found.ignored[:MAX_NAMES])
        more = len(found.ignored) - MAX_NAMES
        text += f". Git ignores and has no copy of: {names}{f' and {more:,} more' if more > 0 else ''}"
    return text


def _look(commands: list[list[_Word]], found: _Found, start: float, limit: float) -> bool:
    """Fill in `found`. False when the line has nothing to preview."""
    removed: list[str] = []
    cleaned: list[str] = []
    relevant, listed = False, True
    for words in commands:
        plain, _ = strip_prefixes([w.text for w in words])
        if not plain:
            continue
        rest = words[len(words) - len(plain):]
        name = plain[0].rsplit("/", 1)[-1]
        if name in _MOVES_ON:
            raise _Unclear
        if name == "rm":
            removed += _rm_targets(rest[1:])
            relevant = True
        elif name == "git" and "clean" in plain:
            answer = _clean_targets(rest, start + limit)
            if answer:
                cleaned += answer[0]
                relevant, listed = True, listed and answer[1]
    if not relevant:
        return False
    removed = _top_level(removed)
    complete = _count(_top_level([*removed, *cleaned]), found, start + limit * COUNT_SHARE)
    found.unsaved, found.git_checked, found.ignored = _unsaved(removed, found.repos if removed else [], start + limit)
    if cleaned:  # everything git clean removes is new to git, so only the ignored files are worth a word
        found.ignored += [name for name in _unsaved(cleaned, [], start + limit)[2] if name not in found.ignored]
    found.complete = complete and listed
    return True


def preview(line: str, limit: float = TIME_LIMIT) -> str | None:
    """One line about what the command would delete, or None when that cannot be said."""
    start = time.monotonic()
    found, result = _Found(), []

    def work() -> None:
        try:
            result.append(_look(_read_line(line), found, start, limit))
        except Exception:  # a preview must never stand between the person and the warning
            result.append(False)

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(limit + 0.2)
    found.stop.set()
    if worker.is_alive():  # a disk that does not answer
        found.complete = found.git_checked = False
        return _summary(found) if found.files else None
    return _summary(found) if result and result[0] else None
