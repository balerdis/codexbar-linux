"""Claude provider — delegates to official codexbar CLI with --source cli."""

from .generic_cli import fetch_via_codexbar_cli


def fetch_claude_usage():
    return fetch_via_codexbar_cli("claude", force_cli=True)
