"""Command-line entry point for `smartsh` and `lazyterminal`."""

from __future__ import annotations

import sys

from . import __version__

USAGE = """usage: smartsh [--no-explain] [--help] [--version] [command]

  (no arguments)        start the shell
  --no-explain          start the shell without hints or failure explanations (this run only)
  doctor                check Python, bash and PATH, and print a fix for each problem
  init [bash|zsh|fish]  print a snippet for your shell's config that adds typo fixing, `why` and `j`
                        to your normal terminal:  eval "$(smartsh init bash)"
                        in fish:                  smartsh init fish | source
  explain CODE [CMD]    explain an exit code, for example: smartsh explain 127 gti
  explain "MESSAGE"     explain an error message (use - to read it from a pipe)
  explain 'COMMAND'     say what each part of a command does, for example: smartsh explain 'ls -la | wc -l'
  how WORDS             find a command in plain words, for example: smartsh how unzip a file
  undo                  take back the last rm, mv or cp in the smartsh shell
  trash [empty]         list what undo can bring back, or delete it for good
  dirs                  list the folders you use most (j NAME jumps to one); dirs reset forgets them
  search [WORDS]        search commands, saved commands and recipes, and print the one you pick
  theme [NAME]          the look: warm, or terminal for your terminal's own colours
  save NAME COMMAND     give a command a short name, with {blanks} if you like
  saved [NAME VALUES]   list your saved commands, or print one filled in; saved remove NAME deletes it
  history [WORDS]       search the commands that worked in the smartsh shell, and print the one you pick
  fixes [reset]         list what fixed failed commands in your folders, or forget it
  stats [DAYS]          what smartsh did for you this week; stats reset forgets it
  year [FILE.svg]       your year on one card, or as a picture to share
  set [NAME on|off]     list the on/off settings, or change one: smartsh set confirm_guesses off
  --version             print the version
"""

# these need the running shell, which answers them itself
_IN_THE_SHELL = {
    "here": ["smartsh here"],
    "config": ["smartsh config"],
    "reload": ["smartsh reload"],
    "learning": ["smartsh learning status", "smartsh learning reset"],
}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args == ["--no-explain"]:
        from .shell import main as run_shell

        return run_shell(overrides={"command_explain_enabled": False, "error_explain_enabled": False} if args else None)
    if args[0] in {"-h", "--help", "help"}:
        print(USAGE, end="")
        return 0
    if args[0] in {"-V", "--version", "version"}:
        print(f"smartsh {__version__}")
        return 0
    if args[0] == "doctor":
        from .doctor import main as run_doctor

        return run_doctor()
    if args[0] == "init":
        from .integration import init_main

        return init_main(args[1:])
    if args[0] == "fix":
        from .integration import fix_main

        return fix_main(args[1:])
    if args[0] == "after":
        from .after import after_main

        return after_main(args[1:])
    if args[0] == "explain":
        from .integration import explain_main

        return explain_main(args[1:])
    if args[0] == "how":
        from .integration import how_main

        return how_main(args[1:])
    if args[0] == "undo":
        if len(args) > 1:
            print("usage: smartsh undo", file=sys.stderr)
            return 2
        from .trash import undo

        return undo()
    if args[0] == "trash":
        from .trash import trash_main

        return trash_main(args[1:])
    if args[0] == "dirs":
        from .dirs import dirs_main

        return dirs_main(args[1:])
    if args[0] == "year":
        from .year import year_main

        return year_main(args[1:])
    if args[0] == "save":
        from .saved import save_main

        return save_main(args[1:])
    if args[0] == "saved":
        from .saved import saved_main

        return saved_main(args[1:])
    if args[0] == "search":
        from .search import search_main

        return search_main(args[1:])
    if args[0] == "theme":
        from .settings import theme_main

        return theme_main(args[1:])
    if args[0] == "history":
        from .history import history_main

        return history_main(args[1:])
    if args[0] == "fixes":
        from .fixes import fixes_main

        return fixes_main(args[1:])
    if args[0] == "stats":
        from .stats import stats_main

        return stats_main(args[1:])
    if args[0] == "set":
        from .settings import set_main

        return set_main(args[1:])
    if args[0] in _IN_THE_SHELL:
        lines = " or ".join(f"`{line}`" for line in _IN_THE_SHELL[args[0]])
        print(f"smartsh: type {lines} inside the smartsh shell. Start it with: smartsh", file=sys.stderr)
        return 2
    print(f"smartsh: unknown {'option' if args[0].startswith('-') else 'command'} '{args[0]}'\n", file=sys.stderr)
    print(USAGE, end="", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
