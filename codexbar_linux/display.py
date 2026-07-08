"""Display helpers for visible provider percentages and icon progress."""

from .core.models import ProviderUsage

DEFAULT_PROVIDER_DISPLAY_PERCENT = "used"
PROVIDER_DISPLAY_PERCENTS = {"used", "remaining"}
DEFAULT_PROVIDER_DISPLAY_WINDOW = "worst"
PROVIDER_DISPLAY_WINDOWS = {"worst", "session", "weekly", "tertiary"}
DEFAULT_PROVIDER_ICON_PROGRESS = "risk"
PROVIDER_ICON_PROGRESS_MODES = {"risk", "used", "remaining", "display"}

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


def icon_progress_percent(
    mode: str,
    usages: list[ProviderUsage],
    display_window: str,
    percent_basis: str,
    worst_used_percent: int,
) -> int:
    """Compute the bounded 0-100 tray icon ring percentage."""
    mode = normalize_provider_icon_progress(mode)
    worst_used_percent = clamp_percent(worst_used_percent)
    if mode == "risk":
        return worst_used_percent

    selected_used = selected_provider_window_used_percent(usages, display_window)
    raw_used = worst_used_percent if selected_used is None else selected_used

    if mode == "remaining":
        return 100 - raw_used
    if mode == "display":
        return visible_provider_percent(raw_used, percent_basis)
    return raw_used
