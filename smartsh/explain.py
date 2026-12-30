"""Plain-English explanations for failed commands.

These come from the command name and its exit code, plus a cheap check where that helps. The error text
itself is explained in errors.py, when it is known.
"""

from __future__ import annotations

import shlex
import signal
import subprocess
from pathlib import Path

from .packages import install_command
from .safety import pipe_end, strip_prefixes
from .subcommands import SUBCOMMANDS, fix_subcommand

CURL_CODES = {
    3: "The URL is malformed.",
    6: "Could not resolve the host. Check the address and your internet connection.",
    7: "Connection refused. The server is down or the port is wrong.",
    22: "The server answered with an HTTP error (400 or higher).",
    28: "The request timed out.",
    35: "SSL handshake failed.",
    60: "The server's certificate could not be verified.",
}

COREUTILS = {"ls", "cp", "mv", "rm", "mkdir", "rmdir", "cat", "touch", "chmod", "chown", "ln", "head", "tail"}

INSTALL_HINTS = {
    "pip": "Try: python3 -m pip ... (or install pip for your Python).",
    "pip3": "Try: python3 -m pip ... (or install pip for your Python).",
    "node": "Node.js is not installed. Get it from nodejs.org or your package manager.",
    "npm": "npm comes with Node.js. Install Node.js first.",
    "docker": "Docker is not installed or not on your PATH.",
    "python": "Try python3 instead.",
}


def _first_word(line: str) -> str:
    try:
        parts = shlex.split(line)
    except ValueError:
        parts = line.split()
    # skip a leading sudo so "sudo git ..." is explained as git
    while parts and parts[0] == "sudo":
        parts = parts[1:]
    return Path(parts[0]).name if parts else ""


def _in_git_repo(cwd: str | None) -> bool:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return True  # cannot tell, so do not claim it is not a repo
    return result.returncode == 0


def _signal_message(returncode: int) -> str:
    num = abs(returncode)
    try:
        name = signal.Signals(num).name
    except ValueError:
        name = str(num)
    return f"Command was terminated by signal {name}."


def explain_failure(line: str, returncode: int, cwd: str | None = None) -> str:
    if returncode == 0:
        return "Command completed successfully."

    last = pipe_end(line)  # `cat file | grep x`: the exit code is grep's
    if last:
        line = shlex.join(strip_prefixes(last)[0])
    cmd = _first_word(line)

    if returncode < 0:
        return _signal_message(returncode)
    if returncode == 126:
        return "Command exists but is not executable. If it is a script, try: chmod +x <file>"
    if returncode == 127:
        base = "Command not found. Check spelling or install it."
        install = install_command(cmd)
        hints = [h for h in (INSTALL_HINTS.get(cmd), f"Install it with: {install}" if install else None) if h]
        return " ".join([base, *hints])
    if returncode == 130:
        return "Command was interrupted by Ctrl+C."
    if returncode == 137:
        return "Command was killed (signal 9). This often means it ran out of memory."
    if returncode == 139:
        return "Command crashed (segmentation fault)."
    if returncode == 141:
        return "Command stopped because the program reading its output closed (normal with `| head`)."
    if returncode == 143:
        return "Command was terminated (signal 15)."
    if returncode == 124:
        return "Command ran past its time limit and was stopped." if cmd == "timeout" else "Exit code 124 usually means that a time limit stopped the command."

    if cmd in SUBCOMMANDS:
        fixed, reason = fix_subcommand(line.strip())
        if reason:
            return f"{cmd} has no such command. Did you mean: {fixed}"

    if cmd == "git" and returncode == 128:
        if not _in_git_repo(cwd):
            return "This folder is not a git repository. Run `git init` or cd into a repo."
        return "git hit a fatal error. Read its message above (often a bad branch, remote or permissions)."
    if cmd in {"grep", "egrep", "fgrep", "rg"} and returncode == 1:
        return "No matches found. This is how grep reports an empty result, not an error."
    if cmd == "diff" and returncode == 1:
        return "The files differ. This is how diff reports differences, not an error."
    if cmd in {"test", "["} and returncode == 1:
        return "The test was false."
    if cmd == "curl" and returncode in CURL_CODES:
        return CURL_CODES[returncode]
    if cmd == "ssh" and returncode == 255:
        return "SSH could not connect (host unreachable, connection refused, or authentication failed)."
    if cmd in {"make", "ninja"} and returncode == 2:
        return "The build failed. Look for the first error above; later errors are usually side effects."
    if cmd == "docker" and returncode in {1, 125}:
        return "Docker failed. Check that Docker is running (try `docker ps`) and read the message above."
    if cmd in COREUTILS and returncode in {1, 2}:
        return "A file or folder problem. Check the path and your permissions."
    if cmd in {"python", "python3"} and returncode == 2:
        return "Python could not run that (bad option or file not found)."
    if cmd in {"npm", "pnpm", "yarn"} and returncode == 1:
        return "The package manager reported an error. Read the first error above."
    if cmd == "cargo" and returncode == 101:
        return "Cargo failed (compile error, failed test, or panic). Check the first error above."
    if cmd == "go" and returncode == 1:
        return "The go command failed (build or test error). Check the message above."
    if cmd == "kubectl" and returncode == 1:
        return "kubectl failed. Check your cluster connection, context, namespace, and the message above."
    if cmd == "terraform" and returncode == 1:
        return "Terraform failed. Check your configuration, credentials, or state lock and read the message above."
    if cmd == "terraform" and returncode == 2:
        return "Terraform succeeded with pending changes detected (when using -detailed-exitcode)."

    if returncode == 2:
        if cmd and all(ch.isalnum() or ch in "-_." for ch in cmd):
            return f"Wrong options or arguments (exit code 2). Try: {cmd} --help"
        return "Wrong options or arguments (exit code 2)."
    return f"Command failed with exit code {returncode}."
