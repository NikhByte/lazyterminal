"""Tests for fish shell integration in smartsh.integration."""

from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from smartsh.integration import FISH_SNIPPET, detect_shell, init_main


class FishInitTests(unittest.TestCase):
    def test_init_fish_prints_fish_snippet(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = init_main(["fish"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertTrue(out.startswith(FISH_SNIPPET))
        self.assertIn("function fish_command_not_found", out)
        self.assertIn("command smartsh fix -- $argv", out)
        self.assertIn("function why", out)
        self.assertIn("command smartsh explain $code", out)

    def test_detect_shell_recognizes_fish(self) -> None:
        with patch.dict(os.environ, {"SHELL": "/usr/bin/fish"}, clear=False):
            self.assertEqual(detect_shell(), "fish")

    def test_unknown_shell_mentions_fish(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = init_main(["tcsh"])
        self.assertEqual(rc, 2)
        self.assertIn("fish", err.getvalue())


if __name__ == "__main__":
    unittest.main()
