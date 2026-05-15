"""Wrapper around the official codexbar CLI.

For Codex we now bypass the official CLI entirely and hit the OpenAI
OAuth API directly, because codexbar v0.24 on Linux only supports the
CLI PTY source which broke with Codex CLI 0.128.0+.
"""

import json
import os
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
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


# ---------------------------------------------------------------------------
# Codex OAuth direct fetch (bypasses broken codexbar CLI on Linux)
# ---------------------------------------------------------------------------


def _load_codex_auth_token() -> Optional[str]:
    """Read the access token from ~/.codex/auth.json."""
    auth_path = os.path.expanduser("~/.codex/auth.json")
    try:
        with open(auth_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None

    # Newer format: tokens dict
    tokens = data.get("tokens")
    if isinstance(tokens, dict):
        token = tokens.get("access_token", "")
        if token:
            return token

    # Legacy / API-key only format
    api_key = data.get("OPENAI_API_KEY", "")
    if api_key:
        return api_key

    return None


def _fetch_codex_oauth() -> list[ProviderUsage]:
    """Fetch Codex usage directly from OpenAI wham/usage API."""
    token = _load_codex_auth_token()
    if not token:
        return [
            ProviderUsage(
                provider="codex",
                source="oauth",
                error="No access token found in ~/.codex/auth.json",
            )
        ]

    url = "https://chatgpt.com/backend-api/wham/usage"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    req = urllib.request.Request(url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        return [
            ProviderUsage(
                provider="codex",
                source="oauth",
                error=f"wham/usage HTTP {exc.code}: {body}",
            )
        ]
    except urllib.error.URLError as exc:
        return [
            ProviderUsage(
                provider="codex",
                source="oauth",
                error=f"wham/usage network error: {exc.reason}",
            )
        ]
    except json.JSONDecodeError as exc:
        return [
            ProviderUsage(
                provider="codex",
                source="oauth",
                error=f"wham/usage JSON decode: {exc}",
            )
        ]

    # Parse response into ProviderUsage
    now = datetime.now(timezone.utc)

    email = data.get("email") or data.get("account_id")
    plan = data.get("plan_type", "")

    # Credits
    credits_info = data.get("credits") or {}
    credits_remaining: Optional[int] = None
    if isinstance(credits_info, dict):
        balance = credits_info.get("balance")
        if balance is not None:
            try:
                credits_remaining = int(balance)
            except (ValueError, TypeError):
                credits_remaining = None

    # Rate limits: codex returns primary_window (5h) and secondary_window (weekly)
    rate_limit = data.get("rate_limit") or {}

    def _parse_window_from_api(win_data: dict) -> Optional[UsageWindow]:
        if not win_data:
            return None
        pct = win_data.get("used_percent")
        if pct is None:
            return None
        try:
            pct = int(pct)
        except (ValueError, TypeError):
            pct = 0

        window_secs = win_data.get("limit_window_seconds")
        window_minutes = None
        if isinstance(window_secs, (int, float)):
            window_minutes = int(window_secs // 60)

        reset_desc = ""
        resets_at: Optional[datetime] = None
        reset_after = win_data.get("reset_after_seconds")
        if isinstance(reset_after, (int, float)):
            resets_at = now + __import__("datetime").timedelta(seconds=reset_after)
            mins = int(reset_after // 60)
            if mins < 60:
                reset_desc = f"resets in {mins}m"
            elif mins < 1440:
                reset_desc = f"resets in {mins // 60}h"
            else:
                reset_desc = f"resets in {mins // 1440}d"
        else:
            # Fallback: try unix timestamp reset_at
            reset_ts = win_data.get("reset_at")
            if isinstance(reset_ts, (int, float)):
                resets_at = datetime.fromtimestamp(reset_ts, tz=timezone.utc)
                reset_desc = "resets soon"

        return UsageWindow(
            used_percent=pct,
            window_minutes=window_minutes,
            reset_description=reset_desc,
            resets_at=resets_at,
        )

    primary = _parse_window_from_api(rate_limit.get("primary_window")) if isinstance(rate_limit, dict) else None
    secondary = _parse_window_from_api(rate_limit.get("secondary_window")) if isinstance(rate_limit, dict) else None

    return [
        ProviderUsage(
            provider="codex",
            source="oauth",
            account_email=email,
            login_method=plan,
            primary=primary,
            secondary=secondary,
            credits_remaining=credits_remaining,
            updated_at=now,
        )
    ]


# ---------------------------------------------------------------------------
# Generic codexbar CLI wrapper (used for claude / gemini / kiro)
# ---------------------------------------------------------------------------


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
    # NOTE(caio, 2026-05-15): Codex CLI 0.128.0+ removed the interactive TUI flags
    # (-s read-only, -a untrusted) and the /status command. The official codexbar
    # v0.24 on Linux only supports CLI PTY and therefore breaks. We bypass it
    # entirely for "codex" and hit the OpenAI OAuth API directly.
    if provider == "codex":
        return _fetch_codex_oauth()

    cmd = ["codexbar", "usage", "--provider", provider, "--format", "json"]
    if provider == "claude":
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
