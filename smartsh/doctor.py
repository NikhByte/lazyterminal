"""`lazyterminal doctor`: check the environment and print a fix for each problem."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from . import __version__, config

MIN_PYTHON = (3, 10)


def _check_python() -> tuple[bool, str, str]:
    have = ".".join(str(p) for p in sys.version_info[:3])
    if sys.version_info[:2] >= MIN_PYTHON:
        return True, f"Python {have}", ""
    need = ".".join(str(p) for p in MIN_PYTHON)
    return False, f"Python {have} is too old (need {need}+)", f"Install Python {need} or newer and reinstall."


def _check_bash() -> tuple[bool, str, str]:
    path = shutil.which("bash")
    if path:
        return True, f"bash found at {path}", ""
    return False, "bash not found", "Install bash (for example: sudo apt install bash)."


def _check_prompt_toolkit() -> tuple[bool, str, str]:
    try:
        import prompt_toolkit
    except ImportError:
        return False, "prompt_toolkit is not installed", "Install smartsh again: curl -fsSL https://raw.githubusercontent.com/NikhByte/lazyterminal/main/get.sh | sh"
    return True, f"prompt_toolkit {prompt_toolkit.__version__}", ""


def _check_path() -> tuple[bool, str, str]:
    launcher = shutil.which("smartsh")
    if launcher:
        return True, f"smartsh launcher on PATH ({launcher})", ""
    local_bin = Path.home() / ".local" / "bin"
    if str(local_bin) in os.environ.get("PATH", "").split(os.pathsep):
        return True, "~/.local/bin is on PATH", ""
    return (
        False,
        "~/.local/bin is not on PATH, so `smartsh` may not be found in new terminals",
        'Add this line to ~/.bashrc, then open a new terminal: export PATH="$HOME/.local/bin:$PATH"',
    )


def _check_tty() -> tuple[bool, str, str]:
    if sys.stdin.isatty() and sys.stdout.isatty():
        return True, "running in an interactive terminal", ""
    return False, "not running in an interactive terminal", "Run smartsh from a normal terminal window."


def _check_config() -> tuple[bool, str, str]:
    """Inspect the config without loading defaults or rewriting the file."""
    path = config.CONFIG_PATH
    repair = f"Back up {path}, then fix it as a UTF-8 JSON object."
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True, "config.json not created yet (defaults will be used)", ""
    except json.JSONDecodeError as error:
        return False, f"config.json has invalid JSON at line {error.lineno}, column {error.colno}", repair
    except UnicodeDecodeError:
        return False, "config.json is not valid UTF-8", repair
    except OSError:
        return False, "config.json is unreadable", f"Check permissions and file type at {path}."
    if not isinstance(loaded, dict):
        return False, "config.json must contain a JSON object", repair
    return True, "config.json is valid", ""


CHECKS = (_check_python, _check_bash, _check_prompt_toolkit, _check_path, _check_config, _check_tty)


def run_checks() -> list[tuple[bool, str, str]]:
    return [check() for check in CHECKS]


def main() -> int:
    print(f"lazyterminal {__version__} doctor")
    results = run_checks()
    for ok, message, fix in results:
        print(f"  [{'ok' if ok else '!!'}] {message}")
        if not ok and fix:
            print(f"       fix: {fix}")
    failed = sum(1 for ok, _, _ in results if not ok)
    if failed:
        print(f"{failed} problem(s) found.")
        return 1
    print("All good. Run `smartsh` to start.")
    return 0
