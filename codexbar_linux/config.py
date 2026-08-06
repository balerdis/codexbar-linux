"""Local configuration for codexbar-linux."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .display import (
    DEFAULT_PROVIDER_DISPLAY_PERCENT,
    DEFAULT_PROVIDER_DISPLAY_WINDOW,
    DEFAULT_PROVIDER_ICON_PROVIDER,
    DEFAULT_PROVIDER_ICON_PROGRESS,
    PROVIDER_DISPLAY_PERCENTS,
    PROVIDER_DISPLAY_WINDOWS,
    PROVIDER_ICON_PROVIDERS,
    PROVIDER_ICON_PROGRESS_MODES,
)
from .sound import (
    DEFAULT_CELEBRATION_SOUND_EVENT,
    DEFAULT_CELEBRATION_SOUND_FILE,
    DEFAULT_CELEBRATION_SOUND_PLAYER,
    is_valid_sound_event,
    is_valid_sound_file,
    is_valid_sound_player,
)


CONFIG_PATH = Path.home() / ".config/codexbar-linux/config.json"
MIN_CELEBRATION_DURATION_MS = 1000
MAX_CELEBRATION_DURATION_MS = 8000
DEFAULT_CELEBRATION_DURATION_MS = 3000


@dataclass
class AppConfig:
    refresh_interval_seconds: int = 300
    threshold_info: int = 70
    threshold_warning: int = 85
    threshold_critical: int = 95
    reset_drop_percent: int = 50
    recovery_below_percent: int = 50
    provider_display_window: str = DEFAULT_PROVIDER_DISPLAY_WINDOW
    provider_display_percent: str = DEFAULT_PROVIDER_DISPLAY_PERCENT
    provider_icon_progress: str = DEFAULT_PROVIDER_ICON_PROGRESS
    provider_icon_provider: str = DEFAULT_PROVIDER_ICON_PROVIDER
    celebration_enabled: bool = True
    celebration_duration_ms: int = DEFAULT_CELEBRATION_DURATION_MS
    celebration_sound_enabled: bool = True
    celebration_sound_file: str = DEFAULT_CELEBRATION_SOUND_FILE
    celebration_sound_player: str = DEFAULT_CELEBRATION_SOUND_PLAYER
    celebration_sound_event: str = DEFAULT_CELEBRATION_SOUND_EVENT
    open_urls: dict[str, str] = field(default_factory=lambda: {
        "codex": "https://chatgpt.com/codex/settings/usage",
        "claude": "https://claude.ai/settings/usage",
        "claude-api": "https://console.anthropic.com/settings/usage",
        "gemini": "https://aistudio.google.com/",
        "gemini-api": "https://aistudio.google.com/app/apikey",
        "kiro": "https://kiro.dev/",
        "openai-api": "https://platform.openai.com/settings/organization/billing/overview",
        "opencode-go": "https://opencode.ai/workspace/wrk_01KEAF6115M0KXGH91W0881STM/go",
        "zen": "https://opencode.ai/workspace/wrk_01KEAF6115M0KXGH91W0881STM/billing",
    })


def load_config() -> AppConfig:
    if not CONFIG_PATH.exists():
        return AppConfig()
    try:
        data = json.loads(CONFIG_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return AppConfig()

    cfg = AppConfig()
    for key in (
        "refresh_interval_seconds",
        "threshold_info",
        "threshold_warning",
        "threshold_critical",
        "reset_drop_percent",
        "recovery_below_percent",
    ):
        value = data.get(key)
        if isinstance(value, int) and value > 0:
            setattr(cfg, key, value)
    if isinstance(data.get("open_urls"), dict):
        cfg.open_urls.update({k: v for k, v in data["open_urls"].items() if isinstance(k, str) and isinstance(v, str)})

    celebration_enabled = data.get("celebration_enabled")
    if isinstance(celebration_enabled, bool):
        cfg.celebration_enabled = celebration_enabled

    celebration_duration_ms = data.get("celebration_duration_ms")
    if isinstance(celebration_duration_ms, int) and not isinstance(celebration_duration_ms, bool):
        cfg.celebration_duration_ms = max(
            MIN_CELEBRATION_DURATION_MS,
            min(MAX_CELEBRATION_DURATION_MS, celebration_duration_ms),
        )

    celebration_sound_enabled = data.get("celebration_sound_enabled")
    if isinstance(celebration_sound_enabled, bool):
        cfg.celebration_sound_enabled = celebration_sound_enabled

    celebration_sound_file = data.get("celebration_sound_file")
    if is_valid_sound_file(celebration_sound_file):
        cfg.celebration_sound_file = celebration_sound_file

    celebration_sound_player = data.get("celebration_sound_player")
    if is_valid_sound_player(celebration_sound_player):
        cfg.celebration_sound_player = celebration_sound_player

    celebration_sound_event = data.get("celebration_sound_event")
    if is_valid_sound_event(celebration_sound_event):
        cfg.celebration_sound_event = celebration_sound_event

    provider_display_window = data.get("provider_display_window")
    if isinstance(provider_display_window, str):
        provider_display_window = provider_display_window.lower()
        if provider_display_window in PROVIDER_DISPLAY_WINDOWS:
            cfg.provider_display_window = provider_display_window

    provider_display_percent = data.get("provider_display_percent")
    if isinstance(provider_display_percent, str):
        provider_display_percent = provider_display_percent.lower()
        if provider_display_percent in PROVIDER_DISPLAY_PERCENTS:
            cfg.provider_display_percent = provider_display_percent

    provider_icon_progress = data.get("provider_icon_progress")
    if isinstance(provider_icon_progress, str):
        provider_icon_progress = provider_icon_progress.lower()
        if provider_icon_progress in PROVIDER_ICON_PROGRESS_MODES:
            cfg.provider_icon_progress = provider_icon_progress

    provider_icon_provider = data.get("provider_icon_provider")
    if isinstance(provider_icon_provider, str):
        provider_icon_provider = provider_icon_provider.lower()
        if provider_icon_provider in PROVIDER_ICON_PROVIDERS:
            cfg.provider_icon_provider = provider_icon_provider

    return cfg
