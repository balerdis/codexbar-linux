"""Wrapper around the official codexbar CLI."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .path_env import enriched_env


@dataclass
class UsageWindow:
    used_percent: int
    window_minutes: Optional[int] = None
    reset_description: str = ""
    resets_at: Optional[datetime] = None


@dataclass
class ProviderUsage:
    provider: str
    source: str
    version: Optional[str] = None
    account_email: Optional[str] = None
    login_method: Optional[str] = None
    primary: Optional[UsageWindow] = None
    secondary: Optional[UsageWindow] = None
    tertiary: Optional[UsageWindow] = None
    credits_remaining: Optional[int] = None
    updated_at: Optional[datetime] = None
    error: Optional[str] = None


# Providers known to work on Linux via codexbar CLI
_LINUX_PROVIDERS = ["codex", "claude", "gemini", "kiro"]


def _parse_window(data: dict) -> Optional[UsageWindow]:
    if not data:
        return None
    resets_at = None
    raw_reset = data.get("resetsAt")
    if raw_reset:
        try:
            resets_at = datetime.fromisoformat(raw_reset.replace("Z", "+00:00"))
        except ValueError:
            pass
    return UsageWindow(
        used_percent=int(data.get("usedPercent", 0)),
        window_minutes=data.get("windowMinutes"),
        reset_description=data.get("resetDescription", ""),
        resets_at=resets_at,
    )


def _parse_item(item: dict) -> ProviderUsage:
    error = None
    err_data = item.get("error")
    if err_data:
        error = err_data.get("message", str(err_data))

    usage_data = item.get("usage") or {}
    identity = usage_data.get("identity") or {}
    updated_at = None
    raw_updated = usage_data.get("updatedAt")
    if raw_updated:
        try:
            updated_at = datetime.fromisoformat(raw_updated.replace("Z", "+00:00"))
        except ValueError:
            pass

    return ProviderUsage(
        provider=item.get("provider", "unknown"),
        source=item.get("source", ""),
        version=item.get("version"),
        account_email=identity.get("accountEmail") or usage_data.get("accountEmail"),
        login_method=identity.get("loginMethod") or usage_data.get("loginMethod"),
        primary=_parse_window(usage_data.get("primary")),
        secondary=_parse_window(usage_data.get("secondary")),
        tertiary=_parse_window(usage_data.get("tertiary")),
        credits_remaining=usage_data.get("credits", {}).get("remaining")
        if isinstance(usage_data.get("credits"), dict)
        else None,
        updated_at=updated_at,
        error=error,
    )


def _run_codexbar(provider: str) -> list[ProviderUsage]:
    """Run codexbar for a single provider, forcing CLI source where possible."""
    cmd = ["codexbar", "usage", "--provider", provider, "--format", "json"]
    if provider in ("codex", "claude"):
        cmd += ["--source", "cli"]

    env = enriched_env()

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            env=env,
        )
    except FileNotFoundError:
        raise RuntimeError("codexbar CLI not found in PATH")
    except subprocess.TimeoutExpired:
        raise RuntimeError("codexbar CLI timed out")

    stdout = result.stdout.strip()
    json_start = stdout.find("[")
    json_end = stdout.rfind("]")
    if json_start == -1 or json_end == -1 or json_end <= json_start:
        output = stdout or result.stderr.strip()
        return [
            ProviderUsage(
                provider=provider,
                source="",
                error=f"No JSON in output: {output[:200]}",
            )
        ]

    raw = stdout[json_start : json_end + 1]
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [
            ProviderUsage(
                provider=provider,
                source="",
                error=f"JSON parse error: {exc}",
            )
        ]

    return [_parse_item(item) for item in items]


def fetch_all() -> list[ProviderUsage]:
    """Fetch usage for all supported Linux providers."""
    by_provider: dict[str, list[ProviderUsage]] = {}
    with ThreadPoolExecutor(max_workers=len(_LINUX_PROVIDERS)) as executor:
        futures = {executor.submit(_run_codexbar, provider): provider for provider in _LINUX_PROVIDERS}
        for future in as_completed(futures):
            provider = futures[future]
            try:
                by_provider[provider] = future.result()
            except RuntimeError as exc:
                by_provider[provider] = [
                    ProviderUsage(
                        provider=provider,
                        source="",
                        error=str(exc),
                    )
                ]

    usages: list[ProviderUsage] = []
    for provider in _LINUX_PROVIDERS:
        usages.extend(by_provider.get(provider, []))
    return usages
