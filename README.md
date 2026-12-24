# smartsh

**Fixes your terminal typos and explains your errors in plain English.**
Use it as a small helper inside the terminal you already have, or as a small shell of its own.

```text
$ gti status
autocorrect [mapped 'gti' -> 'git']: gti -> git
$ curl http://no-such-host.invalid
curl: (6) Could not resolve host: no-such-host.invalid
explain: Could not resolve the host. Check the address and your internet connection.
```

![A terminal session: one line in .bashrc, then gti status is fixed to git status, and why explains a failed curl and a git command run outside a repo](docs/media/demo.gif)

Everything stays on your machine: no network calls, no telemetry, no account.

## Try it in 30 seconds

```bash
curl -fsSL https://raw.githubusercontent.com/NikhByte/lazyterminal/main/get.sh | sh
smartsh
```

Needs Linux or macOS, bash and Python 3.10 or newer. [Other ways to install](#install) are below.
The repo is called `lazyterminal` and the tool is called `smartsh`; the `lazyterminal` command is the
same program under a second name.

## Two ways to use it

**1. Inside your normal terminal.** Nothing to switch. Add one line to `~/.bashrc` (or `~/.zshrc`):

```bash
eval "$(smartsh init bash)"   # or: eval "$(smartsh init zsh)"
```

Mistyped commands are fixed, and `why` explains the last failure.

**2. As its own shell.** Run `smartsh`. You also get suggestions as you type (`Ctrl+Space`),
ghost text from your history, a hint for the command you are typing, and folder-typo fixing for `cd`.

## How it compares

These tools do different jobs, and many people use them together.

| | What it is | Fixes typos | Explains failures | Switch shells? |
|---|---|---|---|---|
| **smartsh** | Helper for bash or zsh, or a small shell of its own | Yes, before the command runs | Yes, in plain English | No for the helper, yes for the shell |
| [thefuck](https://github.com/nvbn/thefuck) | Corrects the previous command when you type its alias | Yes, after a failure | No | No |
| [fish](https://fishshell.com) | A full shell with suggestions and highlighting built in | No | No | Yes, and it is not bash-compatible |
| [zsh-autosuggestions](https://github.com/zsh-users/zsh-autosuggestions) | A zsh plugin that shows ghost text from history | No | No | No, but zsh only |

Pick smartsh if you want typo fixing and plain explanations without changing how your shell works.
Pick fish if you want a whole new shell experience, and thefuck if you want fixes for failures
beyond typos.

## What it does

- **Autocorrect.** `gti status` runs as `git status`. Unknown command names get fuzzy-matched
  against what is installed. You can add your own corrections in the config.
- **Folder typos.** `cd botcontrl` finds `BotControl` and goes there. With several close matches
  it lists them instead of guessing.
- **Folder-aware suggestions.** Inside a project, the menu offers that project's own commands first, each
  labelled with where it came from: your `package.json` scripts (with npm, pnpm, yarn or bun), `make` targets,
  `pytest` and `pip install` for Python, `cargo`, `go`, `docker compose`, and git commands with your current
  branch. Type `smartsh here` to see what it found. Turn it off with `folder_suggestions_enabled` in the config.
- **Suggestions.** Press `Ctrl+Space` for a menu. Your own history is ranked first, then the rest
  of what is on your `PATH`. Ghost text from history shows as you type.
- **Short explanations.** A one-line hint on the right says what the command you are typing does.
  When a command fails, a line below it says what the exit code means, like "Command not found. Check spelling or install it."
- **A second look at risky commands.** Commands that start like `rm -rf /`, `mkfs`, `dd if=` or `shutdown`,
  and commands containing words like `password`, `token` or `api_key`, are held back the first time. Run the
  exact same line again to confirm.

## Install

Needs Linux or macOS, bash and Python 3.10 or newer.

One line. It uses pipx if you have it; if not, it makes its own private Python environment, so it
never touches your system Python and needs no sudo:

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

To remove it: `pipx uninstall lazyterminal` (the installer prints the right command for how it installed).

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

## More on the normal-terminal mode

`smartsh init bash` (or `zsh`) prints a few lines for your rc file. Inside your usual terminal:

- A mistyped command is fixed: `gti status` runs as `git status`. Risky fixes ask first.
- Type `why` after a failed command to get the plain-English explanation.
- It fixes programs, not shell built-ins like `cd` (for those it suggests instead of running).
- Typo fixing in bash needs bash 4 or newer. The bash that ships with macOS is 3.2, where only `why` works. zsh, the default on macOS, works fully; or run `brew install bash`.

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
- The standalone `smartsh` shell is built and tested around bash. In zsh, use `smartsh init zsh` instead. Other shells are not supported.

## Troubleshooting

Run `smartsh doctor` first if it is on your `PATH`—it checks Python, bash, and `PATH` and prints a fix for each issue.

- **`smartsh: command not found` after installing:** Make sure `~/.local/bin` is on your `PATH`. Add `export PATH="$HOME/.local/bin:$PATH"` to `~/.bashrc` (or `~/.zshrc`) and open a new terminal.
- **Python older than 3.10:** `smartsh` requires Python 3.10 or newer. Install a newer Python via your package manager (or `brew install python` on macOS) and reinstall so `smartsh` uses it.
- **`pipx` not found:** Install `pipx` first (`python3 -m pip install --user pipx && python3 -m pipx ensurepath`, or `brew install pipx` on macOS), or use the [from-a-clone `./install.sh`](#from-a-clone) path which creates a local virtualenv without `pipx`.
- **macOS install notes:** Run `pipx ensurepath` and restart your terminal so `~/.local/bin` is picked up. macOS ships with zsh by default; use `eval "$(smartsh init zsh)"` in `~/.zshrc` for the helper mode, or install bash if you want the standalone `smartsh` shell.

## Tests and contributing

```bash
bash tests/smoke_test.sh
```

Want to help? See [CONTRIBUTING.md](CONTRIBUTING.md). There are small, well-described issues
labelled "good first issue".

## License

[MIT](LICENSE).
