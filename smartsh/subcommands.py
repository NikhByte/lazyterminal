"""Typos in the second word: `git stauts` -> `git status`.

A subcommand is only corrected when it is not a real one, not a git alias and not a plugin on your
PATH (git-foo, cargo-foo, kubectl-foo ...), and one known subcommand is clearly the closest.
"""

from __future__ import annotations

import difflib
import re
import subprocess
from shutil import which

SUBCOMMANDS: dict[str, frozenset[str]] = {
    tool: frozenset(names.split())
    for tool, names in {
        "git": "add am apply archive bisect blame branch bundle cat-file checkout cherry cherry-pick clean clone "
        "commit config count-objects describe diff diff-tree difftool fetch filter-branch for-each-ref "
        "format-patch fsck gc grep gui hash-object help init instaweb lfs log ls-files ls-remote ls-tree "
        "maintenance merge merge-base mergetool mv name-rev notes prune pull push range-diff rebase reflog remote "
        "repack replace request-pull rerere reset restore rev-list rev-parse revert rm send-email shortlog show "
        "show-branch show-ref sparse-checkout stage stash status submodule subtree svn switch symbolic-ref tag "
        "update-index update-ref var verify-commit verify-tag version whatchanged worktree write-tree",
        "docker": "attach build builder buildx commit compose config container context cp create debug desktop diff "
        "events exec export help history image images import info init inspect kill load login logout logs "
        "manifest mcp model network node pause plugin port ps pull push rename restart rm rmi run save sbom scout "
        "search secret service stack start stats stop swarm system tag top trust unpause update version volume wait",
        "npm": "access add adduser audit bugs cache ci completion config create dedupe deprecate diff dist-tag docs "
        "doctor edit exec explain explore find-dupes fund get help help-search hook i init install "
        "install-ci-test install-test it link list ll login logout ls org outdated owner pack ping pkg prefix "
        "profile prune publish query rebuild repo restart root run run-script sbom search set shrinkwrap star "
        "stars start stop t team test token un uninstall unpublish unstar update upgrade version view whoami",
        "cargo": "add b bench build c check clean clippy d doc fetch fix fmt generate-lockfile help info init "
        "install locate-project login logout metadata new owner package pkgid publish r remove report rm run "
        "rustc rustdoc search t test tree uninstall update vendor verify-project version yank",
        "pip": "cache check completion config debug download freeze hash help index inspect install list lock search "
        "show uninstall wheel",
        "kubectl": "alpha annotate api-resources api-versions apply attach auth autoscale certificate cluster-info "
        "completion config cordon cp create debug delete describe diff drain edit events exec explain expose get "
        "help kustomize label logs options patch plugin port-forward proxy replace rollout run scale set taint "
        "top uncordon version wait",
        "systemctl": "add-requires add-wants cancel cat condreload condrestart daemon-reexec daemon-reload default "
        "disable edit emergency enable exit force-reload freeze get-default halt help hibernate is-active "
        "is-enabled is-failed is-system-running isolate kexec kill link list-dependencies list-jobs "
        "list-machines list-sockets list-timers list-unit-files list-units mask poweroff preset reboot "
        "reenable reload reload-or-restart rescue reset-failed restart revert set-default set-environment "
        "set-property show show-environment start status stop suspend switch-root thaw try-restart unmask "
        "unset-environment",
    }.items()
}
SUBCOMMANDS["pip3"] = SUBCOMMANDS["pip"]

# never "fix" a typo into one of these; the person should type it themselves
_NEVER_GUESS = {
    "clean", "delete", "drain", "halt", "kill", "poweroff", "prune", "reboot", "reset", "rm", "rmi", "unpublish",
}
# sudo with its options, some of which take a value: sudo -E -u root -- apt ...
_SUDO_VAL = r"(?:'[^']*'|\"[^\"]*\"|[^\s-]\S*)"
_SUDO_VALUE_OPT = r"(?:-[CDghpRrTtUu]\s*|--(?:user|group|host|prompt|role|type|chroot|chdir|close-from|command-timeout)\s+)"
SUDO = r"sudo\s+(?:(?:" + _SUDO_VALUE_OPT + _SUDO_VAL + r"|--?[A-Za-z][\w-]*(?:=\S+)?|[A-Za-z_]\w*=\S*)\s+)*(?:--\s+)?(?=[A-Za-z])"
_FIRST_TWO = re.compile(r"^(\s*(?:[A-Za-z_]\w*=\S*\s+)*(?:" + SUDO + r")?)([A-Za-z0-9_.-]+)(\s+)([A-Za-z][A-Za-z-]*)(?=\s|$)")
CUTOFF = 0.75


def _git_aliases() -> set[str]:
    try:
        out = subprocess.run(
            ["git", "config", "--name-only", "--get-regexp", r"^alias\."],
            capture_output=True, text=True, timeout=2, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {name.split(".", 1)[1].lower() for name in out.split() if "." in name}


def _swapped(word: str, known: frozenset[str]) -> str | None:
    """The one subcommand that is `word` with two neighbouring letters swapped: lgo -> log."""
    swaps = {word[:i] + word[i + 1] + word[i] + word[i + 2:] for i in range(len(word) - 1)}
    found = swaps & known
    return found.pop() if len(found) == 1 else None


def _best_match(word: str, known: frozenset[str]) -> str | None:
    swapped = _swapped(word, known)
    if swapped:
        return swapped
    matches = difflib.get_close_matches(word, sorted(known), n=2, cutoff=CUTOFF)
    if len(matches) == 2:
        first, second = (difflib.SequenceMatcher(None, m, word).ratio() for m in matches)
        if first - second < 0.03:
            return None  # two equally good guesses
    return matches[0] if matches else None


def closest_subcommand(tool: str, word: str) -> str | None:
    """The subcommand `word` was meant to be, or None when it is fine or the guess is unclear."""
    known = SUBCOMMANDS.get(tool)
    if not known or word in known or len(word) < 3:
        return None
    best = _best_match(word.lower(), known)
    if best is None or best in _NEVER_GUESS:
        return None
    if which(f"{tool}-{word}") or (tool == "git" and word.lower() in _git_aliases()):
        return None
    return best


def fix_subcommand(line: str) -> tuple[str, str | None]:
    """Fix the second word only; everything after it, quotes included, is left as typed."""
    m = _FIRST_TWO.match(line)
    if not m:
        return line, None
    before, tool, space, word = m.groups()
    fixed = closest_subcommand(tool, word)
    if not fixed:
        return line, None
    return f"{before}{tool}{space}{fixed}{line[m.end():]}", f"subcommand '{word}' -> '{fixed}'"
