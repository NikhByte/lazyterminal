"""Data files with values that should not be there: never a reason to stop working."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

from smartsh import dirs, fixes, stats, trash


class DamagedCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.file = self.dir / "data.json"

    def write(self, data: object) -> None:
        self.file.write_text(json.dumps(data), encoding="utf-8")


class DirsTests(DamagedCase):
    def test_folders_with_odd_counts(self) -> None:
        here = str(self.dir)
        for entry in ({"count": "x", "last": "y"}, {"count": None, "last": []}, {}):
            self.write({"folders": {here: entry}})
            self.assertEqual(dirs.find_folder([os.path.basename(here)], cwd="/", path=self.file), here)
            dirs.add_folder(here, self.file)
            self.assertEqual(json.loads(self.file.read_text())["folders"][here]["count"], 1)


class StatsTests(DamagedCase):
    def test_counts_that_are_no_numbers(self) -> None:
        today = date.today().isoformat()
        self.write({"days": {today: {"fixed": 5, "failed": {"make": "x", "npm": 2}}}})
        stats.record("fixed", "gti -> git", {}, self.file)
        stats.record("failed", "make", {}, self.file)
        found = stats.totals(7, self.file)
        self.assertEqual((found["fixed"]["gti -> git"], found["failed"]["make"], found["failed"]["npm"]), (1, 1, 2))
        self.write({"days": {today: {"failed": {"make": "x"}}}})
        self.assertIn("Your last 7 days", stats.report(7, self.file))


class TrashTests(DamagedCase):
    def test_an_undo_list_with_broken_entries(self) -> None:
        with patch.object(trash, "TRASH_DIR", self.dir / "trash"), redirect_stdout(io.StringIO()) as out:
            (self.dir / "a").write_text("mine")
            trash.move_to_trash([str(self.dir / "a")])
            index = trash.index_path()
            good = json.loads(index.read_text())["batches"][0]
            broken = [{"items": [{"from": "/x"}]}, {"id": "1", "items": [{"from": "/x"}]}, {"id": "1", "kind": "mv", "items": ["x"]}, {"id": "1", "items": "x"}, 5]
            index.write_text(json.dumps({"batches": [{**good, "when": "x"}, *broken]}))
            self.assertEqual(trash.trash_main([]), 0)
            trash.purge(30)  # nobody knows how old it is, so it stays
            self.assertEqual(trash.undo(), 0)
            self.assertEqual((self.dir / "a").read_text(), "mine")
            index.write_text(json.dumps({"batches": broken}))
            trash.purge(30)
            self.assertEqual(trash.undo(), 1)
        self.assertIn("Restored", out.getvalue())


class FixesTests(DamagedCase):
    def test_counts_that_are_no_numbers(self) -> None:
        self.write({"folders": {"/w": {"npm start": {"npm i": {"worked": "x", "last": []}, "npm ci": {"worked": 2, "missed": "y"}}}}})
        self.assertEqual(fixes.best_fix("npm start", "/w", [], self.file), ("npm ci", 2))
        tracker = fixes.FixTracker()
        for line, code in (("npm start", 1), ("npm i", 0), ("npm start", 0)):
            tracker.ran(line, code, "/w", [], self.file)
        self.assertEqual(json.loads(self.file.read_text())["folders"]["/w"]["npm start"]["npm i"]["worked"], 1)


if __name__ == "__main__":
    unittest.main()
