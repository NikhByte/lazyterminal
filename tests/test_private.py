"""Passwords and keys are noticed by where they stand, and everyday commands are left alone."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from smartsh.defaults import DEFAULT_SENSITIVE_PATTERNS as DENY
from smartsh.explain import explain_failure
from smartsh.fixes import FixTracker
from smartsh.personalization import is_sensitive_command

# put together here, so that no scanner takes them for real keys
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
GITHUB = "ghp" + "_" + "a1B2" * 9

HOLDS_ONE = (
    "curl -H 'Authorization: Bearer abc123' https://x.io", 'curl -H "authorization: Basic bWU6cHc=" x.io',
    "curl -u me:pw https://x.io", "curl -ume:pw x.io", "curl -su me:pw x.io", "curl --user me:pw x.io", "curl --user=me:pw x.io",
    "curl -b x -H 'Cookie: sid=42' x.io", "http -a me:pw x.io",
    "export AWS_ACCESS_KEY_ID=abc", f"aws configure set aws_access_key_id {AWS}", "DB_PASS=hunter2 ./run", "PASS='x y' ./run",
    "MYSQL_PWD=x mysql", "mysql -u root -pHunter2 shop", "/usr/bin/mysqldump -pHunter2 shop > a.sql",
    "docker exec db mysql -uroot -pHunter2", "sh -c 'mysql -pHunter2'", "sudo mysql -pHunter2", "true && mysql -pHunter2",
    "git clone https://me:key@github.com/a/b", f"git clone https://{GITHUB}@github.com/a/b", "psql postgres://u:pw@h/db",
    "sshpass -p pw ssh me@h", "sshpass -ppw ssh me@h", "redis-cli -a pw ping", "docker login -u me -p pw", "zip -P pw a.zip a",
    "openssl enc -k x -pass pass:abc", "tool --passphrase abc", f"echo {GITHUB}",
)
HOLDS_NONE = (
    "git status", "curl https://x.io", "curl -u me https://x.io", 'curl -u "$ME:$PW" x.io', 'curl -u "me:$PW" x.io',
    'curl -H "Authorization: Bearer $T" x.io', "mysql -u root -p shop", "mysql -P3306 -h db", 'mysql -p"$PW" shop', "mysql -P 3306",
    "docker run -p 80:80 nginx", "docker compose up", "ssh -p 22 me@host", "ssh me@host", "git clone git@github.com:a/b.git",
    "git clone https://github.com/a/b", "curl http://localhost:3000/a@b", "mkdir -p a/b", "unzip a.zip", "zip -r a.zip a",
    "PWD=/tmp ls", "PORT=3000 npm start", "SSH_KEY=~/.ssh/id_ed25519 ./x", "AWS_ACCESS_KEY_ID=$ID ./x", "sort --key=2 f",
    "GOOGLE_APPLICATION_CREDENTIALS=./a.json ./x", "pip install sk-learn", "npm run task-force-one-2-three-four-five",
    "gpg --passphrase-fd 0 -d f", "7z x a.7z", "http x.io", "ls 'unclosed", "",
)


class PrivateTests(unittest.TestCase):
    def test_noticed(self) -> None:
        for line in HOLDS_ONE:
            with self.subTest(line=line):
                self.assertTrue(is_sensitive_command(line, DENY))

    def test_left_alone(self) -> None:
        for line in HOLDS_NONE:
            with self.subTest(line=line):
                self.assertFalse(is_sensitive_command(line, DENY))

    def test_long_lines_are_quick(self) -> None:
        for line in ("curl " + "a:" * 20_000, "https://" * 5_000, "A_KEY" * 8_000, "eyJ" * 10_000, "sk-" + "a" * 30_000):
            start = time.monotonic()
            is_sensitive_command(line, DENY)
            self.assertLess(time.monotonic() - start, 1.0, line[:12])

    def test_never_in_the_fix_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixes.json"
            tracker = FixTracker()
            for line, code in (("./up", 1), ("mysql -pHunter2 -e x", 0), ("npm install", 0), ("./up", 0)):
                tracker.ran(line, code, "/app", DENY, path)
            text = path.read_text(encoding="utf-8")
            self.assertIn("npm install", text)
            self.assertNotIn("Hunter2", text)


class PipeTests(unittest.TestCase):
    def test_the_last_command_of_a_pipe_is_explained(self) -> None:
        for line in ("cat f | grep zzz", "cat f | sudo grep zzz", "ls; cat f | grep 'a|b'", "cat f 2>&1 | sort | grep x", "cat f | grep x && ls"):
            with self.subTest(line=line):
                self.assertIn("No matches found", explain_failure(line, 1))
        self.assertIn("file or folder", explain_failure("grep x f | cat - nope", 1))
        self.assertIn("file or folder", explain_failure("cat 'a | grep b'", 1))
        self.assertIn("Did you mean: git status", explain_failure("echo x | git stauts", 1))


if __name__ == "__main__":
    unittest.main()
