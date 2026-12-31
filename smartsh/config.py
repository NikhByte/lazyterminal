"""Configuration loading and persistence for smartsh."""

from __future__ import annotations

import json
import math
import os
import shutil
import sys
from copy import deepcopy
from pathlib import Path
from typing import Callable

from .defaults import COMMON_COMMANDS, DEFAULT_SENSITIVE_PATTERNS, DEFAULT_TYPO_MAP
from .storage import read_json, update_json

CONFIG_DIR = Path.home() / ".config" / "smartsh"
CONFIG_PATH = CONFIG_DIR / "config.json"

_GONE = {"home_enabled", "home_motion_enabled", "fix_memory_in_terminal_enabled"}  # settings that no longer exist
_OLD_TYPOS = {"udate": "update"}  # once a default, and copied into everyone's file


def default_config() -> dict:
    return {
        "autocorrect_enabled": True,
        "autocorrect_threshold": 0.78,
        "confirm_guesses": True,
        "command_explain_enabled": True,
        "error_explain_enabled": True,
        "confirm_dangerous": True,
        "damage_preview_enabled": True,
        "error_reading_enabled": False,
        "fix_memory_enabled": True,
        "terminal_help_enabled": True,
        "project_checks_enabled": True,
        "history_search_enabled": True,
        "notice_enabled": True,
        "notice_seconds": 20,
        "secret_check_enabled": True,
        "saved_commands_enabled": True,
        "glass_prompt_enabled": True,
        "header_enabled": False,
        "search_enabled": True,
        "search_details_enabled": False,
        "menu_while_typing_enabled": False,
        "theme": "warm",
        "undo_enabled": True,
        "trash_days": 30,
        "typo_map": DEFAULT_TYPO_MAP,
        "custom_commands": COMMON_COMMANDS,
        "folder_suggestions_enabled": True,
        "folder_jump_enabled": True,
        "stats_enabled": True,
        "learning_enabled": True,
        "learning_top_n": 12,
        "learning_decay_days": 30,
        "learning_denylist_patterns": DEFAULT_SENSITIVE_PATTERNS,
    }


def _merge_with_defaults(cfg: dict) -> dict:
    merged = deepcopy(default_config())
    for key, value in cfg.items():
        if key not in _GONE:
            merged[key] = value
    if merged["theme"] not in ("warm", "terminal"):
        merged["theme"] = "warm"

    default_typos = deepcopy(default_config()["typo_map"])
    loaded_typos = cfg.get("typo_map", {})
    if isinstance(loaded_typos, dict):
        default_typos.update(loaded_typos)
    merged["typo_map"] = default_typos

    default_patterns = list(default_config()["learning_denylist_patterns"])
    loaded_patterns = cfg.get("learning_denylist_patterns", [])
    if isinstance(loaded_patterns, list):
        for pattern in loaded_patterns:
            if isinstance(pattern, str) and pattern not in default_patterns:
                default_patterns.append(pattern)
    merged["learning_denylist_patterns"] = default_patterns

    return merged


def _changed_only(cfg: dict) -> dict:
    """What the file holds: only what differs from the defaults, so that better defaults reach everyone."""
    kept = {}
    for key, default in default_config().items():
        value = cfg[key]
        if key == "typo_map":
            value = {t: meant for t, meant in value.items() if default.get(t) != meant and _OLD_TYPOS.get(t) != meant}
        elif key == "learning_denylist_patterns":
            value = [pattern for pattern in value if pattern not in default]
        elif value == default:
            continue
        if value or key not in ("typo_map", "learning_denylist_patterns"):
            kept[key] = value
    return {**kept, **{key: value for key, value in cfg.items() if key not in default_config()}}


def _checked(cfg: dict) -> dict:
    """The settings to work with. A value of the wrong kind counts as not set; the file keeps it."""
    good = dict(cfg)
    for key, default in default_config().items():
        value = good.get(key)
        if isinstance(default, bool):
            fine = isinstance(value, (bool, int))
        elif isinstance(default, (int, float)):
            fine = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        else:
            fine = isinstance(value, type(default))
        if not fine:
            good[key] = default
    good["custom_commands"] = [c for c in good["custom_commands"] if isinstance(c, str) and c.strip()]
    good["typo_map"] = {typo: meant for typo, meant in good["typo_map"].items() if isinstance(meant, str) and meant.strip()}
    return good


def change_config(change: Callable[[dict], None]) -> dict:
    """Change the file as it is now, so that two terminals never undo each other's settings."""
    result: dict = {}

    def apply(data: dict) -> None:
        keep_broken()
        merged = _merge_with_defaults(data)
        change(merged)
        data.clear()
        data.update(_changed_only(merged))
        result.update(_merge_with_defaults(data))

    if not update_json(CONFIG_PATH, apply):  # nothing can be written there: go on without
        result = _merge_with_defaults(read_json(CONFIG_PATH))
        change(result)
    return _checked(result)


def ensure_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        return change_config(lambda cfg: None)
    return load_config()


def keep_broken() -> None:
    """Before the file is written again: a copy of it, when it cannot be read as settings."""
    try:
        if isinstance(json.loads(CONFIG_PATH.read_text(encoding="utf-8")), dict):
            return
    except FileNotFoundError:
        return
    except ValueError:  # any other error stops the writing
        pass
    copy = CONFIG_PATH.with_name(CONFIG_PATH.name + ".broken")
    shutil.copyfile(CONFIG_PATH, copy)
    print(f"smartsh: the settings that could not be read are kept in {copy}", file=sys.stderr)


def load_config() -> dict:
    try:
        loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise json.JSONDecodeError("config must be object", "", 0)
        merged = _merge_with_defaults(loaded)
        return _checked(merged) if _changed_only(merged) == loaded else change_config(lambda cfg: None)
    except ValueError as error:  # left as it is, so that it can be put right
        what = f"has a mistake at line {error.lineno}" if isinstance(error, json.JSONDecodeError) else "is not UTF-8 text"
        print(f"smartsh: {CONFIG_PATH} {what}, so the default settings are used.", file=sys.stderr)
        return default_config()
    except OSError:
        return change_config(lambda cfg: None)
