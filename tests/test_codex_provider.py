import io
import unittest
import urllib.error
from unittest.mock import patch

from codexbar_linux.providers.codex import fetch_codex_usage


class CodexProviderTest(unittest.TestCase):
    def test_token_expired_http_error_is_human_readable(self):
        body = b'{"error":{"message":"Provided authentication token is expired. Please try signing in again.","code":"token_expired"},"status":401}'
        error = urllib.error.HTTPError(
            url="https://chatgpt.com/backend-api/wham/usage",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=io.BytesIO(body),
        )

        with patch("codexbar_linux.providers.codex._load_auth_token", return_value="expired-token"), \
             patch("urllib.request.urlopen", side_effect=error):
            usage = fetch_codex_usage()[0]

        self.assertEqual(usage.provider, "codex")
        self.assertEqual(usage.source, "oauth")
        self.assertEqual(
            usage.error,
            "Codex auth expired. Run `codex login` to sign in again, then refresh Codex.",
        )

    def test_generic_json_http_error_prefers_message_and_code(self):
        body = b'{"error":{"message":"Something broke","code":"bad_thing"},"status":500}'
        error = urllib.error.HTTPError(
            url="https://chatgpt.com/backend-api/wham/usage",
            code=500,
            msg="Server Error",
            hdrs={},
            fp=io.BytesIO(body),
        )

        with patch("codexbar_linux.providers.codex._load_auth_token", return_value="token"), \
             patch("urllib.request.urlopen", side_effect=error):
            usage = fetch_codex_usage()[0]

        self.assertEqual(usage.error, "wham/usage HTTP 500: Something broke (bad_thing)")


if __name__ == "__main__":
    unittest.main()
