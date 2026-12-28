"""End-to-end check of `smartsh init` in a real interactive shell (needs a Unix pty).

Usage: python tests/e2e_integration.py bash|zsh|fish [path-to-shell]
Exit code 0 when every step behaves as expected, 1 otherwise. Prints the transcript on failure.
"""

from __future__ import annotations

import os
import pty
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time

ANSI = re.compile(
    r"\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1bP[^\x1b]*\x1b\\|\x1b[()][A-Z0-9]|\x1b[=>]|\r"
)
# fish 4 asks the terminal what it is and waits for the answer, which a real terminal gives
QUERIES = {b"\x1b[c": b"\x1b[?62;22c", b"\x1b[0c": b"\x1b[?62;22c", b"\x1b[6n": b"\x1b[1;1R"}

# (line to type, strings that must appear in what the shell prints)
STEPS = [
    ("{init}", []),
    ("gti --version", ["autocorrect [mapped 'gti' -> 'git']", "git version"]),
    ("zzzznotacmd", ["not found"]),
    ("how much free disk space", ["df -h", "Run: df -h"]),
    ("n", []),
    ("how much free disk space", ["Run: df -h"]),
    ("y", ["Filesystem"]),
    ("unamee -s", ["Did you mean: uname -s"]),
    ("n", ["not found"]),
    ("unamee -s", ["Did you mean: uname -s"]),
    ("y", [os.uname().sysname]),
    ("gti push --force --dry-run", ["Careful: a forced push", "Run `git push --force --dry-run`?"]),
    ("n", ["not found"]),
    ("grep zzzzqqqq /etc/hosts", []),
    ("why", ["No matches found"]),
    ("curl --version >/dev/null; (exit 127)", []),
    ("why", ["Command not found"]),
    ("gti stauts --porcelain", ["subcommand 'stauts' -> 'status'"]),
    ("git comit --dry-run", []),
    ("why", ["Did you mean: git commit --dry-run"]),
    ("cd {work}/my-api-server", []),
    ("cd {work}/other", []),
    ("sleep 1; j api", ["{work}/my-api-server"]),
    ("pwd", ["{work}/my-api-server"]),
    ("j nosuchplace", ["no visited folder matches"]),
    # fix memory: fails, something else runs, works
    ("sh -c 'test -e \"it s\"'", []),
    ("", []),
    ("ls", []),
    ("touch 'it s'", []),
    ("sh -c 'test -e \"it s\"'", []),
    ("sleep 1; smartsh fixes", ["{work}/my-api-server", "sh -c 'test -e \"it s\"'  <-  touch 'it s'  (worked once)"]),
    ("rm 'it s'", []),
    ("sh -c 'test -e \"it s\"'", []),
    ("why", ["this may help: touch 'it s'"]),
    # the right arrow takes the fix, and is an ordinary key again afterwards
    ("sh -c 'test -e \"it s\"'", ["This may help: touch 'it s'"]),
    ("\x1b[C", []),
    ("sh -c 'test -e \"it s\"' && echo fixed-$((40+2))", ["fixed-42"]),
    ("echo $((41+1\x1b[D\x1b[C))", ["42"]),
    ("git stauts", ["Did you mean: git status"]),
    ("\x1b[C --porcelain >/dev/null || echo took-$((40+2))", ["took-42"]),
    ("git stauts", ["Did you mean: git status"]),
    ("echo typed-$((40+2))", ["typed-42"]),
    ("sh -c 'exit 137'", ["ran out of memory"]),
]
# what fish spells differently
FISH_NEEDLES = {"not found": "Unknown command"}
FISH_LINES = {
    "sh -c 'test -e \"it s\"' && echo fixed-$((40+2))": "sh -c 'test -e \"it s\"' && echo fixed-(math 40+2)",
    "echo $((41+1\x1b[D\x1b[C))": "echo (math 41+1\x1b[D\x1b[C)",
    "\x1b[C --porcelain >/dev/null || echo took-$((40+2))": "\x1b[C --porcelain >/dev/null || echo took-(math 40+2)",
    "echo typed-$((40+2))": "echo typed-(math 40+2)",
    "curl --version >/dev/null; (exit 127)": "sh -c 'exit 127'",
}


