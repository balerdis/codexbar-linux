import unittest
from unittest.mock import patch

from codexbar_linux.core.models import ProviderUsage
from codexbar_linux.providers.codex import fetch_codex_usage


class CodexProviderTest(unittest.TestCase):
    def test_delegates_to_official_codexbar_cli(self):
        expected = [ProviderUsage(provider="codex", source="oauth")]
        with patch(
            "codexbar_linux.providers.codex.fetch_via_codexbar_cli",
            return_value=expected,
        ) as fetch:
            usage = fetch_codex_usage()

        self.assertIs(usage, expected)
        fetch.assert_called_once_with("codex")


if __name__ == "__main__":
    unittest.main()
