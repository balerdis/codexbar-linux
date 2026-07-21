import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codexbar_linux.celebration import should_celebrate_reset
from codexbar_linux.config import (
    DEFAULT_CELEBRATION_DURATION_MS,
    MAX_CELEBRATION_DURATION_MS,
    MIN_CELEBRATION_DURATION_MS,
    load_config,
)
from codexbar_linux.sound import (
    DEFAULT_CELEBRATION_SOUND_EVENT,
    DEFAULT_CELEBRATION_SOUND_FILE,
    DEFAULT_CELEBRATION_SOUND_PLAYER,
    is_valid_sound_event,
    is_valid_sound_player,
    play_celebration_sound,
    resolve_celebration_sound_file,
)


class CelebrationConfigTest(unittest.TestCase):
    def test_celebration_and_sound_are_enabled_by_default(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "missing-config.json"
            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertTrue(config.celebration_enabled)
        self.assertEqual(config.celebration_duration_ms, DEFAULT_CELEBRATION_DURATION_MS)
        self.assertTrue(config.celebration_sound_enabled)
        self.assertEqual(DEFAULT_CELEBRATION_SOUND_FILE, "assets/sounds/celebration.ogg")
        self.assertEqual(config.celebration_sound_file, "assets/sounds/celebration.ogg")
        self.assertEqual(config.celebration_sound_player, DEFAULT_CELEBRATION_SOUND_PLAYER)
        self.assertEqual(config.celebration_sound_event, DEFAULT_CELEBRATION_SOUND_EVENT)

    def test_celebration_config_accepts_enabled_and_clamps_duration(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"celebration_enabled": True, "celebration_duration_ms": 9000}))
            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertTrue(config.celebration_enabled)
        self.assertEqual(config.celebration_duration_ms, MAX_CELEBRATION_DURATION_MS)

    def test_celebration_config_allows_disabling_visual_and_sound_effects(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({
                "celebration_enabled": False,
                "celebration_sound_enabled": False,
            }))
            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertFalse(config.celebration_enabled)
        self.assertFalse(config.celebration_sound_enabled)

    def test_celebration_config_clamps_low_duration_and_ignores_invalid_values(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"celebration_enabled": "yes", "celebration_duration_ms": 1}))
            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertTrue(config.celebration_enabled)
        self.assertEqual(config.celebration_duration_ms, MIN_CELEBRATION_DURATION_MS)

    def test_invalid_celebration_duration_uses_default(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({"celebration_duration_ms": "forever"}))
            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.celebration_duration_ms, DEFAULT_CELEBRATION_DURATION_MS)

    def test_celebration_sound_config_accepts_safe_values_and_ignores_invalid_ones(self):
        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({
                "celebration_sound_enabled": False,
                "celebration_sound_file": "/tmp/custom-celebration.ogg",
                "celebration_sound_player": "ffplay",
                "celebration_sound_event": "bell",
            }))
            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertFalse(config.celebration_sound_enabled)
        self.assertEqual(config.celebration_sound_file, "/tmp/custom-celebration.ogg")
        self.assertEqual(config.celebration_sound_player, "ffplay")
        self.assertEqual(config.celebration_sound_event, "bell")

        with TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps({
                "celebration_sound_file": "\u0000",
                "celebration_sound_player": "paplay;rm-rf",
                "celebration_sound_event": "complete;rm-rf",
            }))
            with patch("codexbar_linux.config.CONFIG_PATH", config_path):
                config = load_config()

        self.assertEqual(config.celebration_sound_event, DEFAULT_CELEBRATION_SOUND_EVENT)
        self.assertEqual(config.celebration_sound_file, DEFAULT_CELEBRATION_SOUND_FILE)
        self.assertEqual(config.celebration_sound_player, DEFAULT_CELEBRATION_SOUND_PLAYER)


