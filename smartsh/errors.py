"""Plain-English meanings for common error messages: smartsh explain "ModuleNotFoundError: ...".

Each entry is a pattern, what it means and what to try. `{0}` is the first group of the pattern.
The first entry that matches wins, so specific patterns come before general ones.
"""

from __future__ import annotations

import re

_ENTRIES: list[tuple[str, str, str]] = [
    # Python
    (r"externally[- ]managed[- ]environment",
     "Your system protects its own Python, so pip may not install into it.",
     "Use a private environment: python3 -m venv .venv && .venv/bin/pip install <package>   (for apps: pipx install <app>)"),
    (r"(?:ModuleNotFoundError|ImportError): No module named ['\"]?([\w.]+)",
     "Python cannot find the module '{0}'. It is not installed for the Python you are running.",
     "python3 -m pip install {0}   (the package name can differ from the module name)"),
    (r"ImportError: cannot import name ['\"]?(\w+)",
     "The module was found, but it has no '{0}'. Often a version mismatch, or your own file has the module's name.",
     "Check the installed version, and that no file of yours is named like the module."),
    (r"IndentationError|TabError",
     "Python found a line indented differently from what it expected.",
     "Use the same number of spaces for every line of a block, and never mix tabs and spaces."),
    (r"\bSyntaxError\b",
     "The code is not valid. The mistake is on the line shown, or just before it.",
     "Look for a missing bracket, quote, comma or colon."),
    (r"KeyError: (.+)",
     "The dictionary has no key {0}.",
     "Print its keys, or use .get(...) to allow a missing one."),
    (r"NameError: name '(\w+)' is not defined",
     "'{0}' is used before it exists. Usually a typo or a missing import.",
     "Check the spelling, or import or define '{0}' first."),
    (r"AttributeError: 'NoneType' object has no attribute '(\w+)'",
     "Something you expected to have a value is None, so '.{0}' fails on it.",
     "Find where that value comes from; a function probably returned nothing."),
    # Node.js
    (r"EADDRINUSE.*?:(\d{2,5})\b|[Pp]ort (\d{2,5}) is (?:already )?in use",
     "Port {0} is already used by another program, often an earlier run that is still going.",
     "See what uses it: lsof -i :{0}   Then stop that program, or pick another port."),
    (r"EADDRINUSE|[Aa]ddress already in use",
     "The port is already used by another program, often an earlier run that is still going.",
     "See what uses it: lsof -i :<port>   Then stop that program, or pick another port."),
    (r"Cannot find module '([^']+)'",
     "Node.js cannot find '{0}'. The package is not installed, or the path is wrong.",
     "Run npm install in the project folder. For your own file, check the path."),
    (r"[Mm]issing script:? ['\"]?([\w:.-]+)",
     "package.json has no script called '{0}'.",
     "List the scripts with: npm run"),
    (r"ERESOLVE",
     "Two packages need versions of the same dependency that do not fit together.",
     "Update the package named in the message. npm install --legacy-peer-deps skips the check, at your own risk."),
    (r"(?:heap out of memory|Reached heap limit)",
     "Node.js used all the memory it is allowed.",
     "Allow more: NODE_OPTIONS=--max-old-space-size=4096 <command>"),
    # git
    (r"not a git repository",
     "This folder is not inside a git repository.",
     "cd into the project, or start one here with: git init"),
    (r"Permission denied \(publickey",
     "The server did not accept your SSH key.",
     "Check that a key exists (ls ~/.ssh) and is added to your account. For GitHub, test with: ssh -T git@github.com"),
    (r"(?:non-fast-forward|\[rejected\]|Updates were rejected|fetch first)",
     "The remote branch has commits you do not have yet.",
     "Get them first: git pull --rebase   Then push again."),
    (r"CONFLICT \(|[Aa]utomatic merge failed|unmerged files",
     "Two changes touch the same lines, and git needs you to choose.",
     "Edit the files that git status lists, git add them, then commit. To go back: git merge --abort"),
    (r"would be overwritten by (?:merge|checkout)",
     "You have uncommitted changes in files that git needs to change.",
     "Commit them, or set them aside with: git stash"),
    (r"has no upstream branch",
     "This branch is not linked to one on the remote yet.",
     "git push -u origin HEAD"),
    (r"detached HEAD",
     "You are on a commit, not on a branch, so new commits are easy to lose.",
     "Keep your work on a branch: git switch -c <name>"),
    (r"pathspec '([^']+)' did not match",
     "git knows no file or branch called '{0}'.",
     "Check the spelling, or run git fetch if it is a new remote branch."),
    # Docker
    (r"[Cc]annot connect to the Docker daemon",
     "The docker command works, but the Docker service is not running or not reachable.",
     "Start Docker Desktop, or on Linux: sudo systemctl start docker"),
    (r"permission denied while trying to connect to the Docker",
     "Your user may not talk to the Docker service.",
     "Use sudo, or join the docker group (this gives root-like rights): sudo usermod -aG docker $USER, then log in again."),
    # network
    (r"Could not resolve host|Name or service not known|ENOTFOUND|Temporary failure in name resolution",
     "The host name cannot be found.",
     "Check the address for typos, and your internet connection."),
    (r"Connection refused|ECONNREFUSED",
     "The machine was reached, but nothing is listening on that port.",
     "Check that the server is running, and that the port is right."),
    (r"[Cc]onnection timed out|ETIMEDOUT|Operation timed out",
     "No answer came back in time. A firewall, a wrong address or a slow network.",
     "Check the address, your network or VPN, and try again."),
    (r"REMOTE HOST IDENTIFICATION HAS CHANGED",
     "The server's identity differs from last time. Normal after a reinstall, but it can also be an attack.",
     "Make sure the change is expected first. Then forget the old one: ssh-keygen -R <host>"),
    (r"certificate (?:verify failed|has expired|problem)|SSL certificate problem",
     "The site's security certificate could not be verified.",
     "Check that your computer's clock is right. Do not switch the check off for sites you do not control."),
    # system
    (r"No space left on device|ENOSPC",
     "The disk is full. On Linux it can also mean the limit on watched files is reached.",
     "See what is full: df -h   Then find big folders: du -sh * | sort -h"),
    (r"[Cc]ould not get lock /var/lib/|dpkg.*lock",
     "Another program, often automatic updates, is installing packages right now.",
     "Wait a few minutes and try again."),
    (r"Unable to locate package (\S+)",
     "apt knows no package called '{0}'.",
     "Refresh the list with sudo apt update, and check the name with: apt search {0}"),
    (r"Too many open files|EMFILE",
     "The program has more files open than the system allows.",
     "Raise the limit for this terminal: ulimit -n 4096"),
    (r"(?:cannot execute binary file|Exec format error)",
     "The program was built for another kind of system or processor.",
     "Get the version for your machine. Yours is: uname -sm"),
    (r"Segmentation fault",
     "The program crashed by touching memory it may not use. This is a bug in the program or a library.",
     "Update the program, then report it if it still crashes."),
    (r"command not found: ([\w.+-]+)",
     "There is no program called '{0}' on your PATH.",
     "Check the spelling, or install it."),
    (r"([\w.+-]+): (?:command )?not found",
     "There is no program called '{0}' on your PATH.",
     "Check the spelling, or install it."),
    (r"Permission denied|EACCES|Operation not permitted|EPERM",
     "You may not read, change or run that file.",
     "Look at its owner and rights with ls -l. To run your own script: chmod +x <file>"),
    (r"No such file or directory|ENOENT",
     "The file or folder does not exist at that path.",
     "Check the spelling and the folder you are in: pwd && ls"),
]
ENTRIES = [(re.compile(pattern), meaning, fix) for pattern, meaning, fix in _ENTRIES]


def explain_error_text(text: str) -> tuple[str, str] | None:
    """(what it means, what to try) for an error message, or None when it is not a known one."""
    for pattern, meaning, fix in ENTRIES:
        m = pattern.search(text)
        if m:
            value = next((g for g in m.groups() if g), "").strip()
            return meaning.replace("{0}", value), fix.replace("{0}", value)
    return None


def explain_error_output(text: str) -> tuple[str, str] | None:
    """The same for everything a command wrote: its last line usually names the problem."""
    lines = [line for line in text.splitlines() if line.strip()]
    return explain_error_text(lines[-1]) or explain_error_text("\n".join(lines)) if lines else None
