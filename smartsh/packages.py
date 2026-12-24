"""How to install a missing program on this system, for programs people commonly miss.

Only programs in the table get a command, because a package is often not named after its program
(`rg` comes from `ripgrep`). A wrong install command is worse than none.
"""

from __future__ import annotations

from shutil import which

# package manager on PATH -> the install command
MANAGERS = [
    ("brew", "brew install"),
    ("apt", "sudo apt install"),
    ("dnf", "sudo dnf install"),
    ("pacman", "sudo pacman -S"),
]

# program -> package, when it has the same name everywhere
_SAME = (
    "bat btop cmake curl fdupes ffmpeg fish fzf git gcc htop jq make ncdu nmap ranger rsync shellcheck "
    "tmux tree unzip vim wget zip zsh"
).split()

# program -> package per manager; a manager that is not named has no simple package
PACKAGES: dict[str, dict[str, str]] = {name: {m: name for m, _ in MANAGERS} for name in _SAME}
PACKAGES.update(
    {
        "rg": {m: "ripgrep" for m, _ in MANAGERS},
        "nvim": {m: "neovim" for m, _ in MANAGERS},
        "convert": {"brew": "imagemagick", "apt": "imagemagick", "dnf": "ImageMagick", "pacman": "imagemagick"},
        "fd": {"brew": "fd", "apt": "fd-find", "dnf": "fd-find", "pacman": "fd"},
        "ag": {
            "brew": "the_silver_searcher",
            "apt": "silversearcher-ag",
            "dnf": "the_silver_searcher",
            "pacman": "the_silver_searcher",
        },
        "gh": {"brew": "gh", "apt": "gh", "dnf": "gh", "pacman": "github-cli"},
        "node": {"brew": "node", "apt": "nodejs", "dnf": "nodejs", "pacman": "nodejs"},
        "npm": {"brew": "node", "apt": "npm", "dnf": "npm", "pacman": "npm"},
        "go": {"brew": "go", "apt": "golang-go", "dnf": "golang", "pacman": "go"},
        "cargo": {"brew": "rust", "apt": "cargo", "dnf": "cargo", "pacman": "rust"},
        "docker": {"apt": "docker.io", "dnf": "docker", "pacman": "docker"},
        "pip3": {"apt": "python3-pip", "dnf": "python3-pip", "pacman": "python-pip"},
        "pipx": {"brew": "pipx", "apt": "pipx", "dnf": "pipx", "pacman": "python-pipx"},
        "sqlite3": {"brew": "sqlite", "apt": "sqlite3", "dnf": "sqlite", "pacman": "sqlite"},
        "psql": {"brew": "libpq", "apt": "postgresql-client", "dnf": "postgresql", "pacman": "postgresql"},
        "dig": {"brew": "bind", "apt": "dnsutils", "dnf": "bind-utils", "pacman": "bind"},
        "netstat": {"apt": "net-tools", "dnf": "net-tools", "pacman": "net-tools"},
        "ifconfig": {"apt": "net-tools", "dnf": "net-tools", "pacman": "net-tools"},
        "g++": {"apt": "g++", "dnf": "gcc-c++", "pacman": "gcc"},
    }
)
# Debian and Ubuntu install these under another name
APT_NAMES = {"bat": "batcat", "fd": "fdfind"}


def known_program(name: str) -> bool:
    return name in PACKAGES


def install_command(name: str) -> str | None:
    """The command that installs `name` here, or None when we are not sure."""
    packages = PACKAGES.get(name)
    if not packages:
        return None
    for manager, command in MANAGERS:
        if which(manager):
            if manager not in packages:
                return None
            note = f"   (the command is then called {APT_NAMES[name]})" if manager == "apt" and name in APT_NAMES else ""
            return f"{command} {packages[manager]}{note}"
    return None
