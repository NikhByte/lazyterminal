"""Before `git commit`: do the lines that would be added hold a password or a key?

Asks git for its diff and looks for keys that are recognisable by their shape, passwords written into the
code, and private files such as .env. It says where, never what. It can miss one, so it is a safety net.
"""

from __future__ import annotations

import os
import re
import subprocess
import time

from .private import KEY_SHAPES
from .safety import split_commands, strip_prefixes

TIME_LIMIT = 2.0
MAX_BYTES = 5_000_000
MAX_NEW_FILES = 200
_CHANGES_PLACE = {"cd", "pushd", "popd", "eval", "source", "."}

# options of git commit whose value is the next word
_WITH_VALUE = {
    "--message", "--file", "--author", "--date", "--template", "--cleanup", "--reuse-message", "--reedit-message", "--fixup", "--squash",
    "--trailer", "--pathspec-from-file",
}

_PRIVATE_KEY = re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY")
_WRITTEN_OUT = re.compile(  # password = "...", and "api_key": "..."
    r"(?i)(?:^|[^a-z])(?:\w*[_-])?(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)[\"']?\s*(?:=>|:=|=|:)\s*[\"']([^\"'\s]{8,})[\"']"
)
_IN_ADDRESS = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/@:\"']*:([^\s/@$\"'{<%]{4,})@")
_NOT_REAL = re.compile(r"(?i)example|sample|change|dummy|fake|test|your|here|xxx|\*\*\*|\.\.\.|<|\$\{|\{\{|%\(|^(?:password|postgres|secret|passwd|hunter2?)$|env[.\[(]")
_PRIVATE_FILE = re.compile(r"(?:^|/)(?:\.env(?:\.[\w-]+)?|id_(?:rsa|dsa|ecdsa|ed25519)|\.netrc|\.pgpass|credentials\.json|[^/]+\.(?:pem|p12|pfx|keystore))$")
_HARMLESS_FILE = re.compile(r"\.env\.(?:example|sample|template|dist|test)$")


def looks_secret(text: str) -> str:
    """What the line seems to hold, or nothing."""
    if _PRIVATE_KEY.search(text):
        return "a private key"
    if any(pattern.search(text) for pattern in KEY_SHAPES):
        return "an access key or token"
    for pattern in (_WRITTEN_OUT, _IN_ADDRESS):
        for match in pattern.finditer(text):
            if not _NOT_REAL.search(match[1]):
                return "a password or key"
    return ""


def _git(args: list[str], cwd: str, deadline: float) -> str:
    left = deadline - time.monotonic()
    if left <= 0:
        return ""
    try:
        done = subprocess.run(["git", "--no-optional-locks", *args], cwd=cwd, capture_output=True, timeout=left, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout[:MAX_BYTES].decode("utf-8", errors="replace") if done.returncode == 0 else ""


def _added_lines(diff: str) -> list[tuple[str, int, str]]:
    """(file, line number, text) of every added line."""
    found, name, number, in_hunk = [], "", 0, False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
        elif not in_hunk and line.startswith("+++ "):
            name = line[4:].strip('"').removeprefix("b/")
        elif line.startswith("@@ "):
            start = re.search(r"\+(\d+)", line)
            number, in_hunk = int(start[1]) if start else 0, True
        elif in_hunk and line.startswith("+"):
            found.append((name, number, line[1:]))
            number += 1
    return found


def _committed_paths(words: list[str]) -> list[str]:
    """The files that `git commit [options] FILE ...` names itself."""
    paths: list[str] = []
    i = 0
    while i < len(words):
        word = words[i]
        if word == "--":
            return paths + words[i + 1 :]
        if not word.startswith("-"):
            paths.append(word)
        elif word in _WITH_VALUE or re.match(r"-[a-z]*[mFCct]$", word):
            i += 1
        i += 1
    return paths


def _what_goes_in(line: str, folder: str) -> tuple[str, list[str], bool, list[str]] | None:
    """(folder, files named by the commit, takes all changed files, paths of a `git add` before it). None when
    this is no plain commit here."""
    added: list[tuple[str, str]] = []  # folder, path
    for typed in split_commands(line):
        words, _ = strip_prefixes(typed)
        if not words:
            continue
        if words[0] in _CHANGES_PLACE:
            return None
        if words[0] != "git":
            continue
        where, rest = folder, words[1:]
        while len(rest) > 1 and rest[0] in {"-C", "-c"}:  # git -C folder commit
            where, rest = os.path.join(where, os.path.expanduser(rest[1])) if rest[0] == "-C" else where, rest[2:]
        if rest[:1] == ["add"]:
            paths = [w for w in rest[1:] if not w.startswith("-")]
            whole = {"-A", "--all", "-u", "--update"} & set(rest)
            added += [(where, path) for path in paths or ([":/"] if whole else ["."])]
        elif rest[:1] == ["commit"]:
            if "--dry-run" in rest or "--help" in rest:
                return None
            short = "".join(w[1:].split("m")[0] for w in rest[1:] if re.match(r"-[a-z]+$", w))
            here = [path for place, path in added if place == where]
            return where, _committed_paths(rest[1:]), "a" in short or "--all" in rest, here
    return None


def find(line: str, folder: str) -> list[str]:
    """Where the commit would add a secret: "config.py:12 holds a password or key"."""
    plan = _what_goes_in(line, folder)
    if not plan:
        return []
    folder, named, everything, paths = plan
    deadline = time.monotonic() + TIME_LIMIT
    options = ["-U0", "--no-color", "--no-ext-diff", "--no-textconv", "--diff-filter=d"]
    lines = _added_lines(_git(["diff", "--cached", *options], folder, deadline))
    names = _git(["diff", "--cached", "--name-only", "--diff-filter=A", "-z"], folder, deadline).split("\0")
    if everything:
        lines += _added_lines(_git(["diff", *options], folder, deadline))
    elif paths or named:
        lines += _added_lines(_git(["diff", *options, "--", *paths, *named], folder, deadline))
    if paths:
        for name in _git(["ls-files", "--others", "--exclude-standard", "-z", "--", *paths], folder, deadline).split("\0")[:MAX_NEW_FILES]:
            names.append(name)
            path = os.path.join(folder, name)
            if name and time.monotonic() < deadline and os.path.isfile(path) and os.path.getsize(path) < 1_000_000:
                try:
                    with open(path, encoding="utf-8", errors="replace") as file:
                        lines += [(name, n, text) for n, text in enumerate(file, start=1)]
                except OSError:
                    continue
    found = [f"{name} is a private file" for name in names if _PRIVATE_FILE.search(name) and not _HARMLESS_FILE.search(name)]
    for name, number, text in lines:
        what = looks_secret(text[:2000])
        if what:
            found.append(f"{name}:{number} holds {what}")
    return list(dict.fromkeys(found))
