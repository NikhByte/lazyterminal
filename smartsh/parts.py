"""Explain a whole command, piece by piece: `smartsh explain 'curl -fsSL x.com/get.sh | sh'`."""

from __future__ import annotations

import shlex
from shutil import which

from .defaults import COMMAND_HINTS
from .flags import table_for, word_meanings
from .safety import risk_reason, strip_prefixes

_JOINERS = {
    "|": "gives its output to:",
    "|&": "gives its output and errors to:",
    "&&": "if that worked, then:",
    "||": "if that failed, then:",
    ";": "then:",
    "&": "runs in the background, and meanwhile:",
}
_REDIRECTS = {
    ">": "saves the output in {0}, replacing what was there",
    ">>": "adds the output to the end of {0}",
    "<": "reads its input from {0}",
    "2>": "saves the error messages in {0}",
    "2>>": "adds the error messages to {0}",
    "&>": "saves the output and errors in {0}",
}
_TO_NOWHERE = {">": "hides the output", "2>": "hides the error messages", "&>": "hides the output and errors"}
_SHELLS = {"sh", "bash", "zsh", "fish", "python", "python3", "node", "perl", "ruby"}


def _pieces(line: str) -> list[tuple[str, list[str], list[str]]] | None:
    """(joiner before it, words, redirects) for each command. None when the quotes do not match up."""
    try:
        lexer = shlex.shlex(line, posix=False, punctuation_chars=";|&<>")
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError:
        return None
    pieces: list[tuple[str, list[str], list[str]]] = [("", [], [])]
    i = 0
    while i < len(tokens):
        token = tokens[i]
        _, words, redirects = pieces[-1]
        if token in _JOINERS:
            pieces.append((token, [], []))
        elif set(token) <= set("<>&"):
            target = tokens[i + 1] if i + 1 < len(tokens) else ""
            number = words.pop() if words and words[-1] in {"1", "2"} and words[-1] + token in line else ""
            i += 1
            if token == ">&" and target in {"1", "2"}:
                redirects.append("sends the error messages to the same place as the output" if target == "1" else
                                 "sends the output to the same place as the error messages")
            else:
                kind = ("2" if number == "2" else "") + token
                text = _TO_NOWHERE.get(kind) if target == "/dev/null" else _REDIRECTS.get(kind)
                redirects.append((text or "sends its input or output through {0}").format(target))
        else:
            words.append(token)
        i += 1
    return [p for p in pieces if p[1] or p[2]]


def looks_like_command(text: str) -> bool:
    words, _ = strip_prefixes(text.split())
    if not words or "ERR!" in text or words[0].endswith(":"):
        return False
    return words[0] in COMMAND_HINTS or table_for(words)[0] is not None or which(words[0]) is not None


def _describe(words: list[str]) -> list[str]:
    plain, sudo = strip_prefixes(words)
    lines = []
    if sudo:
        lines.append("sudo: runs it as administrator, so it can change the whole system")
    if not plain:
        return lines
    name = plain[0].rsplit("/", 1)[-1]
    pair = f"{name} {plain[1]}" if len(plain) > 1 else name
    title = pair if pair in COMMAND_HINTS else name
    triple = " ".join([name, *plain[1:3]])
    if triple in COMMAND_HINTS:
        title = triple
    lines.append(f"{title}: {COMMAND_HINTS.get(title, 'a program smartsh has no notes on')}")

    table, args = table_for([name, *plain[1:]])
    if title == pair and args and len(plain) > 1 and args[0] == plain[1]:
        args = args[1:]
    if title == triple:
        args = plain[3:]
    rest: list[str] = []
    if name == "tar" and args and table and not args[0].startswith("-") and set(args[0]) <= set(table):
        args = ["-" + args[0], *args[1:]]
    ended = False
    for word in args:
        if ended or not word.startswith("-") or len(word) < 2:
            rest.append(word)
        elif word == "--":
            ended = True
        else:
            known = word_meanings(word, table or {})
            for flag, meaning in known:
                lines.append(f"  {flag if flag.startswith('-') else '-' + flag:<8} {meaning}")
            letters = "".join(flag for flag, _ in known if len(flag) == 1)
            if not known or (not word.startswith("--") and len(known) > 1 and letters != word[1:]):
                lines.append(f"  {word if not known else '-' + word[1 + len(letters):]:<8} (no note on this one)")
    if rest:
        lines.append(f"  with     {' '.join(rest)}")
    if any("$(" in w or "`" in w for w in plain):
        lines.append("  the part in $( ) or ` ` is another command that runs first")
    return lines


def explain_command(line: str) -> list[str] | None:
    """The lines to print, or None when the quotes in the command do not match up."""
    pieces = _pieces(line)
    if not pieces:
        return None
    out: list[str] = []
    downloads = False
    warning = risk_reason(line)
    for joiner, words, redirects in pieces:
        if joiner and out:
            out.append(_JOINERS[joiner])
        out += _describe(words)
        out += [f"  {text}" for text in redirects]
        name = (strip_prefixes(words)[0] or [""])[0].rsplit("/", 1)[-1]
        if downloads and joiner.startswith("|") and name in _SHELLS:
            warning = "this runs a script from the internet that you have not seen. Download it and read it first"
        downloads = name in {"curl", "wget"} or (downloads and joiner.startswith("|"))
    if warning:
        out.append(f"Careful: {warning}.")
    return out
