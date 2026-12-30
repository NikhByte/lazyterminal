from __future__ import annotations

import unittest

from smartsh.integration import _is_risky
from smartsh.safety import pipe_end, risk_reason, split_commands

try:
    from smartsh.shell import SmartShell
except ModuleNotFoundError:
    SmartShell = None


class DangerousSudoTests(unittest.TestCase):
    def test_is_risky_catches_leading_sudo_and_plain_prefixes(self) -> None:
        self.assertTrue(_is_risky("sudo mkfs.ext4 /dev/sda1", []))
        self.assertTrue(_is_risky("sudo dd if=/dev/zero of=/dev/sda", []))
        self.assertTrue(_is_risky("sudo shutdown -h now", []))
        self.assertTrue(_is_risky("sudo  sudo rm -rf /", []))
        self.assertTrue(_is_risky("rm -rf /", []))
        self.assertFalse(_is_risky("sudo ls -la", []))

    @unittest.skipIf(SmartShell is None, "prompt_toolkit not installed")
    def test_shell_is_dangerous_catches_leading_sudo_and_plain_prefixes(self) -> None:
        shell = SmartShell()
        self.assertTrue(shell._is_dangerous("sudo mkfs.ext4 /dev/sda1"))
        self.assertTrue(shell._is_dangerous("sudo dd if=/dev/zero of=/dev/sda"))
        self.assertTrue(shell._is_dangerous("sudo shutdown -h now"))
        self.assertTrue(shell._is_dangerous("sudo  sudo rm -rf /"))
        self.assertTrue(shell._is_dangerous("rm -rf /"))
        self.assertFalse(shell._is_dangerous("sudo ls -la"))


class PastedLinesTests(unittest.TestCase):
    def test_every_line_is_looked_at(self) -> None:
        for line in ("echo a\nrm -rf ~", "echo a &&\nrm -rf ~", "# don't\nrm -rf ~", "rm -rf \\\n ~", "echo a;\n\nsudo rm x"):
            self.assertTrue(risk_reason(line), line)
        for line in ("echo 'a\nrm -rf ~'", "echo a\nls", "git commit -m 'a\n\nb'"):
            self.assertIsNone(risk_reason(line), line)

    def test_the_words(self) -> None:
        self.assertEqual(split_commands("echo 'a\nb' |\n wc\nls"), [["echo", "a\nb"], ["wc"], ["ls"]])
        self.assertEqual(pipe_end("cat a |\ngrep b"), ["grep", "b"])


class SudoOptionTests(unittest.TestCase):
    def test_options_with_a_value(self) -> None:
        for options in ("-u me", "-D /tmp", "-R /mnt", "-r role", "-t type", "--chdir /tmp", "--user=me", "-n -u me"):
            self.assertTrue(risk_reason(f"sudo {options} rm x"), options)


class BehindOtherWordsTests(unittest.TestCase):
    def test_the_command_behind_them_counts(self) -> None:
        for before in ("env X=1", "env -u A", "time", "time -p", "nohup", "nice -n 10", "timeout 5m", "timeout -s KILL 5", "{", "if true; then", "sudo env", "! "):
            self.assertTrue(risk_reason(f"{before} rm -rf ~"), before)
        for line in ("reboot", "shutdown now", "mkfs /dev/x", "mkfs.ext4 /dev/x", "dd if=a of=b", "poweroff"):
            self.assertTrue(risk_reason(line), line)
        self.assertTrue(risk_reason("for d in *; do rm -rf ~/$d; done"))
        for line in ("env", "time ls", "command -v mkfs", "timeout 5 ls", "rebooter", "shutdown-timer 5", "if true; then ls; fi", "nohup"):
            self.assertIsNone(risk_reason(line), line)


if __name__ == "__main__":
    unittest.main()
