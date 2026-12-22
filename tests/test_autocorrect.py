import unittest

from smartsh.autocorrect import maybe_autocorrect
from smartsh.defaults import DEFAULT_TYPO_MAP


class AutocorrectTests(unittest.TestCase):
    def test_dokcer_typo_is_corrected(self):
        corrected, reason = maybe_autocorrect(
            "dokcer ps",
            DEFAULT_TYPO_MAP,
            ["docker"],
            0.78,
        )

        self.assertEqual(corrected, "docker ps")
        self.assertIsNotNone(reason)


if __name__ == "__main__":
    unittest.main()
