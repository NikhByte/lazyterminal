"""A line of warning before a project command that is likely to fail.

  node_modules is missing before a script runs       .env is missing but .env.example exists
  the project has a .venv that is not in use         the port is already taken

It never blocks and only reads small files, plus one connection attempt to this computer for the port.
Each warning is given once per folder and session.
"""

from __future__ import annotations

import json
import os
import re
import socket
import sys
from pathlib import Path

from .project import env_example, package_manager
from .safety import split_commands, strip_prefixes

_NODE = {"npm", "pnpm", "yarn", "bun"}
# for these, `yarn dev` runs a script without the word run; the listed words are their own commands
_NODE_OWN = set(
    "add install i ci remove rm uninstall un update up upgrade init create link unlink publish pack audit outdated why "
    "info list ls config cache help version login logout exec dlx x import store dedupe prune set patch rebuild global "
    "workspace workspaces plugin bin node env setup root fetch".split()
)
_NODE_ELSEWHERE = ("--prefix", "-C", "--cwd", "--dir", "-w", "--workspace", "--filter", "-F", "-r", "--recursive", "-g")
_RUNNERS = {"python", "python3", "node", "deno", "make", "flask", "uvicorn", "gunicorn", "nodemon", "ts-node", "pytest"}
_RUN_PAIRS = {("docker", "compose"), ("cargo", "run"), ("go", "run"), ("uv", "run"), ("poetry", "run"), ("pipenv", "run")}
_NOT_A_RUN = {"--version", "-V", "--help", "-h", "-c", "-m"}
_CHANGES_PLACE = {"cd", "pushd", "source", ".", "eval"}

# servers whose --port / -p is the port they listen on (for ssh, psql or curl it is somebody else's)
_SERVERS = {
    "next", "vite", "uvicorn", "hypercorn", "flask", "serve", "http-server", "ng", "astro", "nuxt", "nuxi", "webpack",
    "webpack-dev-server", "react-scripts", "remix", "rails", "gatsby", "storybook", "live-server", "json-server",
}
_PORT_OPTION = re.compile(r"(?:^|\s)(?:--port[= ]|-p[= ]?)(\d{2,5})(?=\s|$)")
_PORT_VARIABLE = re.compile(r"(?:^|\s)PORT=(\d{2,5})(?=\s|$)")


def _package_root(folder: Path) -> Path | None:
    return next((f for f in (folder, *folder.parents) if (f / "package.json").is_file()), None)


def _read_package(root: Path) -> dict:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _script_name(words: list[str], package: dict) -> str | None:
    """The package.json script that `npm start`, `pnpm run dev` or `yarn dev` runs."""
    args = [w for w in words[1:] if not w.startswith("-")]
    if words[0] not in _NODE or not args or any(w.split("=")[0] in _NODE_ELSEWHERE for w in words[1:]):
        return None
    scripts = package.get("scripts")
    scripts = scripts if isinstance(scripts, dict) else {}
    if args[0] in {"run", "run-script"}:
        name = args[1] if len(args) > 1 else ""
    elif words[0] == "npm":
        name = {"t": "test", "tst": "test"}.get(args[0], args[0]) if args[0] in {"start", "test", "t", "tst", "stop"} else ""
    elif words[0] == "bun" or args[0] in _NODE_OWN:
        name = ""  # `bun test` and `bun file.ts` are not scripts
    else:
        name = args[0]
    return name if name in scripts else None


def _check_node_modules(root: Path, package: dict, line: str) -> str | None:
    needs = any(isinstance(package.get(key), dict) and package[key] for key in ("dependencies", "devDependencies"))
    if not needs or (root / ".pnp.cjs").exists() or any((f / "node_modules").is_dir() for f in (root, *root.parents)):
        return None
    return f"node_modules is missing, so {line} will likely fail. Install first: {package_manager(root)} install"


def _check_env(folder: Path) -> str | None:
    example = env_example(folder)
    if not example or (folder / ".env.local").exists():
        return None
    return f".env is missing, but {example} exists. To start from it: cp {example} .env"


def _check_venv(words: list[str], folder: Path) -> str | None:
    tool, args = words[0], words[1:]
    if "/" in tool or args[:2] in (["-m", "venv"], ["-m", "virtualenv"]) or {"--version", "-V", "--help", "-h"} & set(args):
        return None
    if tool in {"python", "python3"} and not args:
        return None
    venv = next((name for name in (".venv", "venv") if (folder / name / "bin" / "python").exists()), None)
    if not venv or not (folder / venv / "bin" / tool).exists():
        return None
    active = os.environ.get("VIRTUAL_ENV", "")
    if active and os.path.realpath(active) == os.path.realpath(folder / venv):
        return None
    if os.environ.get("CONDA_DEFAULT_ENV", "base") != "base":
        return None  # another environment was chosen on purpose
    return f"this project's {venv} is not active, so {tool} is another one. To use the project's: {venv}/bin/{tool}"


