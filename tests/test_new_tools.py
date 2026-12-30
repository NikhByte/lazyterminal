"""Safety, subcommand typos, install hints, error texts, flags, folder jump and stats."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import config, dirs, integration, packages, settings, stats, subcommands
from smartsh.autocorrect import maybe_autocorrect
from smartsh.cli import main
from smartsh.defaults import SHELL_WORDS
from smartsh.errors import ENTRIES, explain_error_text
from smartsh.explain import explain_failure
from smartsh.flags import explain_flags
from smartsh.personalization import PersonalizationStore
from smartsh.safety import risk_reason

try:
    from prompt_toolkit.document import Document

    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


def run_cli(args, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", io.StringIO(stdin)):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


class SafetyTests(unittest.TestCase):
    def test_risky(self) -> None:
        for line in (
            "rm -rf /", "rm -rf /tmp/x", "rm -rf ~/Documents", "rm -r $HOME/x", "rm -r -f ~", "sudo rm file", "sudo rm -rf dir", "cd x && rm -rf *",
            "git push --force", "git push -f origin main", "git push origin +main", "git -C repo reset --hard",
            "git clean -fd", "chmod -R 777 .", "docker system prune -af", "docker volume prune",
            "sudo -u root mkfs.ext4 /dev/sda1", "dd if=a of=b", "dd of=/dev/sda", "ls; shutdown now", "/sbin/reboot",
            "git checkout .", "git checkout -- .", "git checkout HEAD -- src/", "git checkout -f main", "git restore .",
            "git restore --staged --worktree .", "git -C x restore :/", "git switch --discard-changes main",
            "git stash drop", "git stash clear", "find . -name '*.log' -delete", "find . -type f -exec rm {} +",
            "sudo find / -exec sudo /bin/rm -f {} ;",
        ):
            with self.subTest(line=line):
                self.assertTrue(risk_reason(line))

    def test_not_risky(self) -> None:
        for line in (
            "rm file", "rm -rf node_modules", "git push", "git push --force-with-lease", "git reset HEAD~1",
            "git clean -n", "chmod 777 file", "chmod -R 755 .", "docker ps", "sudo ls -la", "echo 'rm -rf /; x'",
            "git commit -m 'git push --force'", "echo reboot", "ls 'unclosed", "",
            "git checkout main", "git checkout -b fix/", "git checkout feature/x", "git checkout -p .", "git restore --staged .",
            "git restore -S .", "git restore one.py", "git stash", "git stash pop", "git switch main", "find . -name delete",
            "find . -exec grep rm {} +", "echo 'find . -delete'",
        ):
            with self.subTest(line=line):
                self.assertIsNone(risk_reason(line))


class ShellWordTests(unittest.TestCase):
    def test_shell_builtins_are_not_typos(self) -> None:
        programs = ["expr", "uptime", "gresource", "jexec", "tset", "locale", "getopt", "tempfile", "dir", "git"]
        for line in ("export A=1", "time ls", "source x", "exec ls", "set -x", "local a", "getopts a b", "dirs"):
            self.assertEqual(maybe_autocorrect(line, {}, programs, 0.78), (line, None))
        self.assertEqual(maybe_autocorrect("uptme", {}, programs, 0.78)[0], "uptime")

    @unittest.skipUnless(shutil.which("bash"), "needs bash")
    def test_every_word_this_bash_knows_is_listed(self) -> None:
        out = subprocess.run(["bash", "-c", "compgen -b -k"], capture_output=True, text=True, check=False).stdout
        words = {w for w in out.split() if w.isalpha()}
        self.assertEqual(words - SHELL_WORDS, set())


class SubcommandTests(unittest.TestCase):
    def setUp(self) -> None:
        for target, value in (("_git_aliases", set()), ("which", None)):
            p = patch.object(subcommands, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_fixes(self) -> None:
        for typed, fixed in (
            ("git stauts", "git status"), ("git lgo -3", "git log -3"), ("docker imags", "docker images"),
            ("npm isntall react", "npm install react"), ("cargo biuld", "cargo build"),
            ("sudo systemctl restrat nginx", "sudo systemctl restart nginx"),
            ('git comit -m "two  spaces"', 'git commit -m "two  spaces"'),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(subcommands.fix_subcommand(typed)[0], fixed)

    def test_leaves_alone(self) -> None:
        for line in ("git status", "git st", "git cleen", "git rest", "git -C x stauts", "echo stauts", "git"):
            with self.subTest(line=line):
                self.assertEqual(subcommands.fix_subcommand(line), (line, None))

    def test_aliases_and_plugins_are_not_typos(self) -> None:
        with patch.object(subcommands, "_git_aliases", return_value={"stauts"}):
            self.assertIsNone(subcommands.closest_subcommand("git", "stauts"))
        with patch.object(subcommands, "which", return_value="/usr/bin/cargo-biuld"):
            self.assertIsNone(subcommands.closest_subcommand("cargo", "biuld"))

    def test_both_words_and_quoting(self) -> None:
        fixed, reason = maybe_autocorrect('gti comit -m "a  b"', {"gti": "git"}, ["git"], 0.78)
        self.assertEqual(fixed, 'git commit -m "a  b"')
        self.assertIn("gti", reason)
        self.assertIn("comit", reason)

    def test_why_suggests_the_subcommand(self) -> None:
        self.assertIn("Did you mean: git status", explain_failure("git stauts", 1))


class InstallHintTests(unittest.TestCase):
    def on(self, manager):
        return patch.object(packages, "which", side_effect=lambda name: name if name == manager else None)

    def test_right_package_per_system(self) -> None:
        for manager, program, expected in (
            ("apt", "rg", "sudo apt install ripgrep"), ("brew", "rg", "brew install ripgrep"),
            ("pacman", "gh", "sudo pacman -S github-cli"), ("dnf", "dig", "sudo dnf install bind-utils"),
        ):
            with self.on(manager):
                self.assertEqual(packages.install_command(program), expected)
        with self.on("apt"):
            self.assertIn("batcat", packages.install_command("bat"))
            self.assertIsNone(packages.install_command("no-such-program"))
            self.assertIn("sudo apt install ripgrep", explain_failure("rg foo", 127))
        with self.on("brew"):
            self.assertIsNone(packages.install_command("docker"))

    def test_missing_program_is_not_autocorrected_to_another(self) -> None:
        with patch("smartsh.autocorrect.which", return_value=None):
            self.assertEqual(maybe_autocorrect("rg foo", {}, ["arg", "rgb"], 0.6), ("rg foo", None))


class ErrorTextTests(unittest.TestCase):
    def test_known_messages(self) -> None:
        for text, expected in (
            ("ModuleNotFoundError: No module named 'requests'", "pip install requests"),
            ("Error: listen EADDRINUSE: address already in use :::3000", "lsof -i :3000"),
            ("error: externally-managed-environment", "python3 -m venv"),
            ("git@github.com: Permission denied (publickey).", "SSH key"),
            ("rm: cannot remove 'x': Permission denied", "ls -l"),
            ("zsh: command not found: rg", "'rg'"),
            ("bash: foo: command not found", "'foo'"),
            ("! [rejected] main -> main (fetch first)", "git pull --rebase"),
            ('npm ERR! Missing script: "biuld"', "npm run"),
        ):
            with self.subTest(text=text):
                self.assertIn(expected, " ".join(explain_error_text(text)))
        self.assertIsNone(explain_error_text("all good"))

    def test_no_leftover_placeholders(self) -> None:
        for pattern, meaning, _ in ENTRIES:
            if "{0}" in meaning:
                self.assertGreater(pattern.groups, 0, pattern.pattern)

    def test_cli_text_and_pipe(self) -> None:
        code, out, _ = run_cli(["explain", "No", "space", "left", "on", "device"])
        self.assertEqual(code, 0)
        self.assertIn("disk is full", out)
        self.assertIn("disk is full", run_cli(["explain", "-"], "x\nNo space left on device\n")[1])
        self.assertEqual(run_cli(["explain", "hello"])[0], 1)


class FlagTests(unittest.TestCase):
    def test_flags(self) -> None:
        for line, expected in (
            ("tar -xzvf a.tgz", "x = unpack, z = gzip (.gz), v = show each file, f = archive name next"),
            ("tar xzf a.tgz", "x = unpack, z = gzip (.gz), f = archive name next"),
            ("ls -la | grep -rin foo", "r = search folders, i = ignore case, n = line numbers"),
            ("git commit -am 'x -z'", "a = all tracked changes, m = message"),
            ("head -n10 f", "n = number of lines"),
            ("git push --force", "--force = overwrite the remote"),
            ("find . -name x", "name = by name"), ("tar -", None), ("ls", None), ("ls --", None),
        ):
            with self.subTest(line=line):
                self.assertEqual(explain_flags(line), expected)


    def test_a_short_hint_ends_at_a_comma(self) -> None:
        self.assertEqual(explain_flags("tar -xzvf a.tgz", 35), "x = unpack, z = gzip (.gz), ...")

    def test_explain_lists_the_flags(self) -> None:
        code, out = run_cli(["explain", "tar", "-xzvf", "a.tgz"])[:2]
        self.assertEqual(code, 0)
        self.assertRegex(out, r"-x +unpack\n +-z +gzip")


class DirsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.db = self.root / "dirs.json"
        for name in ("work/my-api", "work/my-api/src", "play/api-old"):
            (self.root / name).mkdir(parents=True)

    def visit(self, name: str, times: int = 1) -> str:
        for _ in range(times):
            dirs.add_folder(str(self.root / name), self.db)
        return str(self.root / name)

    def find(self, *words, cwd=None):
        return dirs.find_folder(list(words), cwd=cwd, path=self.db)

    def test_most_used_match_wins(self) -> None:
        old, api = self.visit("play/api-old"), self.visit("work/my-api", 3)
        self.assertEqual(self.find("api"), api)
        self.assertEqual(self.find("API"), api)
        self.assertEqual(self.find("play", "api"), old)
        self.assertEqual(self.find("api", cwd=api), old)
        self.assertIsNone(self.find("nothing"))
        self.assertIsNone(self.find())

    def test_folder_name_beats_a_match_higher_up(self) -> None:
        self.visit("work/my-api/src", 9)
        api = self.visit("work/my-api")
        self.assertEqual(self.find("api"), api)

    def test_deleted_folder_is_skipped_and_old_visits_fade(self) -> None:
        old, api = self.visit("play/api-old", 5), self.visit("work/my-api", 3)
        data = json.loads(self.db.read_text())
        data["folders"][old]["last"] = time.time() - 60 * dirs.DAY
        self.db.write_text(json.dumps(data))
        self.assertEqual(self.find("api"), api)
        os.rmdir(self.root / "work/my-api/src")
        os.rmdir(api)
        self.assertEqual(self.find("api"), old)

    def test_home_is_not_counted_and_damage_is_survived(self) -> None:
        dirs.add_folder(str(Path.home()), self.db)
        self.assertEqual(dirs.ranked_folders(self.db), [])
        self.db.write_text("{ broken")
        self.assertIsNone(self.find("api"))
        api = self.visit("work/my-api")
        self.assertEqual(self.find("api"), api)


class StatsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "stats.json"

    def test_labels_never_hold_arguments(self) -> None:
        for line, label in (
            ("npm test -- --secret=abc", "npm test"), ("curl -H 'Authorization: x' http://y", "curl"),
            ("git my-private-branch", "git"), ("FOO=bar make deploy", "make"), ("", ""),
        ):
            self.assertEqual(stats.command_label(line), label)
        self.assertEqual(stats.fix_label("gti push secret", "git push secret"), "gti -> git")
        self.assertEqual(stats.fix_label("git stauts x", "git status x"), "git stauts -> git status")

    def test_count_report_and_switch_off(self) -> None:
        self.assertIn("Nothing counted", stats.report(path=self.db))
        for _ in range(3):
            stats.record("fixed", "gti -> git", {}, self.db)
        stats.record("failed", "npm test", {}, self.db)
        stats.record("failed", "make", {"stats_enabled": False}, self.db)
        text = stats.report(path=self.db)
        self.assertIn("gti -> git  (3 times)", text)
        self.assertIn("npm test  (once)", text)
        self.assertNotIn("make", text)


class FixCommandTests(unittest.TestCase):
    def test_hook_fixes_both_words(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(integration.fix_main(["--", "gti", "stauts", "a b"]), 0)
        self.assertEqual(out.getvalue().strip(), "git status 'a b'")
        self.assertIn("'stauts' -> 'status'", err.getvalue())

    def test_a_forced_push_behind_a_typo_asks(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with patch.object(integration, "_ask_tty", return_value=False) as ask, redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(integration.fix_main(["--", "gti", "push", "--force"]), 1)
        ask.assert_called_once()
        self.assertEqual(out.getvalue(), "")
        self.assertIn("force-with-lease", err.getvalue())

    def _fix_connect(self, answer: bool, confirm: bool = True):
        out = io.StringIO()
        cfg = {**integration.ensure_config(), "confirm_guesses": confirm, "custom_commands": ["unzip"]}
        with patch.object(integration, "_ask_tty", return_value=answer) as ask, patch.object(
            integration, "ensure_config", return_value=cfg
        ), patch.object(integration, "discover_path_commands", return_value=set()), patch.object(
            integration.shutil, "which", return_value="/usr/bin/unzip"
        ), redirect_stdout(out), redirect_stderr(io.StringIO()):
            return integration.fix_main(["--", "unzpi", "a b"]), out.getvalue().strip(), ask

    def test_a_guess_asks_first(self) -> None:
        code, out, ask = self._fix_connect(answer=False)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Did you mean: unzip 'a b'", ask.call_args.args[0])
        self.assertEqual(self._fix_connect(answer=True)[:2], (0, "unzip 'a b'"))

    def test_asking_about_guesses_can_be_switched_off(self) -> None:
        code, out, ask = self._fix_connect(answer=False, confirm=False)
        self.assertEqual((code, out), (0, "unzip 'a b'"))
        ask.assert_not_called()


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "config.json"
        for name, value in (("CONFIG_DIR", self.path.parent), ("CONFIG_PATH", self.path)):
            p = patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_every_on_off_setting_is_listed(self) -> None:
        switches = {k for k, v in config.default_config().items() if isinstance(v, bool)}
        self.assertEqual(set(settings.SWITCHES), switches)
        self.assertRegex(run_cli(["set"])[1], r"confirm_guesses +on ")

    def test_switch_off_and_on_keeps_the_rest(self) -> None:
        self.path.write_text(json.dumps({"typo_map": {"zz": "ls"}, "learning_top_n": 5}), encoding="utf-8")
        self.assertEqual(run_cli(["set", "confirm_guesses", "off"])[0], 0)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual((saved["confirm_guesses"], saved["learning_top_n"], saved["typo_map"]["zz"]), (False, 5, "ls"))
        run_cli(["set", "confirm_guesses", "ON"])
        self.assertTrue(config.load_config()["confirm_guesses"])

    def test_wrong_name_or_value_changes_nothing(self) -> None:
        run_cli(["set"])
        before = self.path.read_text(encoding="utf-8")
        for args in (["set", "nope", "off"], ["set", "confirm_guesses"], ["set", "confirm_guesses", "maybe"],
                     ["set", "learning_top_n", "off"]):
            self.assertEqual(run_cli(args)[0], 2, args)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    @unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
    def test_the_open_shell_follows_at_once(self) -> None:
        shell = shell_mod.SmartShell()
        with patch.object(shell_mod, "load_config", config.load_config), redirect_stdout(io.StringIO()):
            shell._run_builtin("smartsh set confirm_guesses off")
        self.assertFalse(shell.cfg["confirm_guesses"])


@unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
class ShellTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        for target, name in ((dirs, "DIRS_PATH"), (stats, "STATS_PATH")):
            p = patch.object(target, name, self.root / f"{name}.json")
            p.start()
            self.addCleanup(p.stop)
        self.history = self.root / "history"
        p = patch.object(shell_mod, "HISTORY_PATH", self.history)
        p.start()
        self.addCleanup(p.stop)
        self.shell = shell_mod.SmartShell()
        self.shell.learning_store = PersonalizationStore(self.root / "learning.json")
        (self.root / "my-api").mkdir()
        os.chdir(self.root / "my-api")

    def test_history_is_suggested_and_used_here_comes_first(self) -> None:
        here = os.getcwd()
        self.shell.learning_store.record_success("git log --oneline --graph", here, None)
        self.shell.learning_store.record_success("docker compose up -d", "/elsewhere", None)
        self.shell.learning_store.record_success("cd some/where", here, None)
        self.assertNotIn("cd some/where", self.shell.rank_candidates("cd"))
        self.assertEqual(self.shell.rank_candidates("")[0], "git log --oneline --graph")
        self.assertEqual(self.shell.suggestion_source("git log --oneline --graph"), "used here 1x")
        self.assertIn("docker compose up -d", self.shell.rank_candidates("docker c"))
        self.assertEqual(self.shell.suggestion_source("docker compose up -d"), "used 1x")

    def test_picking_a_suggestion_replaces_everything_typed(self) -> None:
        for typed in ("git ", "  git st", "git"):
            completions = shell_mod.SmartCompleter(self.shell).get_completions(Document(typed), None)
            pick = next(c for c in completions if c.text in {"git status", "status"})
            self.assertEqual(typed[: len(typed) + pick.start_position] + pick.text, typed[: len(typed) - len(typed.lstrip())] + "git status" if typed.endswith("st") else "git status")

    def test_jump_and_builtins(self) -> None:
        (self.root / "other").mkdir()
        out = io.StringIO()
        with redirect_stdout(out):
            self.shell._run_external(f"cd {self.root / 'my-api'}")
            self.shell._run_external(f"cd {self.root / 'other'}")
            self.assertTrue(self.shell._run_builtin("j api"))
            self.assertEqual(os.getcwd(), str(self.root / "my-api"))
            self.assertTrue(self.shell._run_builtin("smartsh stats"))
            self.assertTrue(self.shell._run_builtin("smartsh explain bash: it's: command not found"))
        self.assertIn("no program called", out.getvalue())

    def _run_lines(self, keys: str) -> str:
        """Run the whole shell loop on typed keys, with the real prompts; returns what it printed."""
        from prompt_toolkit.application import create_app_session
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput

        out = io.StringIO()
        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            shell = shell_mod.SmartShell()
            shell.learning_store = self.shell.learning_store
            pipe.send_text(keys)
            with redirect_stdout(out), patch.object(shell, "_run_external", side_effect=lambda line: print("RAN", line)):
                self.assertEqual(shell.run(), 0)
        return out.getvalue()

    def test_risky_command_asks_and_no_means_no(self) -> None:
        out = self._run_lines("rm -rf /nowhere\rngit push --force\ryexit\r")
        self.assertIn("Careful: this deletes a whole folder tree", out)
        self.assertNotIn("RAN rm", out)
        self.assertIn("RAN git push --force", out)
        self.assertIn("Risky commands not run  1", stats.report(path=stats.STATS_PATH))

    def test_a_guess_asks_and_a_known_typo_does_not(self) -> None:
        with patch.object(shell_mod.SmartShell, "_build_command_cache", return_value=["unzip", "git"]):
            out = self._run_lines("unzpi\rnunzpi\rygti status\rexit\r")
        ran = [line for line in out.splitlines() if line.startswith("RAN")]
        self.assertEqual(ran, ["RAN unzpi", "RAN unzip", "RAN git status"])

    def test_sensitive_command_needs_a_repeat_and_a_yes(self) -> None:
        out = self._run_lines("echo password=abc\recho password=abc\ryexit\r")
        self.assertIn("Blocked sensitive command", out)
        self.assertEqual(out.count("RAN echo password=abc"), 1)

    def test_sensitive_lines_are_not_written_to_the_history_file(self) -> None:
        self._run_lines("echo hello\recho password\rexit\r")
        saved = self.history.read_text(encoding="utf-8")
        self.assertIn("+echo hello", saved)
        self.assertNotIn("password", saved)

    def test_history_follows_the_config_and_keeps_the_line_for_the_up_arrow(self) -> None:
        history = self.shell.session.history
        self.shell.cfg = {**self.shell.cfg, "learning_denylist_patterns": ["mycompany"]}  # as after a reload
        history.append_string("ssh mycompany-box")
        history.append_string("ls -la")
        self.assertNotIn("mycompany", self.history.read_text(encoding="utf-8"))
        self.assertIn("ls -la", self.history.read_text(encoding="utf-8"))
        self.assertIn("ssh mycompany-box", history.get_strings())

    def test_menu_shows_what_continues_the_line_and_says_what_it_does(self) -> None:
        with patch.object(self.shell, "folder_suggestions", return_value=[]):
            self.shell.command_cache = ["pip install", "git", "gawk", "gapplication", "smartsh set", "grep"]
            self.assertEqual(self.shell.rank_candidates("git st")[:2], ["git status", "git stash"])
            self.assertTrue(all(c.startswith("git st") for c in self.shell.rank_candidates("git st")))
            self.assertEqual(self.shell.rank_candidates("g")[:2], ["git", "grep"])
            self.assertEqual(self.shell.rank_candidates("git stauts")[0], "git status")
            self.assertEqual(self.shell.rank_candidates("git commit -m hello"), [])
        self.assertEqual(self.shell.suggestion_note("git status"), "show repo status")

    def test_flag_hint_and_odd_folder_names(self) -> None:
        self.assertIn("x = unpack", self.shell._short_command_explanation("tar -xzf a.tgz"))
        odd = self.root / "a <b> & c"
        odd.mkdir()
        os.chdir(odd)
        self.shell._prompt()  # used to crash: the name was read as markup


if __name__ == "__main__":
    unittest.main()
