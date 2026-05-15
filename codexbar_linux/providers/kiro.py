"""Kiro provider — delegates to official codexbar CLI."""

from .generic_cli import fetch_via_codexbar_cli


def fetch_kiro_usage():
    return fetch_via_codexbar_cli("kiro")
