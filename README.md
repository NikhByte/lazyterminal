# smartsh

A small interactive shell for Linux that sits on top of bash. It fixes typos before they run,
suggests commands as you type, and explains in plain English when something fails.

This repo is called `lazyterminal`; the tool is called `smartsh`. The installer also adds a
`lazyterminal` command, which is the same program under a second name.

![smartsh fixing a typo, a mistyped folder, a failed command and showing ranked suggestions](docs/media/demo.gif)

## What it does

- **Autocorrect.** `gti status` runs as `git status`. Unknown command names get fuzzy-matched
  against what is installed. You can add your own corrections in the config.
- **Folder typos.** `cd botcontrl` finds `BotControl` and goes there. With several close matches
  it lists them instead of guessing.
- **Suggestions.** Press `Ctrl+Space` for a menu. Your own history is ranked first, then the rest
  of what is on your `PATH`. Ghost text from history shows as you type.
- **Short explanations.** A one-line hint on the right says what the command you are typing does.
  When a command fails, a line below it says what the exit code means, like "Command not found. Check spelling or install it."
- **A second look at risky commands.** Commands that start like `rm -rf /`, `mkfs`, `dd if=` or `shutdown`,
  and commands containing words like `password`, `token` or `api_key`, are held back the first time. Run the
  exact same line again to confirm.

## Install

Needs Linux or macOS, bash and Python 3.10 or newer.

One line (uses pipx, so it stays out of your system Python):

```bash
curl -fsSL https://raw.githubusercontent.com/NikhByte/lazyterminal/main/get.sh | sh
```

Or, if you already use pipx:

```bash
pipx install git+https://github.com/NikhByte/lazyterminal.git
```

Then open a new terminal and run `smartsh` (or `lazyterminal`, the same program). If something
does not work, run `smartsh doctor`. It checks Python, bash and your `PATH` and prints a fix for
each problem. Type `help` inside for the built-ins, and `exit` to leave.

To remove it: `pipx uninstall lazyterminal`.

### From a clone

```bash
git clone https://github.com/NikhByte/lazyterminal.git
cd lazyterminal
./install.sh
```

This makes a virtualenv in `~/.local/share/smartsh` and puts a `smartsh` launcher (and the
`lazyterminal` alias) in `~/.local/bin`. To remove it, run `./uninstall.sh`.

I use it on Ubuntu 26.04 with bash and Python 3.14. CI runs the tests on Python 3.10 to 3.13 on
Ubuntu and Debian, and on macOS. I have not tried other distributions or shells.

## Use it in your normal terminal

You do not have to switch shells. Add one line to `~/.bashrc` (or `~/.zshrc`):

```bash
eval "$(smartsh init bash)"   # or: eval "$(smartsh init zsh)"
```

Then, in your usual terminal:

- A mistyped command is fixed: `gti status` runs as `git status`. Risky fixes ask first.
- Type `why` after a failed command to get the plain-English explanation.

Typo fixing here works for programs, not for shell built-ins like `cd` (it suggests instead of running).

Prefer quiet? `smartsh --no-explain` starts the shell without hints or failure explanations, for that run only.

## Ranking

Suggestions are ordered by a score made from four parts:

```text
score = 0.55*match + 0.20*frequency + 0.20*recency + 0.05*context
```

- `match`: how well the command fits what you typed (prefix, substring or fuzzy)
- `frequency`: how often you run it, normalised
- `recency`: how recently, with exponential decay set by `learning_decay_days`
- `context`: a small bonus if you run it in this directory or after the previous command

## What it keeps

Everything stays on your machine. There are no network calls and no telemetry.

smartsh learns from commands that succeed and stores them in `~/.local/share/smartsh/learning.json`:
the command, its first word, when it was last used, how often per directory and which command came
before it. Commands that match the denylist patterns are never stored.

```text
smartsh learning status   show what is stored
smartsh learning reset    forget everything it learned
```

If `learning.json` is damaged or from an unknown version, smartsh starts again from safe defaults.

## Config

The file is `~/.config/smartsh/config.json`. Run `smartsh reload` inside the shell after editing.

| Key | Does |
|---|---|
| `autocorrect_enabled`, `autocorrect_threshold` | Turn autocorrect on or off, and how close a fuzzy match must be |
| `typo_map` | Your own fixed corrections, like `"gti": "git"` |
| `command_explain_enabled` | The hint on the right |
| `error_explain_enabled` | The line after a failed command |
| `confirm_dangerous` | The second look at risky commands |
| `custom_commands` | Extra commands to offer in suggestions |
| `learning_enabled`, `learning_top_n`, `learning_decay_days` | How the ranking learns |
| `learning_denylist_patterns` | Commands that are never stored |

## Share it with a friend

```bash
./export_bundle.sh
```

This writes `dist/smartsh_bundle_<date>.tar.gz`. On the other machine, unpack it and run
`./install.sh` from inside the folder.

## Limits

- Failure explanations come from the command name and exit code, not its error text. About twenty
  common cases are specific (git outside a repo, grep with no matches, curl network errors, ssh,
  make, docker, out-of-memory kills, and more). Anything else says "Command failed with exit code N".
- The suggestion menu lists every command on your `PATH`, which can be long.
- It runs commands through bash. Other shells are not supported.

## Tests

```bash
bash tests/smoke_test.sh
```
