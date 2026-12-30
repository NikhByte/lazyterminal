#!/usr/bin/env bash
set -euo pipefail

INSTALL_ROOT="${HOME}/.local/share/smartsh"
WRAPPER="${HOME}/.local/bin/smartsh"
LAZY_WRAPPER="${HOME}/.local/bin/lazyterminal"

rm -rf "${INSTALL_ROOT}/venv" "${INSTALL_ROOT}/app"
rm -f "${WRAPPER}"
rm -f "${LAZY_WRAPPER}"

echo "Removed the smartsh program."
echo "Your settings stay in ~/.config/smartsh. Your saved commands, history and the files that undo keeps stay in"
echo "~/.local/share/smartsh. Delete both folders yourself if you no longer want them."
