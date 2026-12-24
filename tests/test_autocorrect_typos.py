from __future__ import annotations

import unittest
from unittest.mock import patch

from smartsh import autocorrect
from smartsh.autocorrect import maybe_autocorrect
from smartsh.defaults import COMMON_COMMANDS, DEFAULT_TYPO_MAP


class AutocorrectTypoTests(unittest.TestCase):
    def test_common_typos_are_autocorrected(self) -> None:
        cases = [
            ("dokcer ps", "docker ps"),
            ("pyton script.py", "python script.py"),
            ("gerp -n foo bar.txt", "grep -n foo bar.txt"),
            ("sudp apt update", "sudo apt update"),
            ("mkidr -p tmp/a", "mkdir -p tmp/a"),
            ("kubctl get pods", "kubectl get pods"),
            ("igt status", "git status"),
            ("cta README.md", "cat README.md"),
        ]
        for raw, expected in cases:
            corrected, reason = maybe_autocorrect(raw, DEFAULT_TYPO_MAP, COMMON_COMMANDS, 0.8)
            self.assertEqual(corrected, expected, f"failed for {raw!r}")
            self.assertIsNotNone(reason, f"expected reason for {raw!r}")

    def fix(self, line: str, *installed: str) -> str:
        names = {"git", "ls", "apt", "cat", "curl", "find", "smartd", "aconnect", "smartsh", "script", *installed}
        with patch.object(autocorrect, "_is_executable", names.__contains__):
            return maybe_autocorrect(line, DEFAULT_TYPO_MAP, sorted(names), 0.78)[0]

    def test_everyday_commands_win(self) -> None:
        for raw, expected in (
            ("gut status", "git status"), ("fidn . -name x", "find . -name x"), ("crul x", "curl x"),
            ("act a", "cat a"), ("GIT status", "git status"), ("sudo atp update", "sudo apt update"),
        ):
            self.assertEqual(self.fix(raw), expected)

    def test_a_space_too_many_or_too_few(self) -> None:
        for raw, expected in (
            ("smart sh", "smartsh"), ("smart sh  'a  b'", "smartsh  'a  b'"), ("gi t status", "git status"),
            ("gitstatus", "git status"), ("ls-la", "ls -la"), ("go fmt x", "go fmt x"),
        ):
            self.assertEqual(self.fix(raw, "gofmt"), expected)
        self.assertTrue(autocorrect.is_guess("joined 'smart sh' -> 'smartsh'"))

    def test_unrelated_programs_are_left_alone(self) -> None:
        for raw in ("connect", "myscript", "deploy now", "foo", "x"):
            self.assertEqual(self.fix(raw), raw)


if __name__ == "__main__":
    unittest.main()
