"""config.json as people really leave it: with mistakes, or in a place that cannot be written."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import config, settings


class ConfigCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "smartsh" / "config.json"
        for name, value in (("CONFIG_DIR", self.path.parent), ("CONFIG_PATH", self.path)):
            p = patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)

    def write(self, text: str | bytes) -> None:
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_bytes(text if isinstance(text, bytes) else text.encode())

    def load(self) -> tuple[dict, str]:
        err = io.StringIO()
        with redirect_stderr(err):
            return config.ensure_config(), err.getvalue()


class BrokenFileTests(ConfigCase):
    def test_a_mistake_does_not_cost_the_settings(self) -> None:
        broken = '{"theme": "terminal",}'
        self.write(broken)
        cfg, said = self.load()
        self.assertEqual(cfg["theme"], "warm")
        self.assertIn("mistake at line 1", said)
        self.assertEqual(self.path.read_text(), broken)

    def test_a_copy_is_kept_when_a_setting_is_changed(self) -> None:
        self.write('{"theme": "terminal",}')
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(settings.set_main(["stats_enabled", "off"]), 0)
        self.assertIn("terminal", self.path.with_name("config.json.broken").read_text())
        self.assertFalse(json.loads(self.path.read_text())["stats_enabled"])


if __name__ == "__main__":
    unittest.main()
