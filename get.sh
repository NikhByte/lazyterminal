#!/bin/sh
# One-line installer:
#   curl -fsSL https://raw.githubusercontent.com/NikhByte/lazyterminal/main/get.sh | sh
# Needs Python 3.10+. Uses pipx when you have it; otherwise it makes a private Python environment in
# ~/.local/share/smartsh/venv, so nothing touches your system Python and no sudo is needed.
#
# LAZYTERMINAL_SOURCE  what to install (default: the latest code on GitHub)
# LAZYTERMINAL_NO_PIPX set to 1 to skip pipx even when it is installed
set -eu

SOURCE="${LAZYTERMINAL_SOURCE:-https://github.com/NikhByte/lazyterminal/archive/refs/heads/main.tar.gz}"
DATA_DIR="${HOME}/.local/share/smartsh"
VENV_DIR="${DATA_DIR}/venv"
BIN_DIR="${HOME}/.local/bin"

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

command -v python3 >/dev/null 2>&1 || die "python3 is required (3.10 or newer). Install it (on macOS: brew install python) and run this again."
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || die "Python 3.10 or newer is required (found $(python3 --version 2>&1))."

install_with_pipx() {
  say "Installing lazyterminal with pipx..."
  "$@" install --force "$SOURCE"
}

# The version that works now is kept until the new one is in place.
put_back() {
  if [ -d "$VENV_DIR.old" ]; then
    rm -rf "$VENV_DIR"
    mv "$VENV_DIR.old" "$VENV_DIR"
  fi
}

install_with_venv() {
  say "pipx not found, so installing into a private environment: ${VENV_DIR}"
  mkdir -p "$DATA_DIR" "$BIN_DIR"
  put_back  # left by an update that was cut off
  trap put_back EXIT
  trap 'exit 130' INT TERM
  if [ -d "$VENV_DIR" ]; then mv "$VENV_DIR" "$VENV_DIR.old"; fi
  if ! python3 -m venv "$VENV_DIR" >/dev/null 2>&1; then
    rm -rf "$VENV_DIR"
    PYVER="$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
    die "Python cannot create environments here. On Ubuntu or Debian run:  sudo apt install python${PYVER}-venv  (or python3-venv), then run this again."
  fi
  "$VENV_DIR/bin/python" -m pip install --quiet --upgrade pip >/dev/null 2>&1 || true
  "$VENV_DIR/bin/python" -m pip install --quiet "$SOURCE" || die "could not install lazyterminal from $SOURCE"
  rm -rf "$VENV_DIR.old"
  trap - EXIT INT TERM
  ln -sf "$VENV_DIR/bin/smartsh" "$BIN_DIR/smartsh"
  ln -sf "$VENV_DIR/bin/lazyterminal" "$BIN_DIR/lazyterminal"

  case ":${PATH}:" in
    *":${BIN_DIR}:"*) ;;
    *)
      LINE='export PATH="$HOME/.local/bin:$PATH"'
      for RC in "${HOME}/.bashrc" "${HOME}/.zshrc"; do
        if [ -f "$RC" ] && ! grep -qF "$LINE" "$RC"; then
          printf '\n%s\n' "$LINE" >> "$RC"
          say "Added ~/.local/bin to your PATH in $RC"
        fi
      done
      ;;
  esac
}

if [ "${LAZYTERMINAL_NO_PIPX:-0}" != "1" ] && command -v pipx >/dev/null 2>&1; then
  install_with_pipx pipx
  REMOVE="pipx uninstall lazyterminal"
elif [ "${LAZYTERMINAL_NO_PIPX:-0}" != "1" ] && python3 -m pipx --version >/dev/null 2>&1; then
  install_with_pipx python3 -m pipx
  REMOVE="python3 -m pipx uninstall lazyterminal"
else
  install_with_venv
  REMOVE="rm -rf ~/.local/share/smartsh/venv ~/.local/bin/smartsh ~/.local/bin/lazyterminal"
fi

say ""
say "Done. Open a new terminal and run:  smartsh"
say "If something looks wrong, run:      smartsh doctor"
say "To remove it later:                 $REMOVE"
