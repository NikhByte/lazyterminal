"""The bash and zsh hooks: which failures are only answers, and that your own keys come back."""

from __future__ import annotations

import shutil
import subprocess
import unittest

from smartsh.integration import SNIPPETS

ANSWERS = ("grep x y", "fgrep x y", "rg x", "diff a b", "[ -f x ]", "[[ -f x ]]", "test -f x", "false")
FAILURES = ("npm test", "make", "grep x y | wc -l", "test -f a && make", "grepx", "git grep x")


class HookTests(unittest.TestCase):
    def run_in(self, shell: str, script: str) -> list[str]:
        if not shutil.which(shell):
            self.skipTest(f"{shell} is not installed")
        start = [shell, "-f"] if shell == "zsh" else [shell, "--norc", "--noprofile"]
        text = "\n".join(SNIPPETS[shell]) + "\n" + script
        return subprocess.run([*start, "-i", "/dev/stdin"], input=text, capture_output=True, text=True, timeout=30).stdout.split("\n")

    def test_an_answer_does_not_start_smartsh(self) -> None:
        for shell in ("bash", "zsh"):
            with self.subTest(shell):
                script = "\n".join(f"__smartsh_answer '{line}'; echo \"said $?\"" for line in ANSWERS + FAILURES)
                said = [line for line in self.run_in(shell, script) if line.startswith("said")]
                self.assertEqual(said, ["said 0"] * len(ANSWERS) + ["said 1"] * len(FAILURES))

    def test_nothing_stray_beside_what_a_terminal_put_in_ps0(self) -> None:
        for before in (r"\e]133;C\e\\", r"\e]133;C\e\\\r", ""):
            script = f"PS0='{before}'\n" + "\n".join(SNIPPETS["bash"]) * 2 + "\nshown=\"${PS0@P}\"; printf '<%s>' \"$shown\"\n"
            done = subprocess.run(["bash", "--norc", "--noprofile", "-c", "[ \"${BASH_VERSINFO[0]}${BASH_VERSINFO[1]}\" -ge 44 ] || { echo '<old>'; exit; }\n" + script], capture_output=True, text=True, timeout=30)
            self.assertNotIn("smartsh", done.stdout, before)
            self.assertIn(">", done.stdout, done.stderr)

    def test_both_forms_of_your_own_right_arrow_come_back(self) -> None:
        version = subprocess.run(["bash", "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True).stdout.strip()
        if not version.isdigit() or int(version) < 4:
            self.skipTest("needs bash 4")
        keys = ("[C", "OC")
        mine = "\n".join(f"bind '\"\\e{key}\": backward-word'" for key in keys)
        text = mine + "\n" + "\n".join(SNIPPETS["bash"]) + "\n__smartsh_fix=x; __smartsh_key on; __smartsh_key off; bind -p | grep backward-word\n"
        out = subprocess.run(["bash", "--norc", "-i", "/dev/stdin"], input=text, capture_output=True, text=True, timeout=30).stdout
        for key in keys:
            self.assertIn(f'"\\e{key}": backward-word', out)


if __name__ == "__main__":
    unittest.main()
