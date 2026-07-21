"""Pure helpers for deciding whether a quota reset should be celebrated."""


def is_codex_window(key: str) -> bool:
    """Return whether a persisted quota-window key belongs to Codex."""
    return key.lower().startswith("codex:")


def should_celebrate_reset(
    key: str,
    previous: int | None,
    current: int,
    reset_drop_percent: int,
    celebration_enabled: bool,
) -> bool:
    """Return whether a Codex reset transition should show confetti.

    Percentages are used quota, so a reset is represented by a large drop to a
    value close to zero. A missing previous value is intentionally ignored.
    """
    return (
        celebration_enabled
        and previous is not None
        and is_codex_window(key)
        and previous - current >= reset_drop_percent
        and current <= 10
    )
