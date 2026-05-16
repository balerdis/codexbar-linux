"""Local configuration for codexbar-linux."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


CONFIG_PATH = Path.home() / ".config/codexbar-linux/config.json"


@dataclass
class AppConfig:
    refresh_interval_seconds: int = 300
    threshold_info: int = 70
    threshold_warning: int = 85
    threshold_critical: int = 95
    reset_drop_percent: int = 50
    recovery_below_percent: int = 50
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
    return cfg
