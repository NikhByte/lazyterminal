# Contributing

Thanks for helping. smartsh is a small project (about 8,000 lines of Python), so most changes are small.

## Set up

```bash
git clone https://github.com/NikhByte/lazyterminal.git
cd lazyterminal
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
bash tests/smoke_test.sh
```

All tests should pass before and after your change. CI runs them on Python 3.10 to 3.13, Debian and macOS.
It also runs `ruff check .` (`pip install ruff`), which should find nothing.

## Where things live

| File | What it does |
|---|---|
| `smartsh/defaults.py` | Built-in typo corrections, command hints, risky-command prefixes |
| `smartsh/explain.py` | Plain-English explanations for failed commands |
| `smartsh/autocorrect.py` | Typo fixing |
| `smartsh/subcommands.py` | Second-word typos (`git stauts`) and the known subcommands |
| `smartsh/errors.py` | Error messages `smartsh explain "..."` knows |
| `smartsh/flags.py` | Flag meanings for the hint on the right |
| `smartsh/packages.py` | Install commands for missing programs |
| `smartsh/safety.py` | Which commands ask first, and why |
| `smartsh/private.py` | Passwords and keys in a command, which are never stored |
| `smartsh/checks.py` | Warnings before a project command that will likely fail |
| `smartsh/prompt.py` | The prompt on glass, and what it shows |
| `smartsh/header.py` | The status bar: time, processor, memory, network, battery, disk |
| `smartsh/complete.py` | Tab after the first word: subcommands, files and folders |
| `smartsh/search.py`, `smartsh/look.py` | The search under the prompt and its explanation; colours |
| `smartsh/notice.py` | Telling when a long command has finished |
| `smartsh/leaks.py`, `smartsh/saved.py` | The check for secrets before a commit; saved commands with blanks |
| `smartsh/year.py` | `smartsh year`, the card and the picture |
| `smartsh/history.py` | `smartsh history`, the search in past commands |
| `smartsh/runner.py` | Runs a command for the shell, and reads its error text when that is switched on |
| `smartsh/after.py` | What bash, zsh and fish show after an error |
| `smartsh/fixes.py` | Fix memory: what made a failed command work again |
| `smartsh/preview.py` | What a risky `rm` or `git clean` would delete |
| `smartsh/project.py` | Commands suggested for the current folder |
| `smartsh/dirs.py`, `smartsh/stats.py` | `j` and `smartsh stats` |
| `smartsh/cli.py` | The `smartsh` command: which part answers what |
| `smartsh/config.py`, `smartsh/storage.py` | The settings file; reading and writing the other files safely |
| `smartsh/personalization.py` | Learning which commands you use, and ranking them |
| `smartsh/shell.py` | The interactive shell |
| `smartsh/integration.py` | `smartsh init`, `fix` and `explain` for bash, zsh and fish |
| `smartsh/tasks.py`, `howto.py` | `how`: the list of tasks (one line each, easy to add to) and the search |
| `smartsh/trash.py`, `smartsh/moves.py` | Undo for `rm`, and for `mv` and `cp` |
| `smartsh/parts.py` | `smartsh explain 'whole command'` |
| `smartsh/settings.py` | `smartsh set`, the on/off settings |
| `smartsh/doctor.py` | `smartsh doctor` |
| `tests/` | Unit tests and a smoke test |

## Easy first contributions

- **Add a typo** to `DEFAULT_TYPO_MAP` in `smartsh/defaults.py`.
- **Add a hint** for a tool to `COMMAND_HINTS` in `smartsh/defaults.py`.
- **Add an explanation** for a tool's failures in `smartsh/explain.py`, with a case in `tests/test_cli_doctor.py`.
- **Add an error message** to `smartsh/errors.py`, a **flag** to `smartsh/flags.py` or an **install name** to
  `smartsh/packages.py`, with a case in `tests/test_new_tools.py`.
- Look for issues labelled [good first issue](https://github.com/NikhByte/lazyterminal/labels/good%20first%20issue).

## Ground rules

- **Privacy first.** No network calls and no telemetry. Learned data stays in `~/.local/share/smartsh`.
- **Never run something the user did not type** without asking when it could be risky.
- **Add a test** for behaviour you add or fix.
- **Keep it small.** One change per pull request, with a short description of what and why.
- Say what you tested, and what you could not (for example, a platform you do not have).
