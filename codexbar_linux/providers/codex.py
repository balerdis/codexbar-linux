"""Codex provider — fetches usage directly from OpenAI OAuth API.

Bypasses the official codexbar CLI because codexbar v0.24 on Linux only
supports the CLI PTY source, which broke with Codex CLI 0.128.0+.
"""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Optional

from ..core.models import ProviderUsage, UsageWindow
from ..core.resilience import RetryConfig, retry


def _load_auth_token() -> Optional[str]:
    """Read the access token from ~/.codex/auth.json."""
    auth_path = os.path.expanduser("~/.codex/auth.json")
    try:
        with open(auth_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None

    tokens = data.get("tokens")
    if isinstance(tokens, dict):
        token = tokens.get("access_token", "")
        if token:
            return token

    api_key = data.get("OPENAI_API_KEY", "")
    if api_key:
        return api_key

    return None


def _format_http_error(status_code: int, body: str) -> str:
    """Return a concise, user-actionable wham/usage HTTP error."""
    message = ""
    code = ""
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        payload = None

    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            raw_message = error.get("message")
            raw_code = error.get("code")
            if isinstance(raw_message, str):
                message = raw_message.strip()
            if isinstance(raw_code, str):
                code = raw_code.strip()

    if status_code == 401 and code == "token_expired":
        return "Codex auth expired. Run `codex login` to sign in again, then refresh Codex."

    detail = message or body[:300]
    if code:
        detail = f"{detail} ({code})"
    return f"wham/usage HTTP {status_code}: {detail}"


def _parse_window(win_data: dict) -> Optional[UsageWindow]:
    """Parse a window dict from the wham/usage API."""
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
    now = datetime.now(timezone.utc)
    reset_after = win_data.get("reset_after_seconds")
    if isinstance(reset_after, (int, float)):
        resets_at = now + timedelta(seconds=reset_after)
        mins = int(reset_after // 60)
        if mins < 60:
            reset_desc = f"resets in {mins}m"
        elif mins < 1440:
            reset_desc = f"resets in {mins // 60}h"
        else:
            reset_desc = f"resets in {mins // 1440}d"
    else:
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


@retry(RetryConfig(max_tries=3, backoff=1.0))
def fetch_codex_usage() -> list[ProviderUsage]:
    """Fetch Codex usage from OpenAI wham/usage API."""
    token = _load_auth_token()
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
        "User-Agent": "codexbar-linux/0.2",
    }
    req = urllib.request.Request(url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return [
            ProviderUsage(
                provider="codex",
                source="oauth",
                error=_format_http_error(exc.code, body),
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

    now = datetime.now(timezone.utc)
    email = data.get("email") or data.get("account_id")
    plan = data.get("plan_type", "")

    credits_info = data.get("credits") or {}
    credits_remaining: Optional[int] = None
    if isinstance(credits_info, dict):
        balance = credits_info.get("balance")
        if balance is not None:
            try:
                credits_remaining = int(float(balance))
            except (ValueError, TypeError):
                credits_remaining = None

    rate_limit = data.get("rate_limit") or {}
    primary = _parse_window(rate_limit.get("primary_window")) if isinstance(rate_limit, dict) else None
    secondary = _parse_window(rate_limit.get("secondary_window")) if isinstance(rate_limit, dict) else None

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
