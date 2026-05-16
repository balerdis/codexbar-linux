"""Claude API provider — fetches organization usage & cost via Admin API.

Requires an Anthropic Admin API key (sk-ant-admin...) to access
/v1/organizations/cost_report and optionally /v1/organizations/usage_report/messages.
"""

import json
import logging
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

from ..core.models import ProviderUsage, UsageWindow
from ..core.resilience import RetryConfig, retry

logger = logging.getLogger("codexbar-linux")

ANTHROPIC_API_BASE = "https://api.anthropic.com"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) codexbar-linux/0.2"


def _load_admin_key() -> Optional[str]:
    """Load Anthropic Admin API key from env or private file."""
    key = os.environ.get("ANTHROPIC_ADMIN_API_KEY", "").strip()
    if key:
        return key

    key_path = Path.home() / ".local/share/codexbar-linux/anthropic_admin_key"
    try:
        mode = key_path.stat().st_mode
        if mode & 0o077:
            logger.warning("Anthropic admin key file %s has unsafe permissions", key_path)
            return None
        key = key_path.read_text().strip()
    except OSError:
        return None
    return key if key else None


@retry(RetryConfig(max_tries=3, backoff=1.0))
def fetch_claude_api_usage() -> list[ProviderUsage]:
    """Fetch Claude organization cost for the current month."""
    api_key = _load_admin_key()
    if not api_key:
        return [
            ProviderUsage(
                provider="claude-api",
                source="api",
                error="ANTHROPIC_ADMIN_API_KEY not set",
            )
        ]

    now = datetime.now(timezone.utc)
    # Start of current month
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    start_iso = start_of_month.strftime("%Y-%m-%dT%H:%M:%SZ")
    end_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    url = (
        f"{ANTHROPIC_API_BASE}/v1/organizations/cost_report"
        f"?starting_at={start_iso}&ending_at={end_iso}&bucket_width=1d"
    )
    req = urllib.request.Request(
        url,
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        logger.warning("Claude Admin API HTTP %s: %s", exc.code, body)
        return [
            ProviderUsage(
                provider="claude-api",
                source="api",
                error=f"Claude Admin API HTTP {exc.code}: {body}",
            )
        ]
    except urllib.error.URLError as exc:
        logger.warning("Claude Admin API network error: %s", exc.reason)
        return [
            ProviderUsage(
                provider="claude-api",
                source="api",
                error=f"Claude Admin API network error: {exc.reason}",
            )
        ]
    except (TimeoutError, OSError) as exc:
        logger.warning("Claude Admin API timeout/OS error: %s", exc)
        return [
            ProviderUsage(
                provider="claude-api",
                source="api",
                error=f"Claude Admin API timeout: {exc}",
            )
        ]
    except Exception as exc:
        logger.exception("Claude Admin API unexpected error")
        return [
            ProviderUsage(
                provider="claude-api",
                source="api",
                error=f"Claude Admin API unexpected error: {exc}",
            )
        ]

    buckets = data.get("data", [])
    if not isinstance(buckets, list):
        return [
            ProviderUsage(
                provider="claude-api",
                source="api",
                error="Invalid cost report response",
            )
        ]

    total_cost_cents = 0.0
    for bucket in buckets:
        if not isinstance(bucket, dict):
            continue
        results = bucket.get("results", [])
        if not isinstance(results, list):
            continue
        for item in results:
            if not isinstance(item, dict):
                continue
            amount = item.get("amount")
            if amount is not None:
                total_cost_cents += float(amount)

    # Amount is in lowest currency units (cents) as decimal string
    total_cost_usd = total_cost_cents / 100.0

    logger.info("Claude API: month-to-date cost $%.2f", total_cost_usd)

    return [
        ProviderUsage(
            provider="claude-api",
            source="api",
            primary=UsageWindow(
                used_percent=0,  # No fixed limit to compute percent against
                reset_description=f"${total_cost_usd:.2f} this month",
            ),
            balance_usd=total_cost_usd,
            updated_at=datetime.now(timezone.utc),
        )
    ]
