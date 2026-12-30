#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_ROOT="${HOME}/.local/share/smartsh"
BIN_DIR="${HOME}/.local/bin"
VENV_DIR="${INSTALL_ROOT}/venv"
WRAPPER="${BIN_DIR}/smartsh"
LAZY_WRAPPER="${BIN_DIR}/lazyterminal"
BASHRC="${HOME}/.bashrc"
ZSHRC="${HOME}/.zshrc"

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
  echo "Python 3.10 or newer is required (found: $(python3 --version 2>/dev/null || echo none))." >&2
  exit 1
fi

mkdir -p "${INSTALL_ROOT}" "${BIN_DIR}" "${HOME}/.config/smartsh"

python3 -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/pip" install --upgrade pip >/dev/null
"${VENV_DIR}/bin/pip" install "${PROJECT_DIR}" >/dev/null
rm -rf "${INSTALL_ROOT}/app"  # where older versions put it

ln -sf "${VENV_DIR}/bin/smartsh" "${WRAPPER}"
ln -sf "${VENV_DIR}/bin/lazyterminal" "${LAZY_WRAPPER}"

if ! grep -q 'export PATH="$HOME/.local/bin:$PATH"' "${BASHRC}" 2>/dev/null; then
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> "${BASHRC}"
fi

if [[ -f "${ZSHRC}" ]]; then
  if ! grep -q 'export PATH="$HOME/.local/bin:$PATH"' "${ZSHRC}" 2>/dev/null; then
    echo 'export PATH="$HOME/.local/bin:$PATH"' >> "${ZSHRC}"
  fi
fi

if [[ -f "${HOME}/.config/smartsh/config.json" ]]; then
  :
else
  "${VENV_DIR}/bin/python" -I -c 'from smartsh.config import ensure_config; ensure_config()'
fi

cat <<'MSG'
Done. For typo fixing and error help in your normal terminal, add one line and open a new terminal:
  bash:  echo 'eval "$(smartsh init bash)"' >> ~/.bashrc
  zsh:   echo 'eval "$(smartsh init zsh)"' >> ~/.zshrc
  fish:  echo 'smartsh init fish | source' >> ~/.config/fish/config.fish

Or run smartsh to use it as a shell of its own. If something looks wrong: smartsh doctor
MSG
