from __future__ import annotations

import unittest

from smartsh.integration import _is_risky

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


if __name__ == "__main__":
    unittest.main()
