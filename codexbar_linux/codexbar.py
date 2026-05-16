"""High-level usage fetcher with circuit breaker and last-known-good cache."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from .core.models import ProviderUsage
from .core.resilience import CircuitBreaker, CircuitBreakerOpen
from .providers import PROVIDERS

logger = logging.getLogger("codexbar-linux")


@dataclass
class CachedUsage:
    """Wraps a ProviderUsage with cache metadata."""

    usage: ProviderUsage
    fetched_at: datetime
    stale: bool = False


# Circuit breakers per provider — shared across refreshes
_CIRCUITS: dict[str, CircuitBreaker] = {
    name: CircuitBreaker(name=name, threshold=3, timeout=300.0)
    for name in PROVIDERS
}

# Last-known-good cache per provider
_CACHE: dict[str, CachedUsage] = {}


def _fetch_single(name: str) -> ProviderUsage:
    """Fetch one provider with circuit breaker and caching."""
    circuit = _CIRCUITS[name]
    fetcher = PROVIDERS[name]

    try:
        # If circuit is open, this raises immediately
        results = circuit.call(fetcher)
    except CircuitBreakerOpen as exc:
        logger.warning("%s", exc)
        return _stale_or_error(name, f"Circuit open: {exc}")
    except RuntimeError as exc:
        logger.error("%s provider runtime error: %s", name, exc)
        circuit.record_failure()
        return _stale_or_error(name, str(exc))
    except Exception as exc:
        logger.exception("%s provider unexpected error", name)
        circuit.record_failure()
        return _stale_or_error(name, str(exc))

    if not results:
        circuit.record_failure()
        return _stale_or_error(name, "Empty response from provider")

    usage = results[0]
    if usage.error:
        circuit.record_failure()
        return _stale_or_error(name, usage.error)

    # Success — update cache and reset breaker
    circuit.record_success()
    _CACHE[name] = CachedUsage(usage=usage, fetched_at=datetime.now(timezone.utc))
    return usage


def _stale_or_error(name: str, error_msg: str) -> ProviderUsage:
    """Return cached data if available, otherwise an error ProviderUsage."""
    cached = _CACHE.get(name)
    if cached:
        stale = ProviderUsage(
            provider=name,
            source=cached.usage.source,
            account_email=cached.usage.account_email,
            login_method=cached.usage.login_method,
            primary=cached.usage.primary,
            secondary=cached.usage.secondary,
            tertiary=cached.usage.tertiary,
            credits_remaining=cached.usage.credits_remaining,
            balance_usd=cached.usage.balance_usd,
            updated_at=cached.fetched_at,
            error=f"{error_msg} (showing stale data)",
        )
        return stale
    return ProviderUsage(provider=name, source="", error=error_msg)


def fetch_all(total_timeout: float = 30.0) -> list[ProviderUsage]:
    """Fetch usage for all providers with concurrency and resilience.

    Uses up to 5 parallel workers and caps total wait at *total_timeout*
    seconds so one slow provider cannot block the entire refresh.
    """
    names = list(PROVIDERS.keys())
    by_name: dict[str, ProviderUsage] = {}

    # Prime with cached data so the UI never shows empty "No data"
    for name in names:
        cached = _CACHE.get(name)
        if cached:
            by_name[name] = cached.usage

    worker_count = min(len(names), 5)
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures = {executor.submit(_fetch_single, name): name for name in names}
        done, not_done = wait(futures, timeout=total_timeout)

        # Cancel anything that exceeded the global timeout
        for future in not_done:
            name = futures[future]
            future.cancel()
            logger.warning("%s fetch exceeded global timeout (%.0fs)", name, total_timeout)
            by_name[name] = _stale_or_error(
                name, f"Fetch exceeded {total_timeout:.0f}s timeout"
            )

        for future in done:
            name = futures[future]
            try:
                by_name[name] = future.result()
            except Exception as exc:
                logger.exception("%s fetch failed fatally", name)
                by_name[name] = _stale_or_error(name, str(exc))

    return [by_name[name] for name in names]


def provider_status(name: str) -> dict:
    """Debug helper: return circuit + cache status for a provider."""
    circuit = _CIRCUITS.get(name)
    cached = _CACHE.get(name)
    return {
        "circuit": circuit.state if circuit else "unknown",
        "cached": cached is not None,
        "cached_at": cached.fetched_at.isoformat() if cached else None,
    }
