"""End-to-end check of `smartsh init` in a real interactive shell (needs a Unix pty).

Usage: python tests/e2e_integration.py bash|zsh [path-to-shell]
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

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\x1b[=>]|\r")

# (line to type, strings that must appear in what the shell prints)
STEPS = [
    ('eval "$(smartsh init {name})"', []),
    ("gti --version", ["autocorrect [mapped 'gti' -> 'git']", "git version"]),
    ("zzzznotacmd", ["not found"]),
    ("grep zzzzqqqq /etc/hosts", []),
    ("why", ["No matches found"]),
    ("curl --version >/dev/null; (exit 127)", []),
    ("why", ["Command not found"]),
]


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
            last = time.time()
        elif time.time() - last > quiet:
            break
    return ANSI.sub("", out.decode(errors="replace"))


def run(name: str, shell_path: str) -> int:
    home = tempfile.mkdtemp(prefix="smartsh-e2e-")
    env = dict(os.environ, HOME=home, TERM="xterm", LC_ALL="C.UTF-8" if sys.platform != "darwin" else "en_US.UTF-8")
    for var in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        env.pop(var, None)
    version = subprocess.run([shell_path, "--version"], capture_output=True, text=True).stdout.splitlines()
    print(f"shell: {shell_path} ({version[0] if version else 'unknown version'})")

    pid, fd = pty.fork()
    if pid == 0:
        os.environ.clear()
        os.environ.update(env)
        args = [shell_path, "--norc", "--noprofile", "-i"] if name == "bash" else [shell_path, "-f", "-i"]
        os.execv(shell_path, args)

    # bash older than 4 (macOS ships 3.2) has no command-not-found hook: only `why` is expected to work
    old_bash = name == "bash" and bool(re.search(r"version [123]\.", version[0] if version else ""))
    if old_bash:
        print("note: bash < 4, so typo fixing is not expected here; checking `why` only")

    transcript = drain(fd, quiet=1.0, limit=10)
    failures = []
    for template, expected in STEPS:
        if old_bash and template.startswith(("gti", "zzzz")):
            expected = []
        line = template.format(name=name)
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
    print("ok: typo fix, not-found fallback and why all behaved as expected")
    return 0


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in {"bash", "zsh"}:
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
