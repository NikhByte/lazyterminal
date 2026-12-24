"""Default configuration and command metadata for smartsh."""

DEFAULT_TYPO_MAP = {
    "cdd": "cd",
    "gti": "git",
    "gir": "git",
    "gi": "git",
    "pyhton": "python",
    "pytohn": "python",
    "pnpmn": "pnpm",
    "nmp": "npm",
    "npn": "npm",
    "sl": "ls",
    "lss": "ls",
    "la": "ls -a",
    "mkdr": "mkdir",
    "cd..": "cd ..",
    "grpe": "grep",
    "udate": "update",
    "clera": "clear",
    "exir": "exit",
    "hitory": "history",
    "gtiu": "git",
    "docker-compose": "docker compose",
    "dokcer": "docker",
    "doker": "docker",
    "pyton": "python",
    "pythn": "python",
    "gerp": "grep",
    "sudp": "sudo",
    "suod": "sudo",
    "mkidr": "mkdir",
    "kubctl": "kubectl",
    "igt": "git",
    "cta": "cat",
    "tarr": "tar",
}

COMMON_COMMANDS = [
    "ls",
    "cd",
    "pwd",
    "mkdir",
    "rm",
    "cp",
    "mv",
    "cat",
    "less",
    "grep",
    "find",
    "awk",
    "sed",
    "chmod",
    "chown",
    "history",
    "clear",
    "exit",
    "git",
    "git status",
    "git add",
    "git commit",
    "git push",
    "git pull",
    "python",
    "python3",
    "pip",
    "pip install",
    "npm",
    "npm install",
    "npm run",
    "pnpm",
    "yarn",
    "docker",
    "docker ps",
    "docker images",
    "docker compose",
    "kubectl",
    "ssh",
    "scp",
    "curl",
    "wget",
    "tar",
    "zip",
    "unzip",
    "htop",
    "top",
    "du",
    "df",
]

# Words the shell itself understands (bash, zsh, fish). They are not programs on PATH, and never typos.
SHELL_WORDS = frozenset(
    # bash built-ins and keywords; zsh has most of them too
    "alias bg bind break builtin caller case cd command compgen complete compopt continue coproc declare dirs "
    "disown do done echo elif else enable esac eval exec exit export false fc fg fi for function getopts hash "
    "help history if in jobs kill let local logout mapfile popd printf pushd pwd read readarray readonly return "
    "select set shift shopt source suspend test then time times trap true type typeset ulimit umask unalias "
    "unset until wait while "
    # zsh
    "autoload bindkey chdir disable emulate float foreach functions integer limit noglob print pushln rehash "
    "repeat sched setopt unfunction unhash unlimit unsetopt vared whence where which zle zmodload zparseopts "
    "zstyle "
    # fish
    "abbr and argparse begin contains count emit end funced funcsave functions math not or random set_color "
    "status string switch".split()
)

DANGEROUS_PREFIXES = [
    "rm -rf /",
    "rm -rf /*",
    "mkfs",
    "dd if=",
    "shutdown",
    "reboot",
    "poweroff",
]

DEFAULT_SENSITIVE_PATTERNS = [
    r"password",
    r"passwd",
    r"token",
    r"secret",
    r"api[_-]?key",
    r"client[_-]?secret",
    r"private\s+key",
    r"-----begin\s+.*private\s+key-----",
]

BUILTINS = {
    "help": "Show smartsh help",
    "smartsh here": "Show what smartsh found in this folder",
    "j": "Jump to a folder you use: j api",
    "smartsh dirs": "List the folders you use most",
    "smartsh stats": "What smartsh did for you this week",
    "smartsh explain": "Explain an exit code or an error message",
    "smartsh doctor": "Check the installation",
    "smartsh set": "List the on/off settings, or change one",
    "smartsh config": "Print config file location",
    "smartsh reload": "Reload command cache",
    "smartsh learning status": "Show personalization status",
    "smartsh learning reset": "Reset learned command history",
}

COMMAND_HINTS = {
    "ls": "list files",
    "cd": "change directory",
    "pwd": "show current folder",
    "mkdir": "create directory",
    "rm": "remove files",
    "cp": "copy files",
    "mv": "move or rename",
    "cat": "print file content",
    "less": "view file pages",
    "grep": "search text pattern",
    "find": "find files",
    "awk": "text processing",
    "sed": "stream text edits",
    "chmod": "change permissions",
    "chown": "change owner",
    "history": "show past commands",
    "clear": "clear screen",
    "exit": "exit smart shell",
    "git": "run git command",
    "git status": "show repo status",
    "git add": "stage changes",
    "git commit": "commit staged changes",
    "git push": "push to remote",
    "git pull": "pull from remote",
    "git log": "show past commits",
    "git diff": "show unsaved changes line by line",
    "git switch": "change branch",
    "git checkout": "change branch or restore files",
    "git branch": "list or manage branches",
    "git stash": "put changes aside for later",
    "git restore": "undo changes to a file",
    "git merge": "join another branch into this one",
    "git rebase": "replay your commits on another branch",
    "git clone": "copy a repo to this computer",
    "git fetch": "download changes, do not apply them",
    "git show": "show one commit",
    "git reset": "move back to an earlier commit",
    "git init": "start a new repo here",
    "git remote": "list or manage remotes",
    "git tag": "name a commit",
    "python": "run python",
    "python3": "run python",
    "pip": "manage python packages",
    "pip install": "install package",
    "npm": "run npm command",
    "npm install": "install node packages",
    "npm run": "run npm script",
    "npm test": "run the tests",
    "npm start": "start the app",
    "pnpm": "run pnpm command",
    "yarn": "run yarn command",
    "docker": "run docker command",
    "docker ps": "list containers",
    "docker images": "list docker images",
    "docker run": "start a new container",
    "docker build": "build an image",
    "docker exec": "run a command in a container",
    "docker logs": "show a container's output",
    "docker stop": "stop a container",
    "docker compose": "run compose command",
    "kubectl": "run kubernetes command",
    "ssh": "open remote shell",
    "scp": "copy over ssh",
    "curl": "send http request",
    "wget": "download from url",
    "tar": "archive files",
    "zip": "create zip archive",
    "unzip": "extract zip archive",
    "htop": "interactive process viewer",
    "top": "show running processes",
    "du": "disk usage",
    "df": "disk free space",
    "brew": "manage macOS packages",
    "cargo": "run rust package manager",
    "go": "run go toolchain",
    "terraform": "manage infrastructure as code",
    "make": "run build targets",
    "node": "run javascript runtime",
    "systemctl": "control systemd services",
    "apt": "manage debian packages",
    "uv": "manage python environments",
    "pytest": "run python tests",
}

# everyday commands, most used first; a typo close to one of these is most likely meant to be it
EVERYDAY = {
    name: place
    for place, name in enumerate(
        "git ls cd python3 python npm sudo cat docker grep rm cp mv mkdir ssh curl clear exit vim nano code apt pip pip3 "
        "node make find tar echo touch chmod ps kill top htop df du man tail head less wget unzip zip npx pnpm yarn "
        "kubectl systemctl history pwd which chown sed awk sort diff ping scp rsync smartsh tmux cargo go java gcc "
        "bash zsh fish gh snap brew dnf pacman rmdir ln wc whoami uname date free mount file tree jq sleep "
        "export source alias pipx uv bun deno rustc javac cmake terraform helm journalctl killall reboot".split()
    )
}
