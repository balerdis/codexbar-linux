import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codexbar_linux.config import (
    DEFAULT_PROVIDER_DISPLAY_PERCENT,
    DEFAULT_PROVIDER_DISPLAY_WINDOW,
    DEFAULT_PROVIDER_ICON_PROVIDER,
    DEFAULT_PROVIDER_ICON_PROGRESS,
    load_config,
)
from codexbar_linux.core.models import ProviderUsage, UsageWindow
from codexbar_linux.display import (
    icon_progress_percent,
    icon_status_used_percent,
    provider_icon_source_used_percent,
    visible_provider_percent,
    visible_provider_percent_label,
)
from codexbar_linux.icons import ensure_icon


class ConfigTest(unittest.TestCase):
    def test_provider_display_window_accepts_weekly(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"provider_display_window": "weekly"}))

            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.provider_display_window, "weekly")

    def test_provider_display_window_invalid_value_falls_back_to_default(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"provider_display_window": "daily"}))

            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.provider_display_window, DEFAULT_PROVIDER_DISPLAY_WINDOW)

    def test_provider_display_percent_accepts_remaining(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"provider_display_percent": "remaining"}))

            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.provider_display_percent, "remaining")

    def test_provider_display_percent_invalid_value_falls_back_to_default(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"provider_display_percent": "available"}))

            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.provider_display_percent, DEFAULT_PROVIDER_DISPLAY_PERCENT)

    def test_visible_provider_percent_returns_remaining_when_configured(self):
        self.assertEqual(visible_provider_percent(14, "remaining"), 86)

    def test_visible_provider_percent_invalid_basis_returns_used(self):
        self.assertEqual(visible_provider_percent(14, "available"), 14)

    def test_visible_provider_percent_label_marks_remaining_basis(self):
        self.assertEqual(visible_provider_percent_label(14, "remaining"), "86% remaining")

    def test_visible_provider_percent_label_marks_used_basis(self):
        self.assertEqual(visible_provider_percent_label(14, "used"), "14% used")

    def test_provider_icon_progress_accepts_display(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"provider_icon_progress": "display"}))

            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.provider_icon_progress, "display")

    def test_provider_icon_progress_invalid_value_falls_back_to_default(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"provider_icon_progress": "available"}))

            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.provider_icon_progress, DEFAULT_PROVIDER_ICON_PROGRESS)

    def test_provider_icon_provider_accepts_codex(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"provider_icon_provider": "codex"}))

            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.provider_icon_provider, "codex")

    def test_provider_icon_provider_invalid_value_falls_back_to_recommended(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"provider_icon_provider": "claude"}))

            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.provider_icon_provider, DEFAULT_PROVIDER_ICON_PROVIDER)

    def test_icon_progress_display_matches_configured_weekly_remaining(self):
        usage = ProviderUsage(
            provider="codex",
            source="test",
            primary=UsageWindow(used_percent=30),
            secondary=UsageWindow(used_percent=14),
        )

        pct = icon_progress_percent("display", [usage], "weekly", "remaining", 30)

        self.assertEqual(pct, 86)

    def test_icon_progress_remaining_falls_back_to_worst_used_percent(self):
        pct = icon_progress_percent("remaining", [], "weekly", "used", 82)

        self.assertEqual(pct, 18)

    def test_icon_progress_risk_uses_worst_used_percent(self):
        usage = ProviderUsage(
            provider="codex",
            source="test",
            secondary=UsageWindow(used_percent=14),
        )

        pct = icon_progress_percent("risk", [usage], "weekly", "remaining", 95)

        self.assertEqual(pct, 95)

    def test_codex_icon_source_uses_configured_weekly_window(self):
        codex = ProviderUsage(
            provider="codex",
            source="test",
            primary=UsageWindow(used_percent=91),
            secondary=UsageWindow(used_percent=14),
        )
        claude = ProviderUsage(
            provider="claude",
            source="test",
            primary=UsageWindow(used_percent=10),
            secondary=UsageWindow(used_percent=5),
        )

        self.assertEqual(
            provider_icon_source_used_percent("codex", [claude, codex], "weekly"), 14
        )
        self.assertEqual(
            icon_progress_percent("display", [claude, codex], "weekly", "remaining", 91, "codex"), 86
        )
        self.assertEqual(
            icon_status_used_percent("codex", [claude, codex], "weekly", 91), 14
        )

    def test_codex_icon_source_falls_back_to_codex_worst_window(self):
        codex = ProviderUsage(
            provider="codex",
            source="test",
            primary=UsageWindow(used_percent=22),
            tertiary=UsageWindow(used_percent=64),
        )

        self.assertEqual(provider_icon_source_used_percent("codex", [codex], "weekly"), 64)

    def test_missing_codex_preserves_all_provider_risk_fallback(self):
        claude = ProviderUsage(
            provider="claude",
            source="test",
            primary=UsageWindow(used_percent=15),
        )

        self.assertEqual(icon_progress_percent("risk", [claude], "weekly", "used", 88, "codex"), 88)
        self.assertEqual(icon_status_used_percent("codex", [claude], "weekly", 88), 88)

    def test_ensure_icon_generates_bounded_dynamic_percentage_file(self):
        with TemporaryDirectory() as tmp:
            path = ensure_icon(tmp, "ok", 120, theme="light")

        self.assertIn("icon-ok-100-", Path(path).name)


if __name__ == "__main__":
    unittest.main()
