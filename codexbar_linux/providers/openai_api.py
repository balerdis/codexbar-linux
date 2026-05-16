"""OpenAI API Platform provider — fetches organization usage & costs.

Uses the official OpenAI Admin API (/v1/organization/costs) which requires
an Admin API key (not a regular API key). Generate one at:
https://platform.openai.com/settings/organization/admin-keys
"""

import json
import logging
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ..core.models import ProviderUsage, UsageWindow
from ..core.resilience import RetryConfig, retry

logger = logging.getLogger("codexbar-linux")

OPENAI_API_BASE = "https://api.openai.com"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) codexbar-linux/0.2"


def _load_admin_key() -> Optional[str]:
    """Load OpenAI Admin API key from env or private file."""
    key = os.environ.get("OPENAI_ADMIN_API_KEY", "").strip()
    if key:
        return key

    key_path = Path.home() / ".local/share/codexbar-linux/openai_admin_key"
    try:
        mode = key_path.stat().st_mode
        if mode & 0o077:
            logger.warning("OpenAI admin key file %s has unsafe permissions", key_path)
            return None
        key = key_path.read_text().strip()
    except OSError:
        return None
    return key if key else None


@retry(RetryConfig(max_tries=3, backoff=1.0))
def fetch_openai_api_usage() -> list[ProviderUsage]:
    """Fetch OpenAI organization costs for the current month."""
    admin_key = _load_admin_key()
    if not admin_key:
        return [
            ProviderUsage(
                provider="openai-api",
                source="admin-api",
                error="OPENAI_ADMIN_API_KEY not set. Generate at platform.openai.com/settings/organization/admin-keys",
            )
        ]

    now = datetime.now(timezone.utc)
    # Start of current month
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    start_ts = int(start_of_month.timestamp())
    end_ts = int(now.timestamp())

    url = (
        f"{OPENAI_API_BASE}/v1/organization/costs"
        f"?start_time={start_ts}&end_time={end_ts}&bucket_width=1d&limit=31"
    )
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {admin_key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:500]
        logger.warning("OpenAI Admin API HTTP %s: %s", exc.code, body)
        return [
            ProviderUsage(
                provider="openai-api",
                source="admin-api",
                error=f"OpenAI Admin API HTTP {exc.code}: {body}",
            )
        ]
    except urllib.error.URLError as exc:
        logger.warning("OpenAI Admin API network error: %s", exc.reason)
        return [
            ProviderUsage(
                provider="openai-api",
                source="admin-api",
                error=f"OpenAI Admin API network error: {exc.reason}",
            )
        ]
    except (TimeoutError, OSError) as exc:
        logger.warning("OpenAI Admin API timeout/OS error: %s", exc)
        return [
            ProviderUsage(
                provider="openai-api",
                source="admin-api",
                error=f"OpenAI Admin API timeout: {exc}",
            )
        ]
    except Exception as exc:
        logger.exception("OpenAI Admin API unexpected error")
        return [
            ProviderUsage(
                provider="openai-api",
                source="admin-api",
                error=f"OpenAI Admin API unexpected error: {exc}",
            )
        ]

    buckets = data.get("data", [])
    if not isinstance(buckets, list):
        return [
            ProviderUsage(
                provider="openai-api",
                source="admin-api",
                error="Invalid costs response",
            )
        ]

    total_cost_usd = 0.0
    for bucket in buckets:
        if not isinstance(bucket, dict):
            continue
        results = bucket.get("results", [])
        if not isinstance(results, list):
            continue
        for item in results:
            if not isinstance(item, dict):
                continue
            # Admin API costs: amount can be a string (cents) or a dict
            raw_amount = item.get("amount")
            if raw_amount is None:
                continue
            try:
                if isinstance(raw_amount, dict):
                    # If amount is a dict, try common keys
                    for key in ("value", "amount", "total", "cost"):
                        val = raw_amount.get(key)
                        if val is not None:
                            total_cost_usd += float(val) / 100.0
                            break
                else:
                    total_cost_usd += float(raw_amount) / 100.0
            except (ValueError, TypeError):
                logger.debug("OpenAI API: skipping unparseable amount %r", raw_amount)
                continue

    logger.info("OpenAI API: month-to-date cost $%.2f", total_cost_usd)

    return [
        ProviderUsage(
            provider="openai-api",
            source="admin-api",
            primary=UsageWindow(
                used_percent=0,  # No fixed limit to compute percent against
                reset_description=f"${total_cost_usd:.2f} this month",
            ),
            balance_usd=total_cost_usd,
            updated_at=datetime.now(timezone.utc),
        )
    ]
