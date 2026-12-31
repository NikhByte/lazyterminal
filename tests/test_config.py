"""config.json as people really leave it: with mistakes, or in a place that cannot be written."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from smartsh import config, integration, settings
from smartsh.defaults import DEFAULT_SENSITIVE_PATTERNS


class ConfigCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.path = self.home / ".config" / "smartsh" / "config.json"
        for name, value in (("CONFIG_DIR", self.path.parent), ("CONFIG_PATH", self.path)):
            p = patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)

    def write(self, text: str | bytes) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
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

    def test_not_utf8(self) -> None:
        self.write(b'{"theme": "\xff"}')
        cfg, said = self.load()
        self.assertEqual(cfg["theme"], "warm")
        self.assertIn("not UTF-8", said)


class WrongValueTests(ConfigCase):
    def test_a_list_as_theme_and_odd_patterns(self) -> None:
        self.write('{"theme": ["a"], "learning_denylist_patterns": [5, {"a": 1}, null, "mine"]}')
        cfg, _ = self.load()
        self.assertEqual(cfg["theme"], "warm")
        self.assertEqual(cfg["learning_denylist_patterns"], [*DEFAULT_SENSITIVE_PATTERNS, "mine"])

    def test_typo_fixing_goes_on(self) -> None:
        self.write('{"custom_commands": null, "autocorrect_threshold": "high", "notice_seconds": true, "typo_map": {"zz": " ", "yy": 5}}')
        cfg, _ = self.load()
        self.assertEqual((cfg["autocorrect_threshold"], cfg["notice_seconds"]), (0.78, 20))
        self.assertFalse({"zz", "yy"} & set(cfg["typo_map"]))
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(integration.fix_main(["--", "zz"]), 1)
        self.assertEqual(json.loads(self.path.read_text())["autocorrect_threshold"], "high")


class CannotWriteTests(ConfigCase):
    def test_everything_goes_on_with_the_defaults(self) -> None:
        self.path.parent.parent.write_text("a file where the folder should be")
        cfg, _ = self.load()
        self.assertEqual(cfg, config.default_config())
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            self.assertEqual(settings.set_main(["stats_enabled", "off"]), 1)
        self.assertIn("could not write", err.getvalue())

    def test_a_program_in_a_home_that_does_not_exist(self) -> None:
        env = {**os.environ, "HOME": "/dev/null/nohome", "PYTHONPATH": str(Path(config.__file__).parent.parent)}
        line = [sys.executable, "-m", "smartsh.cli", "fix", "--", "sl", "-a"]
        done = subprocess.run(line, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "ls -a"), done.stderr)


class SeveralTerminalsTests(ConfigCase):
    def test_no_setting_is_lost(self) -> None:
        self.write('{"typo_map": {"mine": "ls"}}')
        code = "import sys; from smartsh import settings\nfor n in range(25): settings.store(sys.argv[1], n % 2 == 1)"
        env = {**os.environ, "HOME": str(self.home), "PYTHONPATH": str(Path(config.__file__).parent.parent)}
        names = ["stats_enabled", "undo_enabled", "notice_enabled"]
        for process in [subprocess.Popen([sys.executable, "-c", code, name], env=env) for name in names]:
            self.assertEqual(process.wait(), 0)
        found = json.loads(self.path.read_text())
        self.assertEqual(found["typo_map"].get("mine"), "ls")
        self.assertFalse(any(found[name] for name in names))

    def test_a_linked_file_stays_a_link(self) -> None:
        real = self.home / "dotfiles.json"
        real.write_text('{"theme": "terminal"}')
        self.path.parent.mkdir(parents=True)
        self.path.symlink_to(real)
        settings.store("stats_enabled", False)
        self.assertTrue(self.path.is_symlink())
        self.assertFalse(json.loads(real.read_text())["stats_enabled"])


class OnlyChangesTests(ConfigCase):
    def saved(self) -> dict:
        return json.loads(self.path.read_text())

    def test_a_new_file_is_empty(self) -> None:
        self.assertEqual(self.load()[0], config.default_config())
        self.assertEqual(self.saved(), {})

    def test_an_old_full_file_keeps_only_your_changes(self) -> None:
        full = config.default_config()
        full["typo_map"] = {**full["typo_map"], "udate": "update", "gti": "gitk", "mine": "ls"}
        full["learning_denylist_patterns"] = [*full["learning_denylist_patterns"], "acme"]
        full.update(custom_commands=["deploy"], trash_days=7, header_enabled=True, from_a_newer_version=1)
        self.write(json.dumps(full))
        cfg, _ = self.load()
        self.assertEqual(self.saved(), {
            "header_enabled": True, "trash_days": 7, "typo_map": {"gti": "gitk", "mine": "ls"}, "custom_commands": ["deploy"],
            "learning_denylist_patterns": ["acme"], "from_a_newer_version": 1,
        })
        self.assertNotIn("udate", cfg["typo_map"])
        self.assertEqual((cfg["typo_map"]["sl"], cfg["trash_days"], cfg["custom_commands"]), ("ls", 7, ["deploy"]))
        self.assertEqual(cfg["learning_denylist_patterns"], [*DEFAULT_SENSITIVE_PATTERNS, "acme"])
        before = self.path.stat().st_ino  # a new file is swapped in on every write
        self.assertEqual(self.load()[0], cfg)
        self.assertEqual(self.path.stat().st_ino, before)

    def test_a_better_default_arrives(self) -> None:
        self.write(json.dumps({**config.default_config(), "stats_enabled": False}))
        self.load()
        with patch.object(config, "default_config", return_value={**config.default_config(), "notice_seconds": 60}):
            cfg, _ = self.load()
        self.assertEqual((cfg["notice_seconds"], cfg["stats_enabled"]), (60, False))

    def test_back_to_the_default(self) -> None:
        self.assertTrue(settings.store("stats_enabled", False))
        self.assertEqual(self.saved(), {"stats_enabled": False})
        self.assertTrue(settings.store("stats_enabled", True))
        self.assertEqual(self.saved(), {})


if __name__ == "__main__":
    unittest.main()
