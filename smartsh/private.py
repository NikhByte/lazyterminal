"""Spot passwords and keys in a command line by where they stand, not only by words such as "password".

    curl -u me:pw ...            mysql -pHunter2 ...          https://me:key@example.com
    Authorization: Bearer ...    export AWS_ACCESS_KEY_ID=...

A value that is only a variable, like `mysql -p"$PW"`, gives nothing away and is fine.
"""

from __future__ import annotations

import re

from .safety import split_commands

# keys that are recognisable by their first letters
KEY_SHAPES = [
    re.compile(pattern)
    for pattern in (
        r"\b(?:AKIA|ASIA)[0-9A-Z]{12,}",
        r"\b(?:gh[opusr]_|github_pat_|glpat-|xox[abeoprs]-|[rs]k_(?:live|test)_|npm_|hf_|AIza)[\w-]{16,}",
        r"(?<![\w-])sk-(?=[\w-]*\d)[\w-]{16,}",
        r"\beyJ[\w-]{8,}\.[\w-]{8,}",
    )
]
_ANYWHERE = [
    re.compile(pattern)
    for pattern in (
        r"(?i)\bauthorization\s*[:=]\s*(?!\w+\s+\$)[^\s\"'$]",
        r"(?i)\bbearer\s+[\w.~+/=-]{6,}",
        r"(?i)\bcookie:\s*[^\s\"'$]",
        r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/@:\"']*:[^\s/@$\"'][^\s/@\"']*@",  # scheme://user:password@host
        r"\bpass:[^\s\"'$]",  # openssl -passin pass:...
        r"(?i)(?<!\S)--(?:pass|passphrase|pwd)(?:=|\s+)[\"']?[^\s\"'$-]",
    )
] + KEY_SHAPES

_ASSIGNMENT = re.compile(r"(?:^|[\s;&|(\"'])([A-Za-z_]\w*)=[\"']?([^\s\"']+)")
_SECRET_NAME = re.compile(r"(?i)(?:^|_)(?:pass|pw|auth|credentials?)$|_(?:key|key_?id|pwd)$")
_NOT_A_VALUE = ("$", "/", "~/", "./", "../")  # a variable, or the path of a file that holds the secret

# option letters that are followed by a password, in the same word or the next
_PASSWORD_OPTION = {
    "sshpass": "p", "redis-cli": "a", "zip": "P", "unzip": "P", "mongo": "p", "mongosh": "p", "mongodump": "p",
    "mongorestore": "p", "ldapsearch": "w", "ldapmodify": "w", "ldapadd": "w", "mosquitto_pub": "P", "mosquitto_sub": "P",
}
# here a separate word is something else: `mysql -p shop` asks for the password and opens the database shop
_ATTACHED_ONLY = {name: "p" for name in ("mysql", "mysqldump", "mysqladmin", "mysqlimport", "mariadb", "mariadb-dump", "7z", "7za")}
_LOGIN = {"docker", "podman", "helm"}  # `docker login -p`; elsewhere their -p is a port
_USER_AND_PASSWORD = {  # option letters and long options that take user:password
    "curl": ("uU", ("--user", "--proxy-user")), "http": ("a", ("--auth",)), "https": ("a", ("--auth",)), "xh": ("a", ("--auth",)),
}
_TOOLS = re.compile("|".join(map(re.escape, {*_PASSWORD_OPTION, *_ATTACHED_ONLY, *_LOGIN, *_USER_AND_PASSWORD})))


def _given(args: list[str], letters: str, attached_only: bool = False) -> list[str]:
    """The values of a one-letter option: `-pX`, and `-p X` unless that means something else."""
    values = []
    for n, arg in enumerate(args):
        if len(arg) < 2 or arg[0] != "-" or arg[1] == "-":
            continue
        if arg[1] in letters and arg[2:]:
            values.append(arg[2:])
        elif arg[-1] in letters and arg[1:].isalpha() and not attached_only and n + 1 < len(args):
            values.append(args[n + 1])  # also at the end of joined flags: curl -su me:pw
    return values


def _tool_gets_secret(name: str, args: list[str]) -> bool:
    if name in _LOGIN:
        values = _given(args, "p") if "login" in args else []
    elif name in _PASSWORD_OPTION:
        values = _given(args, _PASSWORD_OPTION[name])
    elif name in _ATTACHED_ONLY:
        values = _given(args, _ATTACHED_ONLY[name], attached_only=True)
    elif name in _USER_AND_PASSWORD:
        letters, long_options = _USER_AND_PASSWORD[name]
        pairs = _given(args, letters)
        for n, arg in enumerate(args):
            option, equals, value = arg.partition("=")
            if option in long_options:
                pairs.append(value if equals else "".join(args[n + 1 : n + 2]))
        values = [pair.partition(":")[2] for pair in pairs]
    else:
        return False
    return any(value and value[0] not in "$-" for value in values)


_WORD = r"(?:password|passwd|token|secret|api[_-]?key)"
_GIVEN = [
    re.compile(rf"(?i){_WORD}\w*(?:\s*=(?!=)|[\"']\s*:|:\s)\s*[\"']?[^\s\"'$]"),  # API_TOKEN=..., api_key = "...", X-Token: ...
    re.compile(rf"(?i)(?<!\S)--?[\w-]*{_WORD}\s+[\"']?[^\s\"'$-]"),  # --token ...
    re.compile(r"(?i)-----begin\s+.*private\s+key"),
]


def gives_secret(line: str) -> bool:
    """Whether a password or key seems to be written out in the line, and not only the word for one."""
    return holds_secret(line) or any(pattern.search(line) for pattern in _GIVEN)


def holds_secret(line: str, depth: int = 0) -> bool:
    """Whether the line itself contains a password or key."""
    if any(pattern.search(line) for pattern in _ANYWHERE):
        return True
    for name, value in _ASSIGNMENT.findall(line):
        if _SECRET_NAME.search(name) and not value.startswith(_NOT_A_VALUE):
            return True
    if not _TOOLS.search(line):
        return False
    for words in split_commands(line):
        for n, word in enumerate(words):  # anywhere, for `docker exec db mysql -pX`
            if _tool_gets_secret(word.rsplit("/", 1)[-1], words[n + 1 :]):
                return True
            if depth < 2 and " " in word and word != line and holds_secret(word, depth + 1):  # sh -c "mysql -pX"
                return True
    return False
