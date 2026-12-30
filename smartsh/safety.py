"""Which commands deserve a second look, and why.

`risk_reason` looks at every command on the line (split at &&, ||, ; and |), skips `sudo` and
VAR=value in front, and returns a short reason, or None when nothing on the line looks risky.
"""

from __future__ import annotations

import re
import shlex

from .defaults import DANGEROUS_PREFIXES

_SEPARATORS = re.compile(r"^[;&|()]+$")
_ENDS_LINE = re.compile(r"^(?=.*\n)[;&|()<>\n]+$", re.DOTALL)
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SUDO_WITH_VALUE = {
    "-u", "-g", "-h", "-p", "-C", "-T", "-D", "-R", "-r", "-t", "-U", "--user", "--group", "--host", "--prompt", "--close-from",
    "--command-timeout", "--chdir", "--chroot", "--role", "--type", "--other-user",
}
# git options before the subcommand that take a value: git -C dir push --force
_GIT_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree"}


def _words(line: str) -> list[str]:
    """Words and separators; quotes are respected."""
    try:
        lexer = shlex.shlex(line.replace("\\\n", ""), posix=True, punctuation_chars="();<>|&\n")
        lexer.whitespace, lexer.whitespace_split = " \t\r", True
        lexer.commenters = ""
        # a new line ends a command like ; does, unless the line before it goes on
        return [(w.replace("\n", "") or ";") if _ENDS_LINE.match(w) else w for w in lexer]
    except ValueError:  # an open quote: fall back to plain words
        return line.replace("\n", " ; ").split()


def split_commands(line: str) -> list[list[str]]:
    """The words of each command on the line."""
    commands: list[list[str]] = [[]]
    for word in _words(line):
        if _SEPARATORS.match(word):
            commands.append([])
        else:
            commands[-1].append(word)
    return [c for c in commands if c]


def pipe_end(line: str) -> list[str] | None:
    """The words of the last command of a pipe, whose exit code is the one the shell reports. None without a pipe.

    After `;` only the last part counts. With && and || the first part is taken, because the code does not say
    which part it came from.
    """
    parts: list[list[list[str]]] = [[[]]]  # joined by && or ||, each a list of piped commands
    for word in _words(line):
        if not _SEPARATORS.match(word):
            parts[-1][-1].append(word)
        elif word in {"|", "|&"}:
            parts[-1].append([])
        elif word in {"&&", "||"}:
            parts.append([[]])
        elif word in {";", "&"}:
            parts = [[[]]]
        else:
            return None  # brackets and the like
    return parts[0][-1] or None if len(parts[0]) > 1 else None


def strip_prefixes(words: list[str]) -> tuple[list[str], bool]:
    """Drop VAR=value and sudo (with its options). The flag says whether sudo was there."""
    words, sudo = list(words), False
    while words:
        if _ASSIGNMENT.match(words[0]):
            words.pop(0)
        elif words[0] == "sudo":
            sudo = True
            words.pop(0)
            while words and words[0].startswith("-"):
                if words.pop(0) in _SUDO_WITH_VALUE and words:
                    words.pop(0)
        else:
            break
    return words, sudo


_GIT_EVERYTHING = {".", "./", "..", "../", "*", "./*", ":/", ":"}  # paths that mean the whole folder or project


def _short_flags(words: list[str]) -> set[str]:
    return {ch for w in words if w.startswith("-") and not w.startswith("--") for ch in w[1:]}


def _git_reason(words: list[str]) -> str | None:
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        if rest.pop(0) in _GIT_WITH_VALUE and rest:
            rest.pop(0)
    if not rest:
        return None
    sub, args = rest[0], rest[1:]
    if sub == "push":
        if "--force" in args or "f" in _short_flags(args) or any(a.startswith("+") for a in args):
            return "a forced push can overwrite other people's commits (--force-with-lease is safer)"
    if sub == "reset" and "--hard" in args:
        return "this throws away uncommitted changes for good"
    if sub == "clean" and ("--force" in args or "f" in _short_flags(args)):
        return "this deletes untracked files for good"
    asks_itself = "p" in _short_flags(args) or "--patch" in args
    everything = any(a in _GIT_EVERYTHING or a.endswith("/") for a in args)
    if sub == "checkout" and not asks_itself:
        after = args[args.index("--") + 1 :] if "--" in args else []
        if "f" in _short_flags(args) or "--force" in args or _GIT_EVERYTHING & set(args) or any(a.endswith("/") for a in after):
            return "this throws away uncommitted changes for good"
    if sub == "restore" and not asks_itself and everything:
        only_staged = "--staged" in args or "S" in _short_flags(args)
        if not only_staged or "--worktree" in args or "W" in _short_flags(args):
            return "this throws away uncommitted changes for good"
    if sub == "switch" and ("f" in _short_flags(args) or {"--force", "--discard-changes"} & set(args)):
        return "this throws away uncommitted changes for good"
    if sub == "stash" and args[:1] in (["drop"], ["clear"]):
        return "this deletes stashed changes"
    return None


