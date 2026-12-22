from __future__ import annotations

import unittest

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


if __name__ == "__main__":
    unittest.main()
