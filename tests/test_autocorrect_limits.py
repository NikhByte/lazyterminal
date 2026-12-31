"""What autocorrect must leave alone, and sudo with options."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from smartsh import autocorrect
from smartsh.config import default_config


class LimitTests(unittest.TestCase):
    def fix(self, line: str, installed: tuple[str, ...] = (), commands: tuple[str, ...] = ("git", "apt", "ls", "date")) -> str:
        with patch.object(autocorrect, "_is_executable", side_effect=lambda name: name in installed):
            return autocorrect.maybe_autocorrect(line, default_config()["typo_map"], commands, 0.78)[0]

    def test_an_installed_program_is_never_a_typo(self) -> None:
        self.assertEqual(self.fix("sl"), "ls")
        self.assertEqual(self.fix("sl", installed=("sl",)), "sl")

    def test_no_fix_leads_to_a_command_that_does_not_exist(self) -> None:
        self.assertNotIn("update", default_config()["typo_map"].values())

    def test_an_obscure_program_needs_a_close_match(self) -> None:
        self.assertEqual(self.fix("systemdanalyz", commands=("systemd-analyze",)), "systemd-analyze")
        self.assertEqual(self.fix("configtester", commands=("configsteret",)), "configtester")
        self.assertEqual(self.fix("smart", commands=("smartd",)), "smart")

    def test_sudo_with_options(self) -> None:
        for before in (
            "sudo", "sudo -E", "sudo -u root", "sudo -uroot", "sudo -E -u root",
            "sudo --user=root", "sudo --user root", "sudo -p 'pw: '", "sudo -u root --", "sudo --", "sudo -n FOO=1",
        ):
            self.assertEqual(self.fix(f"{before} gti status"), f"{before} git status")
        for line in ("sudo -u gti git status", "sudo --user gti git status", "sudo -l", "sudo -v", "sudo -u root"):
            self.assertEqual(self.fix(line, installed=("git",)), line)


class ShellSignsTests(unittest.TestCase):
    def test_only_a_plain_name_is_corrected(self) -> None:
        for line in ("(cd /tmp && ls)", "ls&", "(gti status)", "X=1 gti", "ls>out", "gi* t"):
            fixed = autocorrect.maybe_autocorrect(line, default_config()["typo_map"], ["cd", "ls", "git"], 0.78)
            self.assertEqual(fixed, (line, None))


if __name__ == "__main__":
    unittest.main()
