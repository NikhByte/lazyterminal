"""Everyday use of the smartsh shell that once went wrong."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

try:
    from smartsh import shell as shell_mod
except ModuleNotFoundError:
    shell_mod = None


@unittest.skipIf(shell_mod is None, "prompt_toolkit not installed")
class ShellCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        p = patch.object(shell_mod, "HISTORY_PATH", self.dir / "history")
        p.start()
        self.addCleanup(p.stop)
        self.shell = self.make()

    def make(self, **settings) -> "shell_mod.SmartShell":
        off = {"learning_enabled": False, "stats_enabled": False, "fix_memory_enabled": False, "folder_jump_enabled": False}
        return shell_mod.SmartShell(overrides={**off, **settings})

    def type(self, *lines: str) -> str:
        """Type these lines, and return what was printed."""
        out = io.StringIO()
        with patch.object(self.shell.session, "prompt", side_effect=[*lines, "exit"]), redirect_stdout(out):
            self.shell.run()
        return out.getvalue()


class TypingTests(ShellCase):
    def test_an_open_quote_is_an_error_not_a_crash(self) -> None:
        for line in ('echo "hello', "cd 'x", "rm 'x", "save x 'y", "@x 'y", "how to 'y", "smartsh explain 'y", "git commit -m 'x"):
            with patch.dict(os.environ, {"SHELL": "/bin/sh"}):
                self.type(line)
        self.assertEqual(self.shell.last_failure[0], "git commit -m 'x")
        self.assertNotEqual(self.shell.last_failure[1], 0)


if __name__ == "__main__":
    unittest.main()
