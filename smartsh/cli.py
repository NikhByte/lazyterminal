"""Command-line entry point for `smartsh` and `lazyterminal`."""

from __future__ import annotations

import sys

from . import __version__

USAGE = """usage: smartsh [--no-explain] [--help] [--version] [command]

  (no arguments)        start the shell
  --no-explain          start the shell without hints or failure explanations (this run only)
  doctor                check Python, bash and PATH, and print a fix for each problem
  init [bash|zsh]       print a snippet for ~/.bashrc or ~/.zshrc that adds typo fixing and `why`
                        to your normal terminal:  eval "$(smartsh init bash)"
  explain CODE [CMD]    explain an exit code, for example: smartsh explain 127 gti
  --version             print the version
"""


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args == ["--no-explain"]:
        from .shell import main as run_shell

        return run_shell(overrides={"command_explain_enabled": False, "error_explain_enabled": False} if args else None)
    if args[0] in {"-h", "--help", "help"}:
        print(USAGE, end="")
        return 0
    if args[0] in {"-V", "--version", "version"}:
        print(f"lazyterminal {__version__}")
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
    if args[0] == "explain":
        from .integration import explain_main

        return explain_main(args[1:])
    print(f"smartsh: unknown option '{args[0]}'\n", file=sys.stderr)
    print(USAGE, end="", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
