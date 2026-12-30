"""Data files with values that should not be there: never a reason to stop working."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from smartsh import dirs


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


if __name__ == "__main__":
    unittest.main()
