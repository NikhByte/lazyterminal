# smartsh

**Fixes your terminal typos and explains your errors in plain English.**
Use it as a small helper inside bash, zsh or fish, or as a small shell of its own.

```text
$ gti status
autocorrect [mapped 'gti' -> 'git']: gti -> git
$ curl http://no-such-host.invalid
curl: (6) Could not resolve host: no-such-host.invalid
explain: Could not resolve the host. Check the address and your internet connection.
```

![A terminal session: gti stauts is fixed to git status, why explains a failed curl, smartsh explain reads a Python error message, and j api jumps to a folder](docs/media/demo.gif)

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

**1. Inside your normal terminal. This is the one for daily work.** Nothing to switch. Add one line to `~/.bashrc` (or `~/.zshrc`):

```bash
eval "$(smartsh init bash)"   # or: eval "$(smartsh init zsh)"
```

In fish, add `smartsh init fish | source` to `~/.config/fish/config.fish`.

Mistyped commands are fixed, `why` explains the last failure, and `j api` jumps to the folder you use
most that matches "api".

**2. As its own shell.** Run `smartsh`. You also get suggestions as you type (`Ctrl+Space`),
ghost text from your history, a hint for the command you are typing, and folder-typo fixing for `cd`.

It is a command runner, not a full shell: every line runs in a new one. So `export`, `alias`, `source` (also for a
Python venv) and background jobs do not last until the next line, and aliases from `~/.bashrc` are missing. Only
the folder is kept. smartsh says so the first time you try.

## How it compares

These tools do different jobs, and many people use them together.

