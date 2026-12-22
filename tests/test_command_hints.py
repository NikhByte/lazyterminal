from __future__ import annotations

import unittest

from smartsh.defaults import COMMAND_HINTS


class CommandHintTests(unittest.TestCase):
    def test_popular_tools_have_short_hints(self) -> None:
        expected = [
            "brew",
            "cargo",
            "go",
            "terraform",
            "make",
            "node",
            "systemctl",
            "apt",
            "uv",
            "pytest",
        ]
        for tool in expected:
            hint = COMMAND_HINTS.get(tool)
            self.assertIsInstance(hint, str, f"missing hint for {tool}")
            self.assertTrue(hint.strip(), f"empty hint for {tool}")


if __name__ == "__main__":
    unittest.main()
