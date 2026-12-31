"""Interactive smart shell with completion menus and autocorrect."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import threading
import time
import difflib
from pathlib import Path
from typing import Callable

from prompt_toolkit import PromptSession, prompt
from prompt_toolkit.application import get_app
from prompt_toolkit.auto_suggest import AutoSuggest, AutoSuggestFromHistory, Suggestion
from prompt_toolkit.completion import Completer, Completion, PathCompleter
from prompt_toolkit.filters import Condition
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.shortcuts import confirm

from .autocorrect import is_guess, maybe_autocorrect
from .checks import find_warnings, health
from .config import CONFIG_PATH, ensure_config, load_config
from .errors import explain_error_output
from .explain import explain_failure
from .preview import preview
from .project import ProjectCache
from . import complete, dirs, fixes, header, history, howto, leaks, look, moves, notice, runner, saved, search, stats, trash
from . import prompt as glass_prompt
from .defaults import BUILTINS, COMMAND_HINTS, DEFAULT_SENSITIVE_PATTERNS, EVERYDAY
from .flags import MAX_LENGTH, explain_flags
from .personalization import (
    LEARNING_PATH,
    PersonalizationStore,
    discover_path_commands,
    extract_base_command,
    is_sensitive_command,
)
from .private import gives_secret
from .safety import risk_reason, strip_prefixes
from .subcommands import SUBCOMMANDS

HISTORY_PATH = Path.home() / ".local" / "share" / "smartsh" / "history"
WELCOME_MARKER = HISTORY_PATH.parent / "welcome_shown"

WELCOME = """Welcome to smartsh. Three things to know:
  - Ctrl+K searches your commands and recipes.
  - After an error, press the right arrow to take the fix that waits in grey.
  - Type 'help' for the rest, and 'exit' to leave."""

_EXIT = re.compile(r"(?:exit|quit)(?:\s+(\d+))?")
_NEEDS_A_SHELL = re.compile(r"[;&|<>$`(){}*?\[\n]")  # more than a plain `cd folder`

# these change the shell that runs them, which is gone after the line
_LASTS_ONE_LINE = {"export", "alias", "source", ".", "set", "unset", "shopt", "setopt", "fg", "bg", "jobs", "conda", "nvm", "deactivate"}


def _open_quote(line: str) -> bool:
    try:
        shlex.split(line)
    except ValueError:
        return True
    return False


class PrivateHistory(FileHistory):
    """Line history that never writes a sensitive-looking line to disk.

    Such a line can still be recalled with the up arrow until the shell exits: smartsh asks for it twice.
    """

    def __init__(self, filename: str, is_sensitive: Callable[[str], bool]) -> None:
        self._is_sensitive = is_sensitive
        super().__init__(filename)

    def store_string(self, string: str) -> None:
        if not self._is_sensitive(string):
            try:
                super().store_string(string)
            except OSError:  # it cannot be written; the up arrow still knows it
                pass


class SmartCompleter(Completer):
    def __init__(self, shell: "SmartShell") -> None:
        self.shell = shell

    def get_completions(self, document, complete_event):
        typed = document.text_before_cursor
        words, last = complete.split_last(typed)
        whole_lines = bool(words) and (
            (words[0] == "make" and len(words) == 1)
            or (words[0] in {"npm", "pnpm", "yarn", "bun"} and (len(words) == 1 or (len(words) == 2 and words[1] in {"run", "run-script"})))
        )  # npm run dev, make test
        if words and not whole_lines and (last or len(words) > 1 or words[0] not in SUBCOMMANDS):  # `git ` alone: what you use here
            found, length = complete.after_first_word(typed)
            for text, note in found:
                yield Completion(text, start_position=-length, display=os.path.basename(text.rstrip("/")) or text, display_meta=note)
            if found:
                return
        suggestions = self.shell.rank_candidates(typed.strip())
        replace_len = len(typed)  # all of it, trailing space included: "git " + "git status" is one command
        for suggestion in suggestions:
            yield Completion(
                suggestion, start_position=-replace_len, display_meta=self.shell.suggestion_note(suggestion)
            )


class Suggest(AutoSuggest):
    """Grey text after the cursor: the fix that waits after a failure, otherwise a line from the history."""

    def __init__(self, shell: "SmartShell") -> None:
        self.shell, self.past = shell, AutoSuggestFromHistory()

    def get_suggestion(self, buffer, document) -> Suggestion | None:
        waiting = self.shell.waiting
        if waiting and waiting.startswith(document.text) and waiting != document.text:
            return Suggestion(waiting[len(document.text):])
        return self.past.get_suggestion(buffer, document)


class SmartShell:
    def __init__(self, overrides: dict | None = None) -> None:
        self.overrides = dict(overrides or {})
        self.fix_tracker = fixes.FixTracker()
        self.shown_warnings: set = set()  # folder and kind, once per session
        self.next_line = ""  # put on the next prompt, for editing
        self.waiting = ""  # a fix, shown as grey text on the next prompt
        self.theme = look.TERMINAL
        self.readings: header.Readings | None = None  # for the status bar
        self.facts = glass_prompt.Facts()
        self.breathe = False  # an empty line before the next prompt
        self.took = 0.0  # seconds, the last command
        self.last_success = ""  # for `save NAME`
        self.clear_with: str | None = None  # Ctrl+L was pressed, with this on the line
        self.search_query: str | None = None  # Ctrl+K was pressed, with this on the line
        # for `why`: line, exit code, folder, and the error text when that is switched on (never written to disk)
        self.last_failure: tuple[str, int, str, str] | None = None
        self.open_failure: tuple[str, int, str, str] | None = None  # the latest one that did not work since
        self.previous_folder: str | None = None  # for `cd -`
        self.cfg = {**ensure_config(), **self.overrides}
        try:
            HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self.learning_store = PersonalizationStore(
            LEARNING_PATH,
            decay_days=float(self.cfg.get("learning_decay_days", 30)),
        )
        self.last_successful_base: str | None = None
        self.pending_sensitive_confirmation: str | None = None
        self.command_cache = self._build_command_cache()
        self.project_cache = ProjectCache()
        self._folder_sources: dict[str, str] = {}
        self.session: PromptSession[str] = PromptSession(
            history=PrivateHistory(str(HISTORY_PATH), self._is_sensitive),
            auto_suggest=Suggest(self),
            completer=SmartCompleter(self),
            complete_while_typing=Condition(lambda: self.cfg.get("menu_while_typing_enabled", False)),
            reserve_space_for_menu=8,
            key_bindings=self._key_bindings(),
            input_processors=[
                glass_prompt.Glass(
                    lambda: glass_prompt.width_of(self._prompt()),
                    self._on_glass,
                    lambda: glass_prompt.width_of(self._right_prompt()),
                )
            ],
        )

    def _key_bindings(self) -> KeyBindings:
        kb = KeyBindings()

        @kb.add("c-space")
        def _(event) -> None:
            event.app.current_buffer.start_completion(select_first=False)

        @kb.add("c-l")
        def _(event) -> None:
            self.clear_with = event.app.current_buffer.text
            event.app.erase_when_done = True
            event.app.exit(result="")

        # elsewhere on the line Ctrl+K deletes to the end, as in every shell
        @Condition
        def at_the_end() -> bool:
            return self.cfg.get("search_enabled", True) and get_app().current_buffer.document.is_cursor_at_the_end

        @kb.add("c-k", filter=at_the_end)
        def _(event) -> None:
            self.search_query = event.app.current_buffer.text
            event.app.erase_when_done = True
            event.app.exit(result="")

        return kb

    def _build_command_cache(self) -> list[str]:
        commands = set(self.cfg.get("custom_commands", []))
        commands.update(discover_path_commands())
        commands.update(BUILTINS.keys())
        return sorted(commands)

    def folder_suggestions(self, query: str) -> list[tuple[str, str]]:
        """Commands that fit the current folder (package.json scripts, make targets, git ...)."""
        if not self.cfg.get("folder_suggestions_enabled", True):
            return []
        ctx = self.project_cache.get(dirs.current_folder())
        q = query.strip().lower()
        if not q:
            return list(ctx.commands.items())
        starts = [(c, src) for c, src in ctx.commands.items() if c.lower().startswith(q)]
        within = [(c, src) for c, src in ctx.commands.items() if q in c.lower() and not c.lower().startswith(q)]
        return starts + within

    def suggestion_source(self, suggestion: str) -> str | None:
        return self._folder_sources.get(suggestion)

    def suggestion_note(self, suggestion: str) -> str:
        """What the menu says beside a suggestion: what it does, and where it comes from."""
        meaning = COMMAND_HINTS.get(suggestion) or BUILTINS.get(suggestion, "").lower()
        return ", ".join(part for part in (meaning, self.suggestion_source(suggestion)) if part)

    def _tidy(self, query: str, ranked: list[str]) -> list[str]:
        """Keep what continues the typed text, and put everyday commands before obscure ones."""
        q = query.strip().lower()
        starts = [cmd for cmd in ranked if cmd.lower().startswith(q)]
        if q and starts:
            ranked = starts
        elif " " in q:  # nothing continues it: only offer a likely typo fix, `git stauts`
            ranked = [cmd for cmd in ranked if difflib.SequenceMatcher(None, cmd, q).ratio() >= 0.75]
        hints = list(COMMAND_HINTS)

        def place(cmd: str) -> tuple[int, int]:
            if self.learning_store.times_used(cmd):
                return 0, 0
            if cmd in EVERYDAY:
                return 1, EVERYDAY[cmd]
            return (1, len(EVERYDAY) + hints.index(cmd)) if cmd in COMMAND_HINTS else (2, 0)

        return sorted(ranked, key=place)

    def rank_candidates(self, query: str) -> list[str]:
        """What you use in this folder, then the folder's own commands, then everything else ranked."""
        if query.startswith("@") and self.cfg.get("saved_commands_enabled", True):
            self._folder_sources = {f"@{name}": command for name, command in sorted(saved.load().items())}
            return [name for name in self._folder_sources if name.startswith(query.split()[0])]
        top_n = int(self.cfg.get("learning_top_n", 12))
        cwd = dirs.current_folder()
        learning = self.cfg.get("learning_enabled", True)

        sources = {
            cmd: f"used here {count}x"
            for cmd, count in (self.learning_store.used_here(cwd, query) if learning else [])
        }
        for cmd, source in self.folder_suggestions(query):
            sources.setdefault(cmd, source)
        first = list(sources)

        words = query.split()
        tool = words[0] if words else ""
        candidates = [*self.command_cache, *(f"{tool} {name}" for name in sorted(SUBCOMMANDS.get(tool, ())))]
        if learning:
            rest = self.learning_store.rank(
                query=query,
                candidates=[*candidates, *self.learning_store.learned_commands()],
                cwd=cwd,
                previous_base=self.last_successful_base,
                top_n=len(candidates),  # cut after sorting, below
            )
        else:
            rest = [cmd for cmd in candidates if not query or query in cmd]
        rest = self._tidy(query, [cmd for cmd in rest if cmd not in sources])[:top_n]
        for cmd in rest:
            used = self.learning_store.times_used(cmd) if learning else 0
            if used:
                sources[cmd] = f"used {used}x"
        self._folder_sources = sources
        # the menu grows to show everything that fits this folder (up to 20)
        return (first + rest)[: max(top_n, min(len(first), 20))]

    def _describe_folder(self) -> None:
        for fine, text in health(dirs.current_folder()):
            mark = look.paint("ok", "good", self.theme) if fine else look.paint(f"{look.cross()} ", "bad", self.theme)
            print(f"  {mark}  {text}")
        ctx = self.project_cache.get(dirs.current_folder())
        if not self.cfg.get("folder_suggestions_enabled", True):
            print("Folder suggestions are off (folder_suggestions_enabled in the config).")
            return
        if not ctx.commands:
            print("Nothing project-specific found in this folder.")
            return
        print("This folder: " + ", ".join(ctx.kinds))
        print("Suggested first (Ctrl+Space):")
        width = max(len(c) for c in ctx.commands)
        for cmd, src in ctx.commands.items():
            print(f"  {cmd:<{width}}  from {src}")

    @staticmethod
    def _folder() -> str:
        return look.short_folder(dirs.current_folder(), shutil.get_terminal_size().columns)

    def _prompt(self) -> list[tuple[str, str]]:
        failed = self.last_failure is not None and self.last_failure[1] != 130  # Ctrl+C is a choice
        if not self._on_glass():
            return [("class:accent", self._folder()), ("class:bad" if failed else "", f" {look.arrow()} ")]
        shapes = glass_prompt.has_shapes()
        pieces = self.facts.pieces(dirs.current_folder(), shutil.get_terminal_size().columns, shapes)
        if self.cfg.get("header_enabled", False) and len(pieces) > 1 and re.fullmatch(r"\d\d:\d\d", pieces[-1]):
            pieces.pop()  # the status bar has a clock
        return glass_prompt.draw(pieces, failed, shapes)

    def _on_glass(self) -> bool:
        return self.theme == look.WARM and self.cfg.get("glass_prompt_enabled", True)

    def _right_prompt(self) -> list[tuple[str, str]]:
        if not self.cfg.get("command_explain_enabled", True):
            return []
        typed = self.session.default_buffer.text
        if not typed:
            return [("class:dim", "→ take it" if self.waiting else "")]
        return [("class:dim", self._short_command_explanation(typed))]

    def _short_command_explanation(self, line: str) -> str:
        stripped = line.strip()
        if not stripped:
            return ""

        try:
            parts = shlex.split(stripped)
        except ValueError:
            parts = stripped.split()
        if not parts:
            return ""

        first = parts[0]
        second = parts[1] if len(parts) > 1 else ""
        pair = f"{first} {second}".strip()

        if stripped in BUILTINS:
            return BUILTINS[stripped].lower()
        usual = self.learning_store.usual_time(stripped)
        if usual >= 5:
            return f"usually takes {notice.human_time(usual)}"
        # prompt_toolkit hides a hint that would touch the typed text, so fit it into what is left
        room = shutil.get_terminal_size().columns - glass_prompt.width_of(self._prompt()) - len(line) - 3
        flags = explain_flags(stripped, min(room, MAX_LENGTH))
        if flags:
            return flags
        if first.startswith("@"):
            return saved.load().get(first[1:], "no such saved command")
        if first == "how":
            return "find a command in plain words"
        if first == "j":
            return "jump to a folder you use"
        if " ".join(parts[:3]) in COMMAND_HINTS:
            return COMMAND_HINTS[" ".join(parts[:3])]
        if pair in COMMAND_HINTS:
            return COMMAND_HINTS[pair]
        if first in COMMAND_HINTS:
            return COMMAND_HINTS[first]
        return ""  # nothing to say is better than a filler

    def _plain_english_error(self, line: str, returncode: int, folder: str | None = None) -> str:
        return explain_failure(line, returncode, cwd=folder or dirs.current_folder())

    def _plain_english_cd_error(self, target: str, exc: OSError) -> str:
        expanded = os.path.expanduser(target)
        target_path = Path(expanded)
        if exc.errno == 2:
            return f"Directory '{target_path}' does not exist from your current location."
        if exc.errno == 13:
            return f"Permission denied for directory '{target_path}'."
        if exc.errno == 20:
            return f"'{target_path}' is not a directory."
        return f"Could not change directory to '{target_path}'."

    @staticmethod
    def _ask(question: str) -> bool:
        """y or n; Ctrl+C and Ctrl+D count as no."""
        try:
            return confirm(question)
        except (KeyboardInterrupt, EOFError):
            return False

    @staticmethod
    def _ask_text(label: str) -> str:
        try:
            return prompt(label, completer=PathCompleter(expanduser=True), complete_while_typing=False)
        except (KeyboardInterrupt, EOFError):
            return ""

    def _change_folder(self, folder: str) -> None:
        before = dirs.current_folder()
        os.chdir(folder if os.path.isdir(before) else os.path.normpath(os.path.join(before, folder)))
        self.previous_folder = before
        os.environ["PWD"] = os.getcwd()  # what is left of it when the folder is deleted
        if self.cfg.get("folder_jump_enabled", True):
            dirs.add_folder(dirs.current_folder())

    def _follow(self, folder: str) -> None:
        """Go where a line such as `cd build && make` ended up."""
        if folder and folder != dirs.current_folder():
            try:
                self._change_folder(folder)
            except OSError:
                pass

    def _jump(self, words: list[str]) -> None:
        found = dirs.find_folder(words, cwd=dirs.current_folder())
        if not found:
            print(f"j: no visited folder matches '{' '.join(words)}'" if words else "j: say part of its name: j api")
            return
        try:
            self._change_folder(found)
            print(found)
        except OSError as exc:
            print(f"j: {exc}")

    def _run_builtin(self, line: str) -> bool:
        if line == "help":
            print("smartsh built-ins:")
            for cmd, desc in BUILTINS.items():
                print(f"  {cmd:24} {desc}")
            return True
        words = line.split()
        if words[:1] == ["save"] or words[:2] == ["smartsh", "save"]:
            self._save(line.split(None, 1 if words[0] == "save" else 2)[1:])
            return True
        if line == "why":
            self._why()
            return True
        if line == "undo":
            trash.undo()
            return True
        if words[:1] == ["j"]:
            self._jump(words[1:])
            return True
        if words[:2] == ["smartsh", "search"]:
            self._search(" ".join(words[2:]))
            return True
        if words[:2] == ["smartsh", "history"]:
            self._history(" ".join(words[2:]))
            return True
        if words[:1] == ["smartsh"] and words[1:2] and words[1] in {"dirs", "stats", "explain", "doctor", "set", "undo", "trash", "fixes", "theme", "saved", "year"}:
            from .cli import main as cli_main

            rest = line.split(None, 2)[2:]
            try:
                parts = shlex.split(line)[1:]
                if words[1] == "explain" and len(parts) > 2 and not parts[1].isdigit():
                    parts = ["explain", *rest]  # a whole command, with its quotes and pipes as typed
                cli_main(parts)
            except ValueError:  # an open quote in a pasted error message
                cli_main(words[1:])
            if words[1] in {"set", "theme"}:  # takes effect right away in this shell
                self.cfg = {**load_config(), **self.overrides}
                self._use_theme()
            return True
        if line == "smartsh here":
            self._describe_folder()
            return True
        if line == "smartsh config":
            print(str(CONFIG_PATH))
            return True
        if line == "smartsh reload":
            self.cfg = {**load_config(), **self.overrides}
            self.learning_store.decay_days = float(self.cfg.get("learning_decay_days", 30))
            self.command_cache = self._build_command_cache()
            self.session.completer = SmartCompleter(self)
            self._use_theme()
            print("Reloaded config and command cache.")
            return True
        if line == "smartsh learning status":
            stats = self.learning_store.stats()
            print("smartsh learning status:")
            print(f"  enabled:      {self.cfg.get('learning_enabled', True)}")
            print(f"  top_n:        {self.cfg.get('learning_top_n', 12)}")
            print(f"  decay_days:   {self.cfg.get('learning_decay_days', 30)}")
            print(f"  schema:       {stats['schema_version']}")
            print(f"  entries:      {stats['entries']}")
            print(f"  total_events: {stats['total_events']}")
            print(f"  data_file:    {stats['path']}")
            return True
        if line == "smartsh learning reset":
            self.learning_store.reset()
            print("Reset learned command history.")
            return True
        return False

    def _save(self, rest: list[str]) -> None:
        """`save deploy ssh {server}`; without a command, the last one that worked."""
        if not self.cfg.get("saved_commands_enabled", True):
            print(saved.OFF)
            return
        name, _, command = rest[-1].partition(" ") if rest else ("", "", "")
        print(saved.save(name, command or (self.last_success if name else ""), self._denylist()))

    def _search(self, query: str = "", typed: str = "") -> None:
        """`typed` was on the prompt when Ctrl+K was pressed, and returns there when nothing is chosen."""
        if not self.cfg.get("search_enabled", True):
            print(search.OFF)
            return
        fix = None
        if self.open_failure and self.cfg.get("fix_memory_enabled", True):
            line, _, folder, _ = self.open_failure
            known = fixes.best_fix(line, folder, self._denylist())[0]
            fix = (line, known) if known and folder == dirs.current_folder() else None
        past = history.load(dirs.current_folder(), self._denylist(), self.learning_store.data_path)
        self.next_line = search.open_search(search.Finder(dirs.current_folder(), self.cfg, past, fix), query, prompt=self._prompt()) or typed

    def _history(self, query: str) -> None:
        if not self.cfg.get("history_search_enabled", True):
            print(history.OFF)
            return
        past = history.load(dirs.current_folder(), self._denylist(), self.learning_store.data_path)
        if past:
            self.next_line = history.search(past, query, cfg=self.cfg) or ""
        else:
            print(history.EMPTY)

    def _finished(self, line: str, code: int, errors: str = "") -> None:
        """After every command: remember it for `why`, and notice when something fixed an earlier failure."""
        self.last_failure = (line, code, dirs.current_folder(), errors) if code else None
        if not code:
            self.last_success = line
        if code and code != 130:
            self.open_failure = self.last_failure
        elif self.open_failure and self.open_failure[0] == line:
            self.open_failure = None
        if self.cfg.get("fix_memory_enabled", True):
            self.fix_tracker.ran(line, code, dirs.current_folder(), self._denylist())

    def _meaning(self, failure: tuple[str, int, str, str]) -> tuple[str, str]:
        """What a failure means, and what to try when the error text says so."""
        line, code, folder, errors = failure
        found = explain_error_output(errors) if 0 < code < 124 else None  # above that, the code itself says it
        meaning = self._plain_english_error(line, code, folder)
        return found if found and "Did you mean" not in meaning else (meaning, "")

    def _explain_last(self, asked: bool = False) -> None:
        if not self.last_failure:
            return
        line, _, folder, _ = self.last_failure
        meaning, advice = self._meaning(self.last_failure)
        rows = [[("bad", look.cross()), ("", f" {meaning}")]]
        meant = meaning.partition("Did you mean: ")[2]
        fix, worked = fixes.best_fix(line, folder, self._denylist()) if self.cfg.get("fix_memory_enabled", True) else ("", 0)
        if not asked and not fix and not advice and meaning.startswith("Command failed with exit code"):
            self.waiting = ""
            return  # the red arrow says that already
        if advice and worked < 2:  # what worked here before beats general advice
            rows.append([("dim", f"  Try: {advice}")])
        if fix:
            rows.append([("dim", f"  {fix} fixed this here {worked} times" if worked > 1 else f"  This may help: {fix}")])
            reason = risk_reason(fix)
            if reason:
                rows.append([("", f"  Careful with that one: {reason}.")])
        print()
        print("\n".join(look.card(rows, self.theme, notice.human_time(self.took) if self.took >= 1 else "")))
        self.waiting = "" if "\n" in fix else fix or meant  # on the next prompt, never run by itself
        if not self._on_glass():
            print()

    def _use_theme(self) -> None:
        """Also after `smartsh theme`. The terminal gets its own colours back in run()."""
        theme = look.pick(self.cfg.get("theme"))
        if theme != self.theme:
            look.undress(self.theme)
            look.dress(theme)
        self.theme = theme
        self.session.style = look.style(theme)
        self.session.color_depth = look.depth(theme)

    def _why(self) -> None:
        if self.last_failure:
            self._explain_last(asked=True)
        else:
            print("The last command succeeded, so there is nothing to explain.")

    def _how(self, question: str) -> str | None:
        """`how unzip a file`: show the command, fill in the blanks, and return it when the answer is yes."""
        if not question:
            print("Say what you want to do: how unzip a file")
            return None
        return howto.answer(question, print, self._ask_text, self._ask)

    def _remove(self, line: str, removal: trash.Removal) -> bool:
        """rm with undo. Same rules as rm: a folder needs -r, a missing file is an error without -f."""
        ok, paths = True, []
        for path in removal.paths:
            if not os.path.lexists(path):
                if not removal.force:
                    print(f"rm: cannot remove '{path}': No such file or directory")
                    ok = False
            elif os.path.isdir(path) and not os.path.islink(path) and not removal.recursive:
                print(f"rm: '{path}' is a folder. To delete it with everything in it: rm -r {shlex.quote(path)}")
                ok = False
            else:
                paths.append(path)
        moved, failed = trash.move_to_trash(paths) if paths else ([], [])
        if moved:
            print(f"Deleted {moved[0] if len(moved) == 1 else f'{len(moved)} items'}. Type undo to bring it back."
                  .replace("bring it", "bring it" if len(moved) == 1 else "bring them"))
        if failed:
            print(f"Could not keep {', '.join(failed[:3])}{' and more' if len(failed) > 3 else ''} for undo.")
            if self._ask("Delete for good?"):
                flags = ["-r"] * removal.recursive + ["-f"] * removal.force
                ok = subprocess.run(["rm", *flags, "--", *failed], check=False).returncode == 0 and ok
            else:
                ok = False
        if ok:
            self._record_learning(line)
        self._finished(line, 0 if ok else 1)
        trash.purge(float(self.cfg.get("trash_days", 30)))
        return ok

    def _should_learn(self, line: str) -> bool:
        if not self.cfg.get("learning_enabled", True):
            return False
        return not self._is_sensitive(line)

    def _denylist(self) -> list[str]:
        patterns = self.cfg.get("learning_denylist_patterns", [])
        return patterns if isinstance(patterns, list) else []

    def _is_sensitive(self, line: str) -> bool:
        return is_sensitive_command(line, self._denylist())

    def _gives_secret(self, line: str) -> bool:
        """Worth a question: a secret written out, or a pattern that you added yourself. The words alone are not:
        `git grep password` runs at once, and is still kept out of the saved files."""
        own = [p for p in self._denylist() if p not in DEFAULT_SENSITIVE_PATTERNS]
        return gives_secret(line) or is_sensitive_command(line, own)

    def _handle_sensitive_guard(self, line: str) -> bool:
        if not self._gives_secret(line):
            self.pending_sensitive_confirmation = None
            return True

        if self.pending_sensitive_confirmation == line:
            ok = self._ask("Sensitive-looking command detected. Continue?")
            self.pending_sensitive_confirmation = None
            if ok:
                return True
            print("Command canceled.")
            return False

        print("Blocked sensitive command. Run the same command again to confirm.")
        self.pending_sensitive_confirmation = line
        return False

    def _record_learning(self, line: str, seconds: float = 0.0) -> None:
        if not self._should_learn(line):
            return
        self.learning_store.record_success(
            line=line,
            cwd=dirs.current_folder(),
            previous_base=self.last_successful_base,
            seconds=seconds,
        )
        self.last_successful_base = extract_base_command(line)

    def _cd_suggestions(self, target: str) -> list[str]:
        expanded = os.path.expanduser(target)
        target_path = Path(expanded)

        if target_path.is_absolute():
            parent = target_path.parent
            needle = target_path.name
        else:
            relative = Path(expanded)
            parent = (Path(dirs.current_folder()) / relative).parent
            needle = relative.name

        if not parent.is_dir() or not needle:
            return []

        try:
            candidates = [entry.name for entry in parent.iterdir() if entry.is_dir()]
        except OSError:  # a folder that may be entered but not listed
            return []
        return difflib.get_close_matches(needle, candidates, n=5, cutoff=0.5)

    def _cd(self, line: str, target: str) -> bool:
        back = target == "-"
        if back:
            if not self.previous_folder:
                return self._cd_failed(line, "There is no previous folder yet.")
            target = self.previous_folder
        folder = os.path.expanduser(target)
        try:
            self._change_folder(folder)
        except OSError as exc:
            if not self.cfg.get("error_explain_enabled", True):
                print(f"cd: {exc}")
                self._finished(line, 1)
                return False
            similar = self._cd_suggestions(folder)
            meaning = self._plain_english_cd_error(folder, exc)
            parent = os.path.dirname(folder.rstrip("/"))
            if len(similar) != 1:
                return self._cd_failed(line, meaning, f"Similar: {', '.join(similar)}" if similar else "")
            meant = os.path.join(parent, similar[0])
            if self.cfg.get("confirm_guesses", True) and not self._ask(f"{meaning} Did you mean: cd {shlex.quote(meant)}"):
                self._finished(line, 1)
                return False
            return self._cd(f"cd {shlex.quote(meant)}", meant)
        if back:
            print(dirs.current_folder())
        self._record_learning(line)
        self._finished(line, 0)
        return True

    def _cd_failed(self, line: str, meaning: str, advice: str = "") -> bool:
        rows = [[("bad", look.cross()), ("", f" {meaning}")]] + ([[("dim", f"  {advice}")]] if advice else [])
        print("\n".join(look.card(rows, self.theme)))
        self._finished(line, 1)
        return False

    def _run_external(self, line: str) -> bool:
        try:
            parts = shlex.split(line)
        except ValueError:  # an open quote: the shell says what is wrong
            parts = line.split()
        if not parts:
            return False

        if parts[0] == "cd" and not _NEEDS_A_SHELL.search(line) and len(parts) <= 2 and not _open_quote(line):
            return self._cd(line, parts[1] if len(parts) > 1 else str(Path.home()))

        if self.cfg.get("undo_enabled", True) and os.path.isdir(dirs.current_folder()) and trash.uses_rm(line):
            removal = trash.parse_rm(line)
            if removal:
                return self._remove(line, removal)
            print("Note: undo does not cover this line.")

        if self.cfg.get("project_checks_enabled", True):
            for warning in find_warnings(line, dirs.current_folder(), self.shown_warnings):
                print(f"Heads up: {warning}")

        if parts[0] in _LASTS_ONE_LINE and "forgotten" not in self.shown_warnings:
            self.shown_warnings.add("forgotten")
            print(f"Note: every line here runs in a new shell, so `{parts[0]}` has no effect on the next one. "
                  "In bash, zsh or fish, `eval \"$(smartsh init bash)\"` gives you smartsh's help without that limit.")

        shell = next((s for s in (os.environ.get("SHELL"), "/bin/bash") if s and shutil.which(s)), "/bin/sh")
        change = moves.begin(line) if self.cfg.get("undo_enabled", True) else None
        started = time.monotonic()
        own_colours = look.fills_the_window(strip_prefixes(parts)[0])
        if own_colours:
            look.undress(self.theme)
        try:
            code, errors, folder = runner.run_and_follow(shell, line, self.cfg.get("error_reading_enabled", False))
        finally:
            if own_colours:
                look.dress(self.theme)
        seconds = self.took = time.monotonic() - started
        replaced = moves.finish(change) if change else 0
        if change:
            trash.purge(float(self.cfg.get("trash_days", 30)))
        if replaced:
            print(f"Replaced {replaced} file{'' if replaced == 1 else 's'}. Type undo to take it back.")
        long_enough = seconds >= float(self.cfg.get("notice_seconds", 20))
        if self.cfg.get("notice_enabled", True) and long_enough and code != 130 and not notice.is_yours(line):
            notice.finished(line, seconds, code)
        self._finished(line, code, errors)
        self._follow(folder)
        if code == 0:
            self._record_learning(line, 0.0 if notice.is_yours(line) else seconds)
            return True
        if code == 130:  # Ctrl+C is a choice, not a failure
            print()
        else:
            stats.record("failed", stats.command_label(line), self.cfg)
        if self.cfg.get("error_explain_enabled", True) and code != 130:
            self._explain_last()
        return False

    def _show_banner(self) -> None:
        if WELCOME_MARKER.exists():
            print("smartsh: Ctrl+K searches, Tab suggests, help lists the rest.")
            return
        print(WELCOME)
        try:
            WELCOME_MARKER.parent.mkdir(parents=True, exist_ok=True)
            WELCOME_MARKER.touch()
        except OSError:
            pass

    def run(self) -> int:
        def stop(number: int, _) -> None:  # so that the colours are given back below
            raise SystemExit(128 + number)

        if threading.current_thread() is threading.main_thread():
            for number in (signal.SIGTERM, signal.SIGHUP):
                signal.signal(number, stop)
        self._use_theme()
        try:
            return self._loop()
        finally:
            look.undress(self.theme)
            self.theme = look.TERMINAL

    def _status_bar(self) -> list[tuple[str, str]]:
        self.readings = self.readings or header.Readings()
        return header.toolbar(self.readings, shutil.get_terminal_size().columns, self.theme == look.WARM)

    def _at_the_prompt(self) -> None:
        if self.waiting and not self.session.default_buffer.text:
            self.session.default_buffer.suggestion = Suggestion(self.waiting)
        if self._on_glass():
            self.facts.look_again(dirs.current_folder(), self.session.app.invalidate)

    def _loop(self) -> int:
        self._show_banner()
        self.breathe = self._on_glass()
        while True:
            try:
                ready, self.next_line = self.next_line, ""
                if self.breathe:
                    print()
                self.breathe = False
                bar = self.cfg.get("header_enabled", False)
                line = self.session.prompt(
                    self._prompt, rprompt=self._right_prompt, default=ready, pre_run=self._at_the_prompt,  # type: ignore[arg-type]
                    bottom_toolbar=self._status_bar if bar else "", refresh_interval=1 if bar else 0,  # type: ignore[arg-type]
                ).strip()
                if self.clear_with is not None:
                    self.next_line, self.clear_with = self.clear_with, None
                    self.session.app.erase_when_done = False
                    print("\x1b[H\x1b[2J", end="", flush=True)
                    continue
                if self.search_query is not None:
                    typed, self.search_query = self.search_query, None
                    self.session.app.erase_when_done = False
                    self._search(typed.strip(), typed)
                    continue
                self.waiting = ""
                self.breathe = bool(line) and self._on_glass()
            except KeyboardInterrupt:
                print("Use 'exit' to quit.")
                continue
            except EOFError:
                print()
                return 0

            if not line:
                continue
            leave = _EXIT.fullmatch(line)
            if leave:
                return int(leave[1] or 0) % 256

            if line == "how" or line.startswith("how "):
                picked = self._how(line[4:].strip())
                if not picked:
                    continue
                line = picked  # goes through the same checks as a typed line
                self.session.history.append_string(line)

            if line.startswith("@") and self.cfg.get("saved_commands_enabled", True):
                command, problem = saved.expand(line, self._ask_text)
                if not command:
                    print(problem or "Stopped.")
                    continue
                print(f"  {command}")
                line = command  # goes through the same checks as a typed line

            # built-ins first, so autocorrect never touches them
            if self._run_builtin(line):
                continue

            if self.cfg.get("autocorrect_enabled", True):
                corrected, reason = maybe_autocorrect(
                    line,
                    self.cfg.get("typo_map", {}),
                    self.command_cache,
                    float(self.cfg.get("autocorrect_threshold", 0.78)),
                )
                if corrected != line and is_guess(reason) and self.cfg.get("confirm_guesses", True):
                    if self._ask(f"Did you mean: {corrected}"):
                        stats.record("fixed", stats.fix_label(line, corrected), self.cfg)
                        line = corrected
                    # otherwise run what was typed: it may be an alias or function we cannot see
                elif corrected != line:
                    print(f"autocorrect [{reason}]: {line} -> {corrected}")
                    stats.record("fixed", stats.fix_label(line, corrected), self.cfg)
                    line = corrected

            reason = risk_reason(line) if self.cfg.get("confirm_dangerous", True) else None
            if reason:
                print(f"Careful: {reason}.")
                affected = preview(line) if self.cfg.get("damage_preview_enabled", True) else None
                if affected:
                    print(f"This affects: {affected}")
                if not self._ask("Run it anyway?"):
                    print("Command canceled.")
                    stats.record("stopped", stats.command_label(line), self.cfg)
                    continue

            if self.cfg.get("secret_check_enabled", True):
                found = leaks.find(line, dirs.current_folder())
                if found:
                    print("Careful: this commit would save something private in git.")
                    for text in found[:5]:
                        print(f"  {text}")
                    if len(found) > 5:
                        print(f"  and {len(found) - 5} more")
                    if not self._ask("Commit it anyway?"):
                        print("Command canceled.")
                        stats.record("stopped", stats.command_label(line), self.cfg)
                        continue

            if not self._handle_sensitive_guard(line):
                continue

            if self._run_builtin(line):
                continue

            self._run_external(line)


def main(overrides: dict | None = None) -> int:
    shell = SmartShell(overrides=overrides)
    return shell.run()


if __name__ == "__main__":
    raise SystemExit(main())
