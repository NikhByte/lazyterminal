"""The scripts beside the package, run in a home folder of their own."""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ScriptCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.data = self.home / ".local" / "share" / "smartsh"

    def run_script(self, *argv: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(argv, env={**os.environ, "HOME": str(self.home), **env}, capture_output=True, text=True, check=False)


class UninstallTests(ScriptCase):
    def test_keeps_what_belongs_to_the_user(self) -> None:
        for name in ("venv/bin/python", "app/smartsh/cli.py", "trash/1/0", "saved.json", "history"):
            (self.data / name).parent.mkdir(parents=True, exist_ok=True)
            (self.data / name).write_text("x", encoding="utf-8")
        done = self.run_script("bash", str(ROOT / "uninstall.sh"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["history", "saved.json", "trash"])
        self.assertEqual((self.data / "trash/1/0").read_text(encoding="utf-8"), "x")
        self.assertIn("~/.local/share/smartsh", done.stdout)



class UpdateTests(ScriptCase):
    def test_a_failed_update_leaves_the_old_version(self) -> None:
        old = self.data / "venv" / "bin" / "smartsh"
        old.parent.mkdir(parents=True)
        old.write_text("old", encoding="utf-8")
        for _ in range(2):
            done = self.run_script("sh", str(ROOT / "get.sh"), LAZYTERMINAL_NO_PIPX="1", LAZYTERMINAL_SOURCE="/nonexistent", PIP_NO_INDEX="1")
            self.assertNotEqual(done.returncode, 0)
            self.assertEqual(old.read_text(encoding="utf-8"), "old")
        self.assertEqual([p.name for p in self.data.iterdir()], ["venv"])



class InstallTests(ScriptCase):
    def test_an_old_python_is_refused(self) -> None:
        fake = self.home / "bin" / "python3"
        fake.parent.mkdir()
        fake.write_text('#!/bin/sh\n[ "$1" = --version ] && echo "Python 3.8.1" && exit 0\nexit 1\n', encoding="utf-8")
        fake.chmod(0o755)
        done = self.run_script("bash", str(ROOT / "install.sh"), PATH=f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("found: Python 3.8.1", done.stderr)
        self.assertFalse(self.data.exists())



class BundleTests(ScriptCase):
    def test_what_is_in_it(self) -> None:
        project = self.home / "project"
        shutil.copytree(ROOT / "smartsh", project / "smartsh")
        (project / "smartsh" / "__pycache__").mkdir(exist_ok=True)
        (project / "smartsh" / "__pycache__" / "old.pyc").write_text("x", encoding="utf-8")
        for name in ("export_bundle.sh", "install.sh", "uninstall.sh", "requirements.txt", "pyproject.toml", "README.md", "LICENSE"):
            shutil.copy(ROOT / name, project / name)
        done = self.run_script("bash", str(project / "export_bundle.sh"))
        self.assertEqual(done.returncode, 0, done.stderr)
        with tarfile.open(next((project / "dist").glob("*.tar.gz"))) as bundle:
            names = {name.partition("/")[2] for name in bundle.getnames()}
        self.assertTrue({"LICENSE", "install.sh", "smartsh/cli.py"} <= names)
        self.assertFalse([name for name in names if "__pycache__" in name])


if __name__ == "__main__":
    unittest.main()
