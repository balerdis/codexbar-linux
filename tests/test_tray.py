import unittest

from codexbar_linux.tray import TrayApp


class TrayIconPathTest(unittest.TestCase):
    def test_risk_icon_without_builder_uses_status_percent(self):
        app = TrayApp(
            icon_paths={"critical": "/icons/critical.svg"},
            on_refresh=lambda: None,
            on_refresh_provider=lambda _provider: None,
            on_refresh_opencode=lambda: None,
            on_quit=lambda: None,
            provider_icon_progress="risk",
        )

        self.assertEqual(app._icon_path(95, 95), "/icons/critical.svg")


if __name__ == "__main__":
    unittest.main()
