"""Gemini provider — delegates to official codexbar CLI."""

from .generic_cli import fetch_via_codexbar_cli


def fetch_gemini_usage():
    return fetch_via_codexbar_cli("gemini")
