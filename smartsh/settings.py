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
    "notice_enabled": "tell when a long command has finished",
    "secret_check_enabled": "look for passwords and keys before a git commit",
    "saved_commands_enabled": "saved commands: save NAME COMMAND, then @NAME",
    "glass_prompt_enabled": "the prompt on glass, with git branch, language version and time",
    "header_enabled": "the line at the top with time, processor, memory, network, battery and disk",
    "search_enabled": "the search: Ctrl+K in the smartsh shell, or smartsh search",
    "search_details_enabled": "explain the selected command beside the search (Tab changes it)",
    "menu_while_typing_enabled": "open the menu of suggestions by itself; when off, Tab opens it",
    "damage_preview_enabled": "say how much a risky rm or git clean would delete",
    "undo_enabled": "undo for rm, mv and cp",
    "command_explain_enabled": "show the hint on the right",
    "error_explain_enabled": "explain failed commands",
    "error_reading_enabled": "read the error text of failed commands, for why (experimental)",
    "folder_suggestions_enabled": "suggest the folder's own commands",
    "folder_jump_enabled": "count folders for j",
    "stats_enabled": "count for smartsh stats",
    "learning_enabled": "rank suggestions by what you use",
}
VALUES = {"on": True, "off": False}


def store(name: str, value: object) -> None:
    cfg = config.ensure_config()
    cfg[name] = value
    config.CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def theme_main(args: list[str]) -> int:
    from .look import NAMES, WARM, can_be_warm

    now = config.ensure_config().get("theme")
    if not args:
        for name in NAMES:
            print(f"  {name}{'  (in use)' if name == now else ''}")
        print("Change it with, for example: smartsh theme terminal")
        return 0
    if len(args) != 1 or args[0] not in NAMES:
        print(f"usage: smartsh theme {'|'.join(NAMES)}", file=sys.stderr)
        return 2
    store("theme", args[0])
    print(f"Theme: {args[0]}")
    if args[0] == WARM and not can_be_warm():
        print("This terminal is not known to let a program set its colours, so its own are used here.")
    return 0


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
    store(name, VALUES[value])
    print(f"Turned {value}: {SWITCHES[name]} ({name})")
    return 0
