"""OpenAI API Platform provider — fetches credit balance & usage.

Uses the undocumented /v1/dashboard/billing/credit_grants endpoint with a
regular API key to show prepaid credit balance remaining.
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


def _load_api_key() -> Optional[str]:
    """Load OpenAI API key from env or private file."""
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key:
        return key

    key_path = Path.home() / ".local/share/codexbar-linux/openai_api_key"
    try:
        mode = key_path.stat().st_mode
        if mode & 0o077:
            logger.warning("OpenAI API key file %s has unsafe permissions", key_path)
            return None
        key = key_path.read_text().strip()
    except OSError:
        return None
    return key if key else None


@retry(RetryConfig(max_tries=3, backoff=1.0))
def fetch_openai_api_usage() -> list[ProviderUsage]:
    """Fetch OpenAI API Platform credit balance."""
    api_key = _load_api_key()
    if not api_key:
        return [
            ProviderUsage(
                provider="openai-api",
                source="api",
                error="OPENAI_API_KEY not set",
            )
        ]

    url = f"{OPENAI_API_BASE}/v1/dashboard/billing/credit_grants"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        logger.warning("OpenAI API billing HTTP %s: %s", exc.code, body)
        return [
            ProviderUsage(
                provider="openai-api",
                source="api",
                error=f"OpenAI billing HTTP {exc.code}: {body}",
            )
        ]
    except urllib.error.URLError as exc:
        logger.warning("OpenAI API billing network error: %s", exc.reason)
        return [
            ProviderUsage(
                provider="openai-api",
                source="api",
                error=f"OpenAI billing network error: {exc.reason}",
            )
        ]
    except (TimeoutError, OSError) as exc:
        logger.warning("OpenAI API billing timeout/OS error: %s", exc)
        return [
            ProviderUsage(
                provider="openai-api",
                source="api",
                error=f"OpenAI billing timeout: {exc}",
            )
        ]
    except Exception as exc:
        logger.exception("OpenAI API billing unexpected error")
        return [
            ProviderUsage(
                provider="openai-api",
                source="api",
                error=f"OpenAI billing unexpected error: {exc}",
            )
        ]

    grants = data.get("grants", [])
    if not isinstance(grants, list) or not grants:
        return [
            ProviderUsage(
                provider="openai-api",
                source="api",
                error="No credit grants found",
            )
        ]

    # Sum up all grants
    total_granted = 0.0
    total_used = 0.0
    for grant in grants:
        if not isinstance(grant, dict):
            continue
        granted = grant.get("grant_amount")
        used = grant.get("used_amount")
        if granted is not None:
            total_granted += float(granted)
        if used is not None:
            total_used += float(used)

    total_available = max(0.0, total_granted - total_used)
    used_percent = 0
    if total_granted > 0:
        used_percent = min(100, int((total_used / total_granted) * 100))

    logger.info(
        "OpenAI API: granted=$%.2f used=$%.2f available=$%.2f (%d%%)",
        total_granted,
        total_used,
        total_available,
        used_percent,
    )

    return [
        ProviderUsage(
            provider="openai-api",
            source="api",
            primary=UsageWindow(
                used_percent=used_percent,
                reset_description=f"${total_used:.2f} / ${total_granted:.2f}",
            ),
            balance_usd=total_available,
            credits_remaining=int(total_available),
            updated_at=datetime.now(timezone.utc),
        )
    ]
