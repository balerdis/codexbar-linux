"""Display helpers for visible provider percentages and icon progress."""

from .core.models import ProviderUsage

DEFAULT_PROVIDER_DISPLAY_PERCENT = "used"
PROVIDER_DISPLAY_PERCENTS = {"used", "remaining"}
DEFAULT_PROVIDER_DISPLAY_WINDOW = "worst"
PROVIDER_DISPLAY_WINDOWS = {"worst", "session", "weekly", "tertiary"}
DEFAULT_PROVIDER_ICON_PROGRESS = "risk"
PROVIDER_ICON_PROGRESS_MODES = {"risk", "used", "remaining", "display"}
DEFAULT_PROVIDER_ICON_PROVIDER = "recommended"
PROVIDER_ICON_PROVIDERS = {"recommended", "codex"}

_DISPLAY_WINDOW_FIELDS: dict[str, str] = {
    "session": "primary",
    "weekly": "secondary",
    "tertiary": "tertiary",
}


def normalize_provider_display_percent(percent_basis: str) -> str:
    if not isinstance(percent_basis, str):
        return DEFAULT_PROVIDER_DISPLAY_PERCENT
    percent_basis = percent_basis.lower()
    if percent_basis in PROVIDER_DISPLAY_PERCENTS:
        return percent_basis
    return DEFAULT_PROVIDER_DISPLAY_PERCENT


def normalize_provider_display_window(window: str) -> str:
    if not isinstance(window, str):
        return DEFAULT_PROVIDER_DISPLAY_WINDOW
    window = window.lower()
    if window in PROVIDER_DISPLAY_WINDOWS:
        return window
    return DEFAULT_PROVIDER_DISPLAY_WINDOW


def normalize_provider_icon_progress(mode: str) -> str:
    if not isinstance(mode, str):
        return DEFAULT_PROVIDER_ICON_PROGRESS
    mode = mode.lower()
    if mode in PROVIDER_ICON_PROGRESS_MODES:
        return mode
    return DEFAULT_PROVIDER_ICON_PROGRESS


def normalize_provider_icon_provider(provider: str) -> str:
    if not isinstance(provider, str):
        return DEFAULT_PROVIDER_ICON_PROVIDER
    provider = provider.lower()
    if provider in PROVIDER_ICON_PROVIDERS:
        return provider
    return DEFAULT_PROVIDER_ICON_PROVIDER


def clamp_percent(pct: int) -> int:
    return max(0, min(100, pct))


def visible_provider_percent(used_percent: int, percent_basis: str) -> int:
    used_percent = clamp_percent(used_percent)
    if normalize_provider_display_percent(percent_basis) == "remaining":
        return 100 - used_percent
    return used_percent


def visible_provider_percent_label(used_percent: int, percent_basis: str) -> str:
    percent_basis = normalize_provider_display_percent(percent_basis)
    pct = visible_provider_percent(used_percent, percent_basis)
    return f"{pct}% {percent_basis}"


def worst_usage_percent(usage: ProviderUsage) -> int:
    windows = (usage.primary, usage.secondary, usage.tertiary)
    return max((clamp_percent(window.used_percent) for window in windows if window), default=0)


def selected_provider_window_used_percent(usages: list[ProviderUsage], display_window: str) -> int | None:
    """Return the raw used percentage for the provider/window shown in the tray label.

    The selected provider follows the existing recommendation rule: choose the
    provider with the lowest worst-window usage. The selected window follows
    ``provider_display_window`` when available, otherwise it falls back to that
    provider's worst raw used percentage.
    """
    display_window = normalize_provider_display_window(display_window)
    best_usage: ProviderUsage | None = None
    best_worst = 101
    for usage in usages:
        worst = worst_usage_percent(usage)
        if worst <= 0 and not any((usage.primary, usage.secondary, usage.tertiary)):
            continue
        if worst < best_worst:
            best_worst = worst
            best_usage = usage

    if best_usage is None:
        return None

    if display_window != "worst":
        window = getattr(best_usage, _DISPLAY_WINDOW_FIELDS[display_window])
        if window:
            return clamp_percent(window.used_percent)
    return worst_usage_percent(best_usage)


def provider_window_used_percent(
    usages: list[ProviderUsage], provider: str, display_window: str
) -> int | None:
    """Return a provider's configured raw-used window, or its worst window."""
    display_window = normalize_provider_display_window(display_window)
    for usage in usages:
        if usage.provider.lower() != provider:
            continue
        if display_window != "worst":
            window = getattr(usage, _DISPLAY_WINDOW_FIELDS[display_window])
            if window:
                return clamp_percent(window.used_percent)
        if any((usage.primary, usage.secondary, usage.tertiary)):
            return worst_usage_percent(usage)
        return None
    return None


def provider_icon_source_used_percent(
    provider_source: str,
    usages: list[ProviderUsage],
    display_window: str,
) -> int | None:
    """Return the raw-used percentage selected as the tray icon source."""
    provider_source = normalize_provider_icon_provider(provider_source)
    if provider_source == "codex":
        return provider_window_used_percent(usages, "codex", display_window)
    return selected_provider_window_used_percent(usages, display_window)


def icon_progress_percent(
    mode: str,
    usages: list[ProviderUsage],
    display_window: str,
    percent_basis: str,
    worst_used_percent: int,
    provider_source: str = DEFAULT_PROVIDER_ICON_PROVIDER,
) -> int:
    """Compute the bounded 0-100 tray icon ring percentage."""
    mode = normalize_provider_icon_progress(mode)
    worst_used_percent = clamp_percent(worst_used_percent)
    provider_source = normalize_provider_icon_provider(provider_source)
    selected_used = provider_icon_source_used_percent(provider_source, usages, display_window)

    # Keep the original all-provider risk behavior for the default source.
    if mode == "risk" and provider_source == "recommended":
        return worst_used_percent

    raw_used = worst_used_percent if selected_used is None else selected_used

    if mode == "remaining":
        return 100 - raw_used
    if mode == "display":
        return visible_provider_percent(raw_used, percent_basis)
    return raw_used


def icon_status_used_percent(
    provider_source: str,
    usages: list[ProviderUsage],
    display_window: str,
    worst_used_percent: int,
) -> int:
    """Return the raw-used percentage that determines the tray icon status color."""
    worst_used_percent = clamp_percent(worst_used_percent)
    if normalize_provider_icon_provider(provider_source) != "codex":
        return worst_used_percent
    selected_used = provider_icon_source_used_percent(provider_source, usages, display_window)
    return worst_used_percent if selected_used is None else selected_used
