"""Local configuration for codexbar-linux."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .display import (
    DEFAULT_PROVIDER_DISPLAY_PERCENT,
    DEFAULT_PROVIDER_DISPLAY_WINDOW,
    DEFAULT_PROVIDER_ICON_PROGRESS,
    PROVIDER_DISPLAY_PERCENTS,
    PROVIDER_DISPLAY_WINDOWS,
    PROVIDER_ICON_PROGRESS_MODES,
)


CONFIG_PATH = Path.home() / ".config/codexbar-linux/config.json"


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

    return cfg