def _find_reason(args: list[str]) -> str | None:
    runs_rm = any(
        a in {"-exec", "-execdir"} and (strip_prefixes(args[n + 1 :])[0] or [""])[0].rsplit("/", 1)[-1] == "rm"
        for n, a in enumerate(args)
    )
    return "this deletes everything it finds, and undo cannot bring it back" if "-delete" in args or runs_rm else None


# words in front of a command: programs that run it, and the shell's own
_RUNS_THE_REST = {
    "env", "time", "nohup", "nice", "ionice", "stdbuf", "setsid", "timeout", "xargs", "command", "exec", "builtin", "doas",
    "{", "!", "if", "then", "elif", "else", "while", "until", "do",
}
_RUNS_WITH_VALUE = {"-u", "-n", "-c", "-k", "-s", "-I", "-L", "-P", "-d", "--signal", "--kill-after", "--unset"}
_AMOUNT = re.compile(r"^\d+(?:\.\d+)?[smhd]?$")  # timeout 5m


def _behind_runners(words: list[str]) -> tuple[list[str], bool]:
    """The command that `env X=1 nohup rm ...` or `then rm ...` runs."""
    words, sudo = strip_prefixes(words)
    while words and words[0].rsplit("/", 1)[-1] in _RUNS_THE_REST:
        runner = words.pop(0)
        if runner == "command" and words[:1] in (["-v"], ["-V"]):
            return [], sudo  # only asks where it is
        while words and (words[0].startswith("-") or (runner == "timeout" and _AMOUNT.match(words[0]))):
            if words.pop(0) in _RUNS_WITH_VALUE and words:
                words.pop(0)
        words, again = strip_prefixes(words)
        sudo = sudo or again
    return words, sudo


def _command_reason(words: list[str]) -> str | None:
    words, sudo = _behind_runners(words)
    if not words:
        return None
    cmd, args = words[0].rsplit("/", 1)[-1], words[1:]
    flags = _short_flags(args)

    if cmd == "rm":
        recursive = bool(flags & {"r", "R"}) or "--recursive" in args
        targets = [a for a in args if not a.startswith("-")]
        wide = {"~", "~/", ".", "./", "..", "../", "*", "./*", "$HOME", "${HOME}"}
        if recursive and any(t.startswith(("/", "~", "$HOME/", "${HOME}/")) or t in wide for t in targets):
            return "this deletes a whole folder tree"
        if sudo:
            return "deleting as root skips the usual permission checks"
    if cmd == "git":
        return _git_reason(words)
    if cmd == "find":
        return _find_reason(args)
    if cmd == "chmod" and ("R" in flags or "--recursive" in args):
        if any(a.lstrip("0") == "777" or a in {"a+rwx", "ugo+rwx", "a=rwx"} for a in args):
            return "this lets every user change every file in the folder"
    if cmd == "docker" and args[:2] in (["system", "prune"], ["volume", "prune"]):
        return "this deletes unused Docker data, which can include volumes"
    if cmd == "dd" and any(a.startswith(("if=", "of=/dev/")) for a in args):
        return "dd overwrites its target without asking"

    line = " ".join([cmd, *args]).lower()
    if any(re.match(re.escape(prefix) + r"(?![\w-])", line) for prefix in DANGEROUS_PREFIXES):
        return "this can delete data or stop the machine"
    return None


def risk_reason(line: str) -> str | None:
    for words in split_commands(line):
        reason = _command_reason(words)
        if reason:
            return reason
    return None
