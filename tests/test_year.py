"""The year card: what is counted, what stays private, and the three ways to show it."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from smartsh import stats, year
from smartsh.cli import main
from smartsh.defaults import DEFAULT_SENSITIVE_PATTERNS as DENY

try:
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from prompt_toolkit.utils import get_cwidth

    from smartsh import glass
except ModuleNotFoundError:
    glass = None


class YearTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for p in (patch.object(year, "LEARNING_PATH", self.dir / "l.json"), patch.object(stats, "STATS_PATH", self.dir / "s.json")):
            p.start()
            self.addCleanup(p.stop)

    def fill(self) -> None:
        now, old = datetime.now(timezone.utc).isoformat(), (datetime.now(timezone.utc) - timedelta(days=500)).isoformat()
        commands = {
            "git push origin my-private-branch": {"count": 30, "last_used": now, "seconds": 3},
            "git push": {"count": 12, "last_used": now}, "docker build -t acme/hushproject .": {"count": 5, "last_used": now, "seconds": 192.4},
            "make": {"count": 900, "last_used": old}, "export API_TOKEN=x": {"count": 9, "last_used": now}, "bad": 3, "ls": {"count": "x", "last_used": now},
        }
        (self.dir / "l.json").write_text(json.dumps({"schema_version": 1, "commands": commands}))
        days = {(date.today() - timedelta(days=n)).isoformat(): {"fixed": {"gti -> git": 2}, "failed": {"make": 1}} for n in (0, 1, 2, 9)}
        (self.dir / "s.json").write_text(json.dumps({"days": {**days, "not a day": {"fixed": {"x": 1}}}}))

    def test_what_is_counted(self) -> None:
        self.assertFalse(year.collect(DENY))
        self.fill()
        y = year.collect(DENY)
        self.assertEqual((y.runs, y.different, y.top), (47, 3, [("git push", 42), ("docker build", 5)]))
        self.assertEqual((y.failed, y.typo, y.streak, y.slowest), (4, "gti -> git", 3, ("docker build", 192.4)))
        self.assertGreaterEqual(y.fixed, 8)

    def cli(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            return main(["year", *args]), out.getvalue()

    def test_the_command_and_the_picture(self) -> None:
        self.assertEqual(self.cli(), (1, year.EMPTY + "\n"))
        self.fill()
        code, text = self.cli()
        self.assertEqual(code, 0)
        self.assertIn("git push (42x)", text)
        self.assertIn("3m 12s", text)
        path = str(self.dir / "card.svg")
        self.assertEqual(self.cli(path)[0], 0)
        picture = Path(path).read_text()
        ET.fromstring(picture)
        for private in ("my-private-branch", "hushproject", "TOKEN", os.path.expanduser("~")):
            self.assertNotIn(private, picture + text)
        self.assertEqual(self.cli(path)[0], 1)  # an existing file is never replaced
        self.assertEqual(self.cli(str(self.dir / "no" / "x.svg"))[0], 1)
        self.assertEqual(self.cli("card.png")[0], 2)

    @unittest.skipIf(glass is None, "prompt_toolkit not installed")
    def test_the_card(self) -> None:
        self.fill()
        y = year.collect(DENY)
        for theme in glass.NAMES:
            for size in ((50, 16), (80, 24), (200, 50)):
                rows = "".join(t for _, t in year.draw(y, *size, theme)).split("\n")
                self.assertEqual(({get_cwidth(r) for r in rows}, len(rows)), ({size[0]}, size[1]))
        self.assertIn("typos fixed, mostly gti -> git", "".join(t for _, t in year.draw(y, 90, 30, "plain")))
        for key in ("\x1b", "q", "\r", "\x03"):
            with create_pipe_input() as pipe:
                pipe.send_text(key)
                year.show(y, "glass", input=pipe, output=DummyOutput())


if __name__ == "__main__":
    unittest.main()