class CelebrationSoundTest(unittest.TestCase):
    def test_sound_event_validation_allows_only_safe_event_names(self):
        self.assertTrue(is_valid_sound_event(""))
        self.assertTrue(is_valid_sound_event("complete"))
        self.assertTrue(is_valid_sound_event("window-slide_2"))
        self.assertFalse(is_valid_sound_event("complete;rm-rf"))
        self.assertFalse(is_valid_sound_event("../complete"))
        self.assertFalse(is_valid_sound_event(1))

    def test_relative_sound_file_resolves_under_install_dir(self):
        with TemporaryDirectory() as tmp:
            install_dir = Path(tmp)
            asset = install_dir / "assets/sounds/celebration.ogg"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b"sound")

            resolved = resolve_celebration_sound_file("assets/sounds/celebration.ogg", install_dir)

        self.assertEqual(resolved, asset)

    def test_empty_sound_file_means_no_file_playback(self):
        self.assertIsNone(resolve_celebration_sound_file(""))

    @patch("codexbar_linux.sound._play_sound_event")
    def test_empty_sound_file_and_event_do_not_use_legacy_playback(self, play_event):
        self.assertFalse(play_celebration_sound("", event=""))
        play_event.assert_not_called()

    def test_relative_sound_file_cannot_escape_install_dir(self):
        with TemporaryDirectory() as tmp:
            self.assertIsNone(resolve_celebration_sound_file("../celebration.ogg", Path(tmp)))

    def test_missing_sound_file_is_rejected(self):
        with TemporaryDirectory() as tmp:
            self.assertIsNone(resolve_celebration_sound_file("assets/sounds/missing.ogg", Path(tmp)))

    @patch("codexbar_linux.sound.shutil.which", return_value="/usr/bin/paplay")
    @patch("codexbar_linux.sound.subprocess.Popen")
    def test_sound_playback_uses_safe_non_shell_arguments(self, popen, _which):
        with TemporaryDirectory() as tmp:
            install_dir = Path(tmp)
            asset = install_dir / "assets/sounds/celebration.ogg"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b"sound")
            with patch("codexbar_linux.sound.DEFAULT_INSTALL_DIR", install_dir):
                self.assertTrue(play_celebration_sound("assets/sounds/celebration.ogg"))

        popen.assert_called_once()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], ["/usr/bin/paplay", str(asset)])
        self.assertNotIn("shell", kwargs)

    def test_sound_player_validation_rejects_shell_syntax(self):
        self.assertTrue(is_valid_sound_player("paplay"))
        self.assertFalse(is_valid_sound_player("paplay;rm-rf"))

    @patch("codexbar_linux.sound.shutil.which", return_value=None)
    def test_missing_sound_player_does_not_start_playback(self, _which):
        with TemporaryDirectory() as tmp:
            install_dir = Path(tmp)
            asset = install_dir / "assets/sounds/celebration.ogg"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b"sound")
            with patch("codexbar_linux.sound.DEFAULT_INSTALL_DIR", install_dir):
                self.assertFalse(play_celebration_sound("assets/sounds/celebration.ogg"))


class CelebrationTriggerTest(unittest.TestCase):
    def test_triggers_for_enabled_codex_reset(self):
        self.assertTrue(should_celebrate_reset("codex:weekly", 80, 0, 50, True))

    def test_does_not_trigger_on_first_observation_or_non_codex_window(self):
        self.assertFalse(should_celebrate_reset("codex:weekly", None, 0, 50, True))
        self.assertFalse(should_celebrate_reset("claude:weekly", 80, 0, 50, True))

    def test_does_not_trigger_without_enabled_celebration_or_reset_condition(self):
        self.assertFalse(should_celebrate_reset("codex:weekly", 80, 0, 50, False))
        self.assertFalse(should_celebrate_reset("codex:weekly", 80, 20, 50, True))
        self.assertFalse(should_celebrate_reset("codex:weekly", 49, 0, 50, True))


if __name__ == "__main__":
    unittest.main()