def _known_port(words: list[str], assignments: list[str], script: str) -> int | None:
    """The port, only when the command or its script says so, or the tool always uses the same one."""
    text = " ".join(words)
    tool = words[0].rsplit("/", 1)[-1]
    found = None
    if tool in {"python", "python3"} and words[1:3] == ["-m", "http.server"]:
        found = next((w for w in words[3:] if w.isdigit()), "8000")
    elif "runserver" in words:
        last = words[-1] if words[-1] != "runserver" and not words[-1].startswith("-") else "8000"
        found = last.rsplit(":", 1)[-1]
    elif (tool == "npx" and len(words) > 1 and words[1] in _SERVERS) or tool in _SERVERS:
        found = _first(_PORT_OPTION, text)
    elif script:
        servers = [w for w in split_commands(script) if (strip_prefixes(w)[0] or [""])[0] in _SERVERS]
        passed_on = text.partition(" -- ")[2] if tool == "npm" else text
        if servers:
            found = _first(_PORT_OPTION, " " + passed_on) or _first(_PORT_OPTION, " ".join(servers[0]))
        found = found or _first(_PORT_VARIABLE, " ".join(assignments)) or _first(_PORT_VARIABLE, script)
    return int(found) if found and found.isdigit() and 0 < int(found) < 65536 else None


def _first(pattern: re.Pattern, text: str) -> str | None:
    match = pattern.search(text)
    return match[1] if match else None


def port_in_use(port: int) -> bool:
    """Whether something on this computer answers on the port."""
    for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.03)
                if s.connect_ex((address, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def _check_port(port: int) -> str | None:
    if not port_in_use(port):
        return None
    look = f"lsof -nP -iTCP:{port} -sTCP:LISTEN" if sys.platform == "darwin" else f"ss -ltnp 'sport = :{port}'"
    return f"port {port} is already in use. To see by what: {look}"


def health(folder: str) -> list[tuple[bool, str]]:
    """(fine, text) for each thing that can be said about the project in this folder, for `smartsh here`."""
    here, rows = Path(folder), []
    try:
        root = _package_root(here)
        if root:
            package = _read_package(root)
            if any(isinstance(package.get(key), dict) and package[key] for key in ("dependencies", "devDependencies")):
                missing = _check_node_modules(root, package, "") is not None
                rows.append((not missing, "node_modules missing" if missing else "packages installed"))
            scripts = package.get("scripts")
            for name in ("dev", "start"):
                script = scripts.get(name) if isinstance(scripts, dict) else None
                port = _known_port(["npm", "run", name], [], script) if isinstance(script, str) else None
                if port:
                    used = port_in_use(port)
                    rows.append((not used, f"port {port} {'already in use' if used else 'is free'}"))
                    break
        if (here / ".env").exists():
            rows.append((True, ".env is there"))
        elif _check_env(here):
            rows.append((False, ".env missing"))
        venv = next((name for name in (".venv", "venv") if (here / name / "bin" / "python").exists()), None)
        if venv:
            active = os.environ.get("VIRTUAL_ENV", "")
            fine = bool(active) and os.path.realpath(active) == os.path.realpath(here / venv)
            rows.append((fine, f"{venv} {'active' if fine else 'not active'}"))
    except (OSError, ValueError, RecursionError):
        pass
    return rows


def _runs_the_project(words: list[str]) -> bool:
    if tuple(words[:2]) in _RUN_PAIRS:
        return words[0] != "docker" or "up" in words
    if words[0] in {"python", "python3"}:
        return len(words) > 1 and (not words[1].startswith("-") or (words[1] == "-m" and words[2:3] in (["flask"], ["uvicorn"])))
    return words[0] in _RUNNERS and not _NOT_A_RUN & set(words[1:])


def find_warnings(line: str, folder: str, shown: set[tuple[str, str]]) -> list[str]:
    """New warnings for this line. `shown` remembers what was already said in this session."""
    here, found = Path(folder), []

    def add(place: Path, kind: str, text: str | None) -> None:
        if text and (str(place), kind) not in shown:
            shown.add((str(place), kind))
            found.append(text)

    try:
        for typed in split_commands(line):
            words, _ = strip_prefixes(typed)
            if not words:
                continue
            if words[0] in _CHANGES_PLACE:
                break  # the rest runs somewhere else, or in another environment
            place, script = here, ""
            if words[0] in _NODE:
                root = _package_root(here)
                package = _read_package(root) if root else {}
                name = _script_name(words, package)
                if not root or not name:
                    continue
                place, script = root, str(package["scripts"][name])
                add(place, "node_modules", _check_node_modules(root, package, " ".join(words[:3])))
            else:
                add(place, "venv", _check_venv(words, here))
            if script or _runs_the_project(words):
                add(place, ".env", _check_env(place))
            port = _known_port(words, typed[: len(typed) - len(words)], script)
            if port:
                add(place, f"port {port}", _check_port(port))
    except (OSError, ValueError, RecursionError):
        pass  # a check that cannot be made is no reason to hold up the command
    return found
