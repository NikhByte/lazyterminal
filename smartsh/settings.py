"""`smartsh set`: turn features on and off without editing the config file."""

from __future__ import annotations

import json
import sys

from . import config

# the on/off keys of config.json, in the order they are listed
SWITCHES = {
    "autocorrect_enabled": "fix typos before they run",
    "confirm_guesses": "ask before running a guessed correction",
    "confirm_dangerous": "ask before risky commands",
    "fix_memory_enabled": "remember what fixed a failed command",
    "fix_memory_in_terminal_enabled": "the same in bash, zsh and fish (in terminals you open from now on)",
    "project_checks_enabled": "warn before a project command that will likely fail",
    "history_search_enabled": "searching past commands with smartsh history",
    "damage_preview_enabled": "say how much a risky rm or git clean would delete",
    "undo_enabled": "keep files deleted with rm, for undo",
    "command_explain_enabled": "show the hint on the right",
    "error_explain_enabled": "explain failed commands",
    "error_reading_enabled": "read the error text of failed commands, for why (experimental)",
    "folder_suggestions_enabled": "suggest the folder's own commands",
    "folder_jump_enabled": "count folders for j",
    "stats_enabled": "count for smartsh stats",
    "learning_enabled": "rank suggestions by what you use",
}
VALUES = {"on": True, "off": False}


def set_main(args: list[str]) -> int:
    cfg = config.ensure_config()
    if not args:
        for name, meaning in SWITCHES.items():
            print(f"  {name:<30} {'on' if cfg.get(name, True) else 'off':<4} {meaning}")
        print("Change one with, for example: smartsh set confirm_guesses off")
        return 0
    if len(args) != 2 or args[0] not in SWITCHES or args[1].lower() not in VALUES:
        if args[0] not in SWITCHES:
            print(f"smartsh: no setting called '{args[0]}'. List them with: smartsh set", file=sys.stderr)
        else:
            print(f"usage: smartsh set {args[0]} on|off", file=sys.stderr)
        return 2
    name, value = args[0], args[1].lower()
    cfg[name] = VALUES[value]
    config.CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    print(f"Turned {value}: {SWITCHES[name]} ({name})")
    return 0
