"""Folder-aware suggestions: the commands that make sense in the folder you are in.

Looks at a few well-known files in the current folder (and walks up for a git repository) and turns
them into ready-to-run commands, each tagged with where it came from:

  git repository        git status, git pull, git push -u origin <branch>, ...
  package.json          <npm|pnpm|yarn|bun> run <script> for each script, <pm> install
  Python project        pytest and installs, through uv, Poetry, Pipenv or the project's own venv
  Makefile              make <target> for each plain target
  Cargo.toml            cargo build / test / run
  go.mod                go build ./... / go test ./... / go run .
  compose file          docker compose up -d / down / logs -f / ps
  Dockerfile            docker build -t <folder> .
  .env.example          cp .env.example .env, while there is no .env
  *.tf                  terraform plan / init / validate / fmt
  .nvmrc                the Node.js version the project wants (shown by `smartsh here`)

Nothing here runs a command or touches the network: it only reads small files.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

MAX_SCRIPTS = 12
MAX_MAKE_TARGETS = 10
CACHE_SECONDS = 2.0

_MAKE_TARGET = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*:(?!=)")


@dataclass
class ProjectContext:
    kinds: list[str] = field(default_factory=list)
    # command -> where it came from (shown beside the suggestion)
    commands: dict[str, str] = field(default_factory=dict)

    def add(self, command: str, source: str) -> None:
        self.commands.setdefault(command, source)


def _find_git_dir(start: Path) -> Path | None:
    for folder in (start, *start.parents):
        candidate = folder / ".git"
        if candidate.exists():
            return candidate
    return None


def _git_branch(git_path: Path) -> str | None:
    # .git is a file in worktrees and submodules; only read a plain .git folder
    if not git_path.is_dir():
        return None
    try:
        head = (git_path / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if head.startswith("ref: refs/heads/"):
        return head[len("ref: refs/heads/"):]
    return None


def package_manager(folder: Path) -> str:
    if (folder / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (folder / "yarn.lock").exists():
        return "yarn"
    if (folder / "bun.lockb").exists() or (folder / "bun.lock").exists():
        return "bun"
    return "npm"


def env_example(folder: Path) -> str | None:
    """The example to copy, when the folder has one but no .env yet."""
    if (folder / ".env").exists():
        return None
    return next((n for n in (".env.example", ".env.sample", ".env.template") if (folder / n).is_file()), None)


def _add_git(ctx: ProjectContext, folder: Path) -> None:
    git_path = _find_git_dir(folder)
    if git_path is None:
        return
    ctx.kinds.append("git repository")
    src = "git repository"
    for cmd in ("git status", "git pull", "git diff", "git add -A", "git commit -m", "git log --oneline -10"):
        ctx.add(cmd, src)
    branch = _git_branch(git_path)
    if branch:
        ctx.add(f"git push -u origin {branch}", f"git branch {branch}")
    else:
        ctx.add("git push", src)


def _add_node(ctx: ProjectContext, folder: Path) -> None:
    pkg = folder / "package.json"
    if not pkg.is_file():
        return
    pm = package_manager(folder)
    ctx.kinds.append(f"Node.js project ({pm})")
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        data = {}
    scripts = data.get("scripts") if isinstance(data, dict) else None
    if isinstance(scripts, dict):
        for name in list(scripts)[:MAX_SCRIPTS]:
            if isinstance(name, str) and name and not any(ch.isspace() for ch in name):
                ctx.add(f"{pm} run {name}", "package.json")
    ctx.add(f"{pm} install", "package.json")


def _python_runner(folder: Path) -> tuple[str, str, str] | None:
    """(label, install command, run prefix) for projects managed by uv, Poetry or Pipenv."""
    if (folder / "uv.lock").is_file():
        return "uv", "uv sync", "uv run"
    if (folder / "poetry.lock").is_file():
        return "Poetry", "poetry install", "poetry run"
    if (folder / "Pipfile").is_file():
        return "Pipenv", "pipenv install", "pipenv run"
    return None


def _add_python(ctx: ProjectContext, folder: Path) -> None:
    pyproject = (folder / "pyproject.toml").is_file()
    setup = (folder / "setup.py").is_file()
    requirements = (folder / "requirements.txt").is_file()
    has_tests = (folder / "tests").is_dir() or (folder / "test").is_dir()

    runner = _python_runner(folder)
    if runner:
        label, install, run = runner
        ctx.kinds.append(f"Python project ({label})")
        if has_tests:
            ctx.add(f"{run} pytest", "tests folder")
        ctx.add(install, label)
        return
    if not (pyproject or setup or requirements):
        return

    ctx.kinds.append("Python project")
    # each command runs on its own, so use the environment's Python directly instead of activating it
    venv = next((name for name in (".venv", "venv") if (folder / name / "bin" / "python").exists()), None)
    python = f"{venv}/bin/python" if venv else "python3"
    if has_tests:
        ctx.add(f"{python} -m pytest", "tests folder")
    if not venv:
        ctx.add("python3 -m venv .venv", "Python project")
    if requirements:
        ctx.add(f"{python} -m pip install -r requirements.txt", "requirements.txt")
    if pyproject or setup:
        ctx.add(f"{python} -m pip install -e .", "pyproject.toml" if pyproject else "setup.py")


def _add_make(ctx: ProjectContext, folder: Path) -> None:
    makefile = next((folder / n for n in ("Makefile", "makefile", "GNUmakefile") if (folder / n).is_file()), None)
    if makefile is None:
        return
    ctx.kinds.append("Makefile")
    try:
        lines = makefile.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    targets: list[str] = []
    for line in lines:
        m = _MAKE_TARGET.match(line)
        if m and m.group(1) not in targets:
            targets.append(m.group(1))
        if len(targets) >= MAX_MAKE_TARGETS:
            break
    for target in targets:
        ctx.add(f"make {target}", makefile.name)
    if not targets:
        ctx.add("make", makefile.name)


def _add_other(ctx: ProjectContext, folder: Path) -> None:
    if (folder / "Cargo.toml").is_file():
        ctx.kinds.append("Rust project")
        for cmd in ("cargo build", "cargo test", "cargo run"):
            ctx.add(cmd, "Cargo.toml")
    if (folder / "go.mod").is_file():
        ctx.kinds.append("Go module")
        for cmd in ("go build ./...", "go test ./...", "go run ."):
            ctx.add(cmd, "go.mod")
    compose = next(
        (n for n in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml") if (folder / n).is_file()),
        None,
    )
    if compose:
        ctx.kinds.append("Docker Compose")
        for cmd in ("docker compose up -d", "docker compose down", "docker compose logs -f", "docker compose ps"):
            ctx.add(cmd, compose)
    if (folder / "Dockerfile").is_file():
        ctx.kinds.append("Dockerfile")
        tag = re.sub(r"[^a-z0-9_.-]+", "-", folder.name.lower()).strip("-.") or "app"
        ctx.add(f"docker build -t {tag} .", "Dockerfile")


def _add_setup(ctx: ProjectContext, folder: Path) -> None:
    """Things to do before the project runs: the Node.js version it wants, a missing .env, Terraform."""
    for name in (".nvmrc", ".node-version"):
        if (folder / name).is_file():
            wanted = (folder / name).read_text(encoding="utf-8", errors="replace").strip().splitlines()
            if wanted and len(wanted[0]) <= 20:
                ctx.kinds.append(f"wants Node.js {wanted[0]} ({name})")
            break
    example = env_example(folder)
    if example:
        ctx.add(f"cp {example} .env", "no .env yet")
    if any(folder.glob("*.tf")):
        ctx.kinds.append("Terraform")
        for cmd in ("terraform plan", "terraform init", "terraform validate", "terraform fmt"):
            ctx.add(cmd, "*.tf files")


def detect_project(folder: str | Path) -> ProjectContext:
    """Return the project kinds found in `folder` and the commands that fit them."""
    path = Path(folder)
    ctx = ProjectContext()
    try:
        if not path.is_dir():
            return ctx
        for add in (_add_node, _add_python, _add_make, _add_other, _add_setup, _add_git):
            add(ctx, path)
    except OSError:
        # an unreadable folder or file never breaks the shell; it just gets fewer suggestions
        pass
    return ctx


class ProjectCache:
    """detect_project, remembered for a moment per folder, so typing stays fast."""

    def __init__(self, ttl: float = CACHE_SECONDS) -> None:
        self.ttl = ttl
        self._folder: str | None = None
        self._at = 0.0
        self._ctx = ProjectContext()

    def get(self, folder: str) -> ProjectContext:
        now = time.monotonic()
        if folder != self._folder or now - self._at > self.ttl:
            self._ctx = detect_project(folder)
            self._folder, self._at = folder, now
        return self._ctx
