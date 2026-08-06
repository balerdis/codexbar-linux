import subprocess
import unittest
from unittest.mock import patch

from codexbar_linux.providers.generic_cli import fetch_via_codexbar_cli


class GenericCliProviderTest(unittest.TestCase):
    def test_uses_login_path_resolution_and_executes_resolved_binary(self):
        resolved_path = "/home/linuxbrew/.linuxbrew/bin/codexbar"
        enriched_path = "/home/linuxbrew/.linuxbrew/bin:/usr/bin"
        completed = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout='[{"provider":"claude","usage":{"primary":{"usedPercent":12}}}]',
            stderr="",
        )

        with patch.dict("os.environ", {"PATH": "/usr/bin"}, clear=False), \
             patch("codexbar_linux.providers.generic_cli.resolve_binary", return_value=resolved_path) as resolve, \
             patch("codexbar_linux.providers.generic_cli.enriched_env", return_value={"PATH": enriched_path}) as env, \
             patch("codexbar_linux.providers.generic_cli.subprocess.run", return_value=completed) as run:
            usage = fetch_via_codexbar_cli("claude", force_cli=True)

        resolve.assert_called_once_with("codexbar")
        env.assert_called_once_with()
        run.assert_called_once_with(
            [resolved_path, "usage", "--provider", "claude", "--format", "json", "--source", "cli"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30.0,
            env={"PATH": enriched_path},
        )
        self.assertEqual(usage[0].provider, "claude")
        self.assertEqual(usage[0].primary.used_percent, 12)

    def test_raises_when_login_path_resolution_cannot_find_codexbar(self):
        with patch("codexbar_linux.providers.generic_cli.resolve_binary", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "codexbar CLI not found in PATH"):
                fetch_via_codexbar_cli("gemini")


if __name__ == "__main__":
    unittest.main()
