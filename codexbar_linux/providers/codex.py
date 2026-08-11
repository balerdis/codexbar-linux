"""Codex provider — delegates to the current official CodexBar CLI.

The legacy direct ``wham/usage`` request reads the static access token in
``~/.codex/auth.json``. Modern Codex CLI sessions can refresh credentials while
that token is stale, which produced a false "Codex auth expired" notification.
The official CodexBar CLI understands the current Codex OAuth flow and reports
usage correctly, so it is the authoritative source for this tray application.
"""

from .generic_cli import fetch_via_codexbar_cli


def fetch_codex_usage():
    """Fetch Codex usage through the official CodexBar CLI."""
    return fetch_via_codexbar_cli("codex")
