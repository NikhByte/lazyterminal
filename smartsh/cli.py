"""Command-line entry point for `smartsh` and `lazyterminal`."""

from __future__ import annotations

import sys

from . import __version__

USAGE = """usage: smartsh [--help] [--version] [doctor]

  (no arguments)   start the shell
  doctor           check Python, bash and PATH, and print a fix for each problem
  --version        print the version
"""


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        from .shell import main as run_shell

        return run_shell()
    if args[0] in {"-h", "--help", "help"}:
        print(USAGE, end="")
        return 0
    if args[0] in {"-V", "--version", "version"}:
        print(f"lazyterminal {__version__}")
        return 0
    if args[0] == "doctor":
        from .doctor import main as run_doctor

        return run_doctor()
    print(f"smartsh: unknown option '{args[0]}'\n", file=sys.stderr)
    print(USAGE, end="", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
