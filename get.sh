#!/bin/sh
# One-line installer:
#   curl -fsSL https://raw.githubusercontent.com/NikhByte/lazyterminal/main/get.sh | sh
# Installs with pipx, so nothing touches your system Python. Needs Python 3.10+.
set -eu

SOURCE="${LAZYTERMINAL_SOURCE:-git+https://github.com/NikhByte/lazyterminal.git}"

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

command -v python3 >/dev/null 2>&1 || die "python3 is required (3.10 or newer). Install it (on macOS: brew install python) and run this again."
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || die "Python 3.10 or newer is required (found $(python3 --version 2>&1))."

if ! command -v pipx >/dev/null 2>&1; then
  say "pipx not found, installing it for your user..."
  python3 -m pip install --user --quiet pipx 2>/dev/null \
    || die "could not install pipx. Install it with your package manager (Linux: sudo apt install pipx, macOS: brew install pipx) and run this again."
  python3 -m pipx ensurepath >/dev/null 2>&1 || true
  PIPX="python3 -m pipx"
else
  PIPX="pipx"
fi

say "Installing lazyterminal..."
$PIPX install --force "$SOURCE"

say ""
say "Done. Open a new terminal and run:  smartsh"
say "If something looks wrong, run:      smartsh doctor"