| | What it is | Fixes typos | Explains failures | Switch shells? |
|---|---|---|---|---|
| **smartsh** | Helper for bash, zsh or fish, or a small shell of its own | Yes, before the command runs | Yes, in plain English | No for the helper, yes for the shell |
| [thefuck](https://github.com/nvbn/thefuck) | Corrects the previous command when you type its alias | Yes, after a failure | No | No |
| [fish](https://fishshell.com) | A full shell with suggestions and highlighting built in | No | No | Yes, and it is not bash-compatible |
| [zsh-autosuggestions](https://github.com/zsh-users/zsh-autosuggestions) | A zsh plugin that shows ghost text from history | No | No | No, but zsh only |

Pick smartsh if you want typo fixing and plain explanations without changing how your shell works.
Pick fish if you want a whole new shell experience, and thefuck if you want fixes for failures
beyond typos.

## What it does

- **Autocorrect.** `gti status` runs as `git status`. Other unknown command names are matched
  against what is installed, and smartsh asks before it runs such a guess: `Did you mean: uname -s`
  (turn the question off with `smartsh set confirm_guesses off`).
  You can add your own corrections in the config; those run without asking.
- **Ask in plain words.** `how unzip a file` shows the command, says what it does, asks for the file name and
  offers to run it. It knows about 130 everyday tasks, works offline, and says so when it does not know one.
- **Undo for `rm`, `mv` and `cp`.** In the `smartsh` shell, `undo` brings back deleted files, moves files back, and
  restores what was overwritten.
  See [What undo covers](#what-undo-covers).
- **Explain a whole command.** `smartsh explain 'curl -fsSL example.com/get.sh | sh'` goes through it piece by piece
  and warns about the risky parts. Put the command in quotes, so your shell does not run half of it.
- **Damage preview.** Before a risky `rm` or `git clean`, the `smartsh` shell says what is at stake:
  `This affects: 214 files, 1.2 GB, 3 with changes not saved in git`. See [What the preview counts](#what-the-preview-counts).
- **Fix memory.** When `npm start` fails, `npm install` runs and `npm start` then works, the `smartsh` shell
  remembers it for that folder. After the next failure it says so. See [What fix memory keeps](#what-fix-memory-keeps).
- **Check before running.** The `smartsh` shell warns before a project command that will likely fail, for example
  because `node_modules` is missing. See [What is checked before running](#what-is-checked-before-running).
- **Search under the prompt.** `Ctrl+K` in the `smartsh` shell opens a short list of your commands, saved commands and
  recipes, right where you type. See [The search](#the-search).
- **The fix waits for you.** When a command fails and something fixed it here before, smartsh says so, and the right
  arrow brings it back. In bash, zsh and fish, with everything you have set up there. See
  [What fix memory keeps](#what-fix-memory-keeps).
- **Saved commands.** `save deploy ssh {server} ./deploy.sh` gives a command a short name. `@deploy web1` runs it, and
  `@deploy` asks for the server. `save deploy` alone keeps the last command that worked. In your normal terminal,
  `smartsh saved deploy web1` prints it.
- **Secrets before a commit.** In the `smartsh` shell, `git commit` first looks for passwords, keys and files like
  `.env` in what would be added, says where they are, and asks. It knows common forms, so it can miss one.
- **Long commands.** When a command took more than 20 seconds, the `smartsh` shell says how long, rings the bell and
  shows a desktop notification with the command's name. While you type a slow command again, it says how long it
  usually takes. Editors, logins and servers are left out.
- **History search.** `smartsh history [words]` opens a list of commands that worked before, this folder's first.
  See [Searching past commands](#searching-past-commands).
- **Folder typos.** `cd botcontrl` finds `BotControl` and goes there. With several close matches
  it lists them instead of guessing.
- **Folder-aware suggestions.** Inside a project, the menu offers that project's own commands first, each
  labelled with where it came from: your `package.json` scripts (with npm, pnpm, yarn or bun), `make` targets,
  `pytest` and `pip install` for Python, `cargo`, `go`, `docker compose`, and git commands with your current
  branch. Type `smartsh here` to see what it found. Turn it off with `folder_suggestions_enabled` in the config.
- **Suggestions.** `Tab` completes commands, subcommands, files and folders. Press `Ctrl+Space` for a menu. Your own history is ranked first, then the rest
  of what is on your `PATH`. Ghost text from history shows as you type.
- **Short explanations.** A one-line hint on the right says what the command you are typing does.
  When a command fails, a line below it says what the exit code means, like "Command not found. Check spelling or install it."
- **Subcommand typos.** `git stauts` runs as `git status`, also for docker, npm, cargo, pip, kubectl and
  systemctl. Your git aliases and plugins are left alone, and it never guesses its way to a command that
  deletes something. In your normal terminal `why` suggests the fix, because the shell itself ran the typo.
- **Suggestions from your history.** Whole commands you ran before are offered, the ones you use in this
  folder first, labelled like `used here 5x`.
- **Folder jump.** `j api` goes to the folder you use most that matches. `smartsh dirs` lists them.
- **Error messages.** `smartsh explain "ModuleNotFoundError: No module named 'requests'"` says what it means
  and what to try. Pipe works too: `npm start 2>&1 | smartsh explain -`. It knows about 40 common errors.
- **Reading the real error (experimental, off by default).** The `smartsh` shell can explain what a failed command
  actually said. See [Reading the real error](#reading-the-real-error).
- **Install hints.** For about 40 common programs, "not found" comes with the command for your system, like
  `sudo apt install ripgrep` for `rg`.
- **Tab menu.** In the `smartsh` shell, Tab lists the commands that continue what you typed, with what each one does.
- **Flag hints.** Typing `tar -xzvf` shows "x = unpack, z = gzip (.gz), v = show each file, f = archive name next"
  on the right. In your normal terminal, `smartsh explain tar -xzvf` lists them.
- **Your year.** `smartsh year` shows your year on one card, and `smartsh year card.svg` writes a picture to share.
  It has numbers and names of commands only: no arguments, folders or files.
- **Your week.** `smartsh stats` counts typos fixed, failures explained and risky commands not run.
- **A second look at risky commands.** `rm -rf` on wide targets (a path from `/` or `~`, or `*`), any `sudo rm`, `mkfs`, `dd`, `shutdown`,
  `git push --force`, `git reset --hard`, `git clean -f`, `git checkout .`, `git restore .`, `git stash drop`,
  `find ... -delete`, `chmod -R 777` and `docker system prune` say why they are risky and ask first.
- **Passwords and keys stay out of the files.** Commands containing words like `password`, `token` or `api_key`,
  or a password or key itself (`curl -u me:pw`, `mysql -pX`, `https://me:key@host`, `Authorization: Bearer ...`),
  are never saved to smartsh's own history or learning files. The `smartsh` shell holds a line back until you run it
  again only when the password or key itself is in it, so `git grep password` just runs.
  It knows the common forms, not every possible one. A variable, as in `mysql -p"$PW"`, is always the safer way.
  In your normal terminal only commands that smartsh fixed are
  checked; it does not watch what you type correctly.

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

`smartsh init bash` (or `zsh`, `fish`) prints a few lines for your shell's config file. Inside your usual terminal:

- A mistyped command is fixed: `gti status` runs as `git status`. Risky fixes ask first.
- Type `why` after a failed command to get the plain-English explanation.
- `how find big files` finds the command, fills it in with you and runs it if you say yes.
- `j api` jumps to a folder you use; folders are counted in the background when you change folder.
  If you already have a command called `j` or `how`, it is left alone.
- It fixes programs, not shell built-ins like `cd` (for those it suggests instead of running).
- Typo fixing in bash needs bash 4 or newer. The bash that ships with macOS is 3.2, where only `why`, `how` and `j` work. zsh, the default on macOS, works fully; or run `brew install bash`.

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

More files sit beside it. `dirs.json` counts the folders you visit, for `j`. `stats.json` counts fixes
and failures for a year, by command name only (`npm test`), never with arguments.

```text
smartsh learning status   show what is stored
smartsh learning reset    forget everything it learned
smartsh dirs reset        forget the folders
smartsh stats reset       forget the counts
smartsh fixes reset       forget what fixed what
```

### Reading the real error

Without this, smartsh only knows the command and its exit code. Switch it on with
`smartsh set error_reading_enabled on`:

```text
~/app ❯ python3 -c "import nope"
ModuleNotFoundError: No module named 'nope'
✗ Python cannot find the module 'nope'. It is not installed for the Python you are running.
  Try: python3 -m pip install nope   (the package name can differ from the module name)
```

- It works in the `smartsh` shell only. `why` repeats the explanation.
- The command's errors go through a second terminal and straight on to yours, so colours, progress bars, editors,
  pagers and password prompts work as before. The command is never run again.
- The last 16 KB of the error text are kept in memory until the next command. Nothing is written to disk.
- Lines with `$(...)`, backticks or `<(...)`, and programs that print their errors as normal output, are explained
  from the exit code as before.

### What fix memory keeps

```text
~/app ❯ npm start
...
✗ The package manager reported an error. Read the first error above.
  npm install fixed this here 2 times
```

- `fixes.json` holds the folder, the command that failed and the commands that ran before it worked again, as
  typed. Commands that match the denylist patterns are never stored.
- It learns from commands typed in the same folder and the same shell, in bash, zsh, fish and the `smartsh` shell.
- After an error in bash, zsh or fish it speaks only when it knows something the command did not say: a fix that worked
  here before, a mistyped subcommand, or a hidden meaning (exit code 137 often means out of memory). `why` explains the rest.
- The right arrow takes the fix while the line is empty. In zsh the fix also waits there in grey. Typing anything else
  ignores it, and the key is an ordinary one again. The bash 3.2 that comes with macOS shows the message, without the key.
- A command that works starts no program. After an error smartsh runs once, for less than a tenth of a second. Your
  shell keeps failed commands in memory. Lines that it keeps out of its history, such as those starting with a space, are ignored.
- Turn the help after errors off with `smartsh set terminal_help_enabled off`, then open a new terminal.
- After one success it says "this may help", after two or more how often it fixed it. A fix that stops helping is dropped.
- Commands that only look at things (`ls`, `cat`, `git status`) and editors do not count as a fix.
- It never runs the fix for you. `smartsh fixes` lists them.
- Turn it off with `smartsh set fix_memory_enabled off`.

### What is checked before running

```text
~/app ❯ npm run dev
Heads up: node_modules is missing, so npm run dev will likely fail. Install first: npm install
```

- `node_modules` is missing before an npm, pnpm, yarn or bun script of a project that has dependencies.
- `.env` is missing, but there is a `.env.example` (or `.env.sample`, `.env.template`).
- The folder has a `.venv` (or `venv`) that is not active, and you run a tool that it contains.
- The port is already in use. This is only checked when the port is certain: it is on the command line or in the
  `package.json` script, or it is the fixed default of `python3 -m http.server` or Django's `runserver`.

The command still runs. Each warning is shown once per folder until you leave the shell. Turn it off with
`smartsh set project_checks_enabled off`.

### The search

```text
~/work/shop ❯ dock
▌ docker compose up -d         6 times here
  docker compose logs -f web   2 times here
  docker ps                    14 times
  1 of 19    Enter take it    Tab explain    Ctrl+F this folder    Esc close
```

- `Ctrl+K` at the end of the line in the `smartsh` shell opens it, `smartsh search` does so anywhere. In the middle of
  a line `Ctrl+K` still deletes to the end.
- `Enter` puts the command on the prompt. Nothing is run from the list. In your normal terminal it is printed.
- `Tab` shows what the selected command does, with its flags, when you last ran it and how long it takes. It stays that
  way until you press `Tab` again.
- This folder comes first, then saved commands, other folders and recipes.
- Turn it off with `smartsh set search_enabled off`.

### The prompt

```text
 ~/shop  main +2  node 22.24  17:15  ❯ npm start
```

- In the warm theme the `smartsh` shell shows the folder, the git branch with the number of files that are not
  committed, the version of the project's language (Node.js, Python, Rust or Go) and the time, on joined pieces of warm
  glass. The glass goes on behind the command.
- The arrow turns red after a command that failed. What went wrong is on reddish glass, with the time it took.
- Git and the version are asked in the background, so the prompt never waits for them.
- kitty, Ghostty and WezTerm draw the round ends and icons themselves. Other terminals get straight ends, whatever the font.
- In a narrow window the last pieces are left out. `smartsh set glass_prompt_enabled off` gives the short prompt.

### The status bar

```text
 TIME 16:22:12   CPU  15% (57°C)   RAM 12.9G (57%)   NET ↓195K/s ↑35K/s   BAT 80%   DISK 74%   UP 2h 7m
```

- `smartsh set header_enabled on` puts it below the prompt of the `smartsh` shell, updated every second. It is off by default.
- It goes away while a command runs, so nothing of it ends up in your output.
- In a narrow window it shows less. macOS shows the time, the load and the disk.
- Everything is read on your computer and nothing is stored.

### The look

While the `smartsh` shell is open it uses warm dark colours, and gives your terminal its own colours back when you
leave. This works in GNOME Terminal, kitty, Ghostty, Konsole, Alacritty, WezTerm, iTerm2 and VS Code. Elsewhere, in tmux, or
with `NO_COLOR` set, your own colours are used. Editors, pagers and other programs that fill the
window (`vim`, `less`, `htop`, `ssh`) get your own colours while they run. `smartsh theme terminal` always uses your own.

### Searching past commands

```text
~/app ❯ smartsh history docker
~/app ❯ docker
▌ docker compose up -d         6 times here
  docker compose logs -f web   2 times here
  docker system prune          1 time
  1 of 3    Enter take it    Tab explain    Ctrl+F this folder    Esc close
```

- Type to narrow the list. Every word has to be in the command, in any order.
- `Ctrl+F` switches between this folder and all folders. The latest commands are on top.
- In the `smartsh` shell, `Enter` puts the command on the prompt, so you can edit it before you run it.
- In your normal terminal the chosen command is printed. The list holds what worked in the `smartsh` shell, because
  only that shell records commands.
- Turn it off with `smartsh set history_search_enabled off`.

### What the preview counts

- Files and their sizes. A link counts as one file, and what it points to is not counted. Files that are changed
  or new, so git has no copy of them, are counted separately.
- Files that git ignores, such as `.env`, are named, because git has no copy of those either. What is easily made
  again (`node_modules`, `dist`, `*.log` and the like) is left out.
- It never runs your command. It expands `~`, `$HOME` and wildcards itself, and asks `git clean` for its dry run.
- It stops after about a second and then says "more than N files".
- There is no preview, only the warning, when the line needs a real shell to be understood: other variables,
  `$(...)`, `{a,b}`, or a `cd` earlier on the line.
- Turn it off with `smartsh set damage_preview_enabled off`.

### What undo covers

- Plain `rm`, `mv` and `cp` lines typed in the `smartsh` shell, with `-r`, `-f` and `*`. `undo` again goes one step
  further back.
- A file that `mv` or `cp` would overwrite is kept first, up to 200 MB. A copy that you changed since is left alone.
- For `mv` and `cp`, folders that would be merged and other options are not covered.
- Not covered: your normal terminal, `sudo rm`, `rm` inside a longer line or a script, and files changed or
  overwritten by other commands. smartsh says so when a line with `rm` is not covered.
- A file on another disk cannot be kept, so smartsh asks before deleting it for good.
- Deleted files stay in `~/.local/share/smartsh/trash` and still use disk space. They are deleted for good after
  30 days (`trash_days` in the config, 0 keeps them), or with `smartsh trash empty`. `smartsh trash` lists them.
- Turn it off with `smartsh set undo_enabled off`.

If `learning.json` is damaged or from an unknown version, smartsh starts again from safe defaults.

## Config

Everything is optional. List the on/off settings, or change one:

```text
smartsh set                         list them
smartsh set confirm_guesses off     run guessed corrections without asking
smartsh set confirm_guesses on      ask again
```

A change counts at once in your normal terminal and in the `smartsh` shell you typed it in. Other open
`smartsh` shells need `smartsh reload`.

The file behind it is `~/.config/smartsh/config.json`, which also holds the settings below that are not
on/off. It only holds what you changed; everything else follows the defaults, also when a new version
improves them. Run `smartsh reload` inside the shell after editing it.

| Key | Does |
|---|---|
| `autocorrect_enabled`, `autocorrect_threshold` | Turn autocorrect on or off, and how close a fuzzy match must be |
| `confirm_guesses` | Ask before running a command that was only a close match |
| `typo_map` | Your own fixed corrections, like `"gti": "git"` |
| `command_explain_enabled` | The hint on the right |
| `error_reading_enabled` | Reading the error text of failed commands in the `smartsh` shell. Experimental, off by default |
| `error_explain_enabled` | The line after a failed command |
| `confirm_dangerous` | The second look at risky commands |
| `fix_memory_enabled` | Remembering what fixed a failed command |
| `terminal_help_enabled` | Help after an error in bash, zsh and fish |
| `project_checks_enabled` | Warnings before a project command that will likely fail |
| `notice_enabled` | Telling when a long command has finished |
| `notice_seconds` | How long is long (20) |
| `saved_commands_enabled` | `save NAME COMMAND` and `@NAME` |
| `secret_check_enabled` | Looking for passwords and keys before `git commit` |
| `glass_prompt_enabled` | The prompt on glass, with git branch, language version and time |
| `header_enabled` | The status bar of the `smartsh` shell. Off by default |
| `search_enabled` | The search with Ctrl+K and `smartsh search` |
| `search_details_enabled` | The explanation beside the search. `Tab` changes it |
| `menu_while_typing_enabled` | The menu of suggestions opens by itself while you type. Off by default: `Tab` opens it |
| `theme` | `warm`, or `terminal` for your terminal's own colours. Change it with `smartsh theme` |
| `history_search_enabled` | The search in `smartsh history` |
| `damage_preview_enabled` | How much a risky `rm` or `git clean` would delete |
| `undo_enabled`, `trash_days` | Undo for `rm`, `mv` and `cp`, and how long deleted files are kept |
| `custom_commands` | Extra commands to offer in suggestions |
| `folder_suggestions_enabled` | The folder's own commands in the suggestions |
| `folder_jump_enabled` | Counting folders for `j` |
| `stats_enabled` | Counting for `smartsh stats` |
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
  For the error text itself, paste it into `smartsh explain "..."`.
- The suggestion menu lists every command on your `PATH`, which can be long.
- The standalone `smartsh` shell is built and tested around bash. In zsh or fish, use
  `smartsh init` instead. Other shells are not supported.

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