def drain(fd: int, quiet: float, limit: float) -> str:
    out, last, start = b"", time.time(), time.time()
    while time.time() - start < limit:
        ready, _, _ = select.select([fd], [], [], 0.1)
        if ready:
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
            for query, answer in QUERIES.items():
                if query in chunk:
                    os.write(fd, answer)
            last = time.time()
        elif time.time() - last > quiet:
            break
    return ANSI.sub("", out.decode(errors="replace"))


def run(name: str, shell_path: str) -> int:
    home = os.path.realpath(tempfile.mkdtemp(prefix="smartsh-e2e-"))
    work = os.path.join(home, "work")
    for folder in ("my-api-server", "other"):
        os.makedirs(os.path.join(work, folder))
    init = "smartsh init fish | source" if name == "fish" else f'eval "$(smartsh init {name})"'
    env = dict(os.environ, HOME=home, TERM="xterm", LC_ALL="C.UTF-8" if sys.platform != "darwin" else "en_US.UTF-8")
    for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "PROMPT_COMMAND", "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        env.pop(var, None)
    version = subprocess.run([shell_path, "--version"], capture_output=True, text=True).stdout.splitlines()
    print(f"shell: {shell_path} ({version[0] if version else 'unknown version'})")

    pid, fd = pty.fork()
    if pid == 0:
        os.environ.clear()
        os.environ.update(env)
        args = {
            "bash": [shell_path, "--norc", "--noprofile", "-i"],
            "zsh": [shell_path, "-f", "-i"],
            "fish": [shell_path, "--no-config", "-i"],
        }[name]
        os.execv(shell_path, args)

    OLD_BASH_KEYS = ("\x1b[C", "sh -c 'test -e \"it s\"' && echo", "git stauts", "echo typed")
    # bash older than 4 (macOS ships 3.2) has no command-not-found hook: only `why` is expected to work
    old_bash = name == "bash" and bool(re.search(r"version [123]\.", version[0] if version else ""))
    if old_bash:
        print("note: bash < 4, so typo fixing is not expected here; checking `why` only")

    transcript = drain(fd, quiet=1.0, limit=10)
    failures = []
    for template, expected in STEPS:
        if old_bash and template.startswith(OLD_BASH_KEYS):
            continue  # no key there
        if old_bash and (template in {"n", "y"} or template.startswith(("gti", "zzzz", "unamee"))):
            expected = []
        line = FISH_LINES.get(template, template) if name == "fish" else template
        line = line.replace("{init}", init).replace("{work}", work)
        expected = [needle.replace("{work}", work) for needle in expected]
        if name == "fish":
            expected = [FISH_NEEDLES.get(needle, needle) for needle in expected]
        os.write(fd, (line + "\n").encode())
        output = drain(fd, quiet=1.5, limit=25)
        transcript += f"\n>>> {line}\n{output}"
        for needle in expected:
            if needle not in output:
                failures.append(f"after `{line}`: expected {needle!r}")
    os.write(fd, b"exit\n")
    drain(fd, quiet=0.3, limit=2)
    shutil.rmtree(home, ignore_errors=True)

    if failures:
        print("FAILED")
        for item in failures:
            print("  -", item)
        print("--- transcript ---")
        print(transcript)
        return 1
    print("ok: typo fixes, not-found fallback, why, how, j and fix memory all behaved as expected")
    return 0


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in {"bash", "zsh", "fish"}:
        print(__doc__)
        return 2
    name = sys.argv[1]
    shell_path = sys.argv[2] if len(sys.argv) > 2 else shutil.which(name)
    if not shell_path:
        print(f"{name} not found, skipping")
        return 0
    if shutil.which("smartsh") is None:
        print("smartsh is not on PATH; install it first (pip install -e .)")
        return 2
    return run(name, shell_path)


if __name__ == "__main__":
    raise SystemExit(main())
