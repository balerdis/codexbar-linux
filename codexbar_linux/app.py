"""Main application logic."""

import logging
import os
import sys
import threading
from datetime import datetime, timezone
from typing import Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Notify", "0.7")
from gi.repository import GLib, Notify

from .celebration import should_celebrate_reset
from .confetti import show_confetti
from .codexbar import fetch_all, fetch_provider
from .config import AppConfig, load_config
from .core.logging import install_thread_exception_hook, setup_logging
from .core.models import ProviderUsage
from .icons import detect_gnome_theme, ensure_icon, ensure_icons
from .opencode_provider import OpenCodeStats, fetch_opencode_stats
from .state import append_history, load_state, save_state, snapshot
from .sound import play_celebration_sound
from .tray import TrayApp

logger = logging.getLogger("codexbar-linux")


class CodexBarLinuxApp:
    def __init__(self, verbose: bool = False):
        setup_logging(verbose=verbose)
        install_thread_exception_hook()

        self.config: AppConfig = load_config()
        self._state = load_state()
        theme = detect_gnome_theme()
        logger.info("Detected GNOME theme: %s", theme)

        install_dir = os.path.expanduser("~/.local/share/codexbar-linux")
        icon_paths = ensure_icons(install_dir, theme=theme)

        self.tray = TrayApp(
            icon_paths=icon_paths,
            on_refresh=self.refresh_async,
            on_refresh_provider=self.refresh_provider_async,
            on_refresh_opencode=self.refresh_opencode_async,
            on_quit=self.quit,
            open_urls=self.config.open_urls,
            provider_display_window=self.config.provider_display_window,
            provider_display_percent=self.config.provider_display_percent,
            provider_icon_progress=self.config.provider_icon_progress,
            provider_icon_provider=self.config.provider_icon_provider,
            icon_builder=lambda status, pct: ensure_icon(install_dir, status, pct, theme=theme),
        )
        self._usages: list[ProviderUsage] = []
        self._opencode: Optional[OpenCodeStats] = None
        self._timer: threading.Timer | None = None
        self._running = False
        self._refresh_lock = threading.Lock()
        self._last_notified: dict[str, datetime] = {}

        Notify.init("codexbar-linux")

    def _schedule_refresh(self) -> None:
        if not self._running:
            return
        self._timer = threading.Timer(self.config.refresh_interval_seconds, self._bg_refresh)
        self._timer.daemon = True
        self._timer.start()

    def _bg_refresh(self) -> None:
        try:
            self.refresh()
        except Exception:
            logger.exception("Background refresh failed")
        finally:
            self._schedule_refresh()

    def refresh_async(self) -> None:
        threading.Thread(target=self.refresh, daemon=True).start()

    def refresh_provider_async(self, provider: str) -> None:
        threading.Thread(target=self.refresh_provider, args=(provider,), daemon=True).start()

    def refresh_opencode_async(self) -> None:
        threading.Thread(target=self.refresh_opencode, daemon=True).start()

    def refresh(self) -> None:
        if not self._refresh_lock.acquire(blocking=False):
            logger.info("Refresh already in progress; skipping")
            return

        logger.info("Refreshing usage data...")
        try:
            self._refresh_locked()
        finally:
            self._refresh_lock.release()

    def _refresh_locked(self) -> None:
        usages: list[ProviderUsage] = []
        opencode: Optional[OpenCodeStats] = None

        try:
            usages = fetch_all()
        except Exception as exc:
            logger.error("Failed to fetch usage: %s", exc)

        try:
            opencode = fetch_opencode_stats(days=7)
            if opencode.error:
                logger.warning("OpenCode stats error: %s", opencode.error)
        except Exception as exc:
            logger.error("Failed to fetch opencode stats: %s", exc)

        self._usages = usages
        self._opencode = opencode
        data = snapshot(usages, opencode)
        append_history(data)
        next_reset = self._next_reset(usages, opencode)
        GLib.idle_add(self._update_ui, usages, opencode, next_reset)
        self._check_notifications(usages, opencode)
        save_state(self._state)

    def refresh_provider(self, provider: str) -> None:
        if not self._refresh_lock.acquire(blocking=False):
            logger.info("Refresh already in progress; skipping %s provider refresh", provider)
            return

        logger.info("Refreshing %s provider...", provider)
        try:
            usage = fetch_provider(provider)
            self._replace_usage(usage)
            data = snapshot(self._usages, self._opencode)
            append_history(data)
            next_reset = self._next_reset(self._usages, self._opencode)
            GLib.idle_add(self._update_ui, self._usages, self._opencode, next_reset)
            self._check_notifications(self._usages, self._opencode)
            save_state(self._state)
        finally:
            self._refresh_lock.release()

    def _replace_usage(self, usage: ProviderUsage) -> None:
        for index, current in enumerate(self._usages):
            if current.provider == usage.provider:
                self._usages[index] = usage
                return
        self._usages.append(usage)

    def refresh_opencode(self) -> None:
        if not self._refresh_lock.acquire(blocking=False):
            logger.info("Refresh already in progress; skipping OpenCode refresh")
            return

        logger.info("Refreshing OpenCode provider...")
        try:
            self._opencode = fetch_opencode_stats(days=7)
            if self._opencode.error:
                logger.warning("OpenCode stats error: %s", self._opencode.error)
            data = snapshot(self._usages, self._opencode)
            append_history(data)
            next_reset = self._next_reset(self._usages, self._opencode)
            GLib.idle_add(self._update_ui, self._usages, self._opencode, next_reset)
            self._check_notifications(self._usages, self._opencode)
            save_state(self._state)
        finally:
            self._refresh_lock.release()

    def _update_ui(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats],
        next_reset: str,
    ) -> bool:
        self.tray.update(usages, opencode, next_reset)
        return False

    def _check_notifications(self, usages: list[ProviderUsage], opencode: Optional[OpenCodeStats]) -> None:
        windows = self._window_percentages(usages, opencode)
        stored = self._state.setdefault("windows", {})
        for key, label, pct, reset in windows:
            prev = stored.get(key, {}).get("used_percent")
            if isinstance(prev, int):
                self._maybe_notify_transition(key, label, prev, pct, reset)
            stored[key] = {"used_percent": pct, "reset_description": reset}

        if opencode and opencode.cookie_expired:
            self._notify(
                "OpenCode Go cookie expired",
                "Update ~/.local/share/codexbar-linux/opencode_auth_cookie",
                sound="dialog-warning"
            )

    def _maybe_notify_transition(self, key: str, label: str, previous: int, current: int, reset: str) -> None:
        thresholds = [
            (self.config.threshold_info, "Info"),
            (self.config.threshold_warning, "Warning"),
            (self.config.threshold_critical, "Critical"),
        ]
        for threshold, name in thresholds:
            if previous < threshold <= current:
                self._notify(
                    title=f"{label} {name}",
                    body=f"Usage reached {current}%. {reset or 'Reset time unavailable'}.",
                    sound="message"
                )

        if previous >= self.config.threshold_critical and current < self.config.recovery_below_percent:
            self._notify(
                f"{label} available again",
                f"Usage dropped to {current}%.",
                sound="message"
            )

        celebrating = should_celebrate_reset(
            key,
            previous,
            current,
            self.config.reset_drop_percent,
            self.config.celebration_enabled,
        )
        if previous - current >= self.config.reset_drop_percent and current <= 10:
            self._notify(
                f"{label} reset",
                f"Usage reset from {previous}% to {current}%.",
                sound=None if celebrating else "complete",
            )
        if celebrating:
            GLib.idle_add(show_confetti, self.config.celebration_duration_ms)
            if self.config.celebration_sound_enabled:
                play_celebration_sound(
                    self.config.celebration_sound_file,
                    self.config.celebration_sound_player,
                    self.config.celebration_sound_event,
                )

    def _window_percentages(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats],
    ) -> list[tuple[str, str, int, str]]:
        windows: list[tuple[str, str, int, str]] = []
        for usage in usages:
            for name, window in (("Session", usage.primary), ("Weekly", usage.secondary), ("Tertiary", usage.tertiary)):
                if not window:
                    continue
                key = f"{usage.provider}:{name.lower()}"
                label = f"{usage.provider.capitalize()} {name}"
                windows.append((key, label, window.used_percent, window.reset_description))
        if opencode:
            for limit in opencode.limits:
                if limit.used_percent is None:
                    continue
                key = f"opencode-go:{limit.name.lower()}"
                label = f"OpenCode Go {limit.name}"
                windows.append((key, label, limit.used_percent, limit.reset_description))
        return windows

    def _next_reset(self, usages: list[ProviderUsage], opencode: Optional[OpenCodeStats]) -> str:
        candidates: list[tuple[datetime, str]] = []
        for usage in usages:
            # Skip providers that are fully blocked (any window at 100%)
            if any(window and window.used_percent >= 100 for window in (usage.primary, usage.secondary, usage.tertiary)):
                continue
            for name, window in (("Session", usage.primary), ("Weekly", usage.secondary), ("Tertiary", usage.tertiary)):
                if window and window.resets_at and window.used_percent < 100:
                    label = f"{usage.provider.capitalize()} {name}"
                    desc = window.reset_description or window.resets_at.astimezone().strftime("%H:%M")
                    candidates.append((window.resets_at, f"{label} | {desc}"))
        if candidates:
            candidates.sort(key=lambda item: item[0])
            return candidates[0][1]
        if opencode:
            # Only consider OpenCode if it isn't fully blocked
            if not any(limit.used_percent is not None and limit.used_percent >= 100 for limit in opencode.limits):
                for limit in opencode.limits:
                    if limit.reset_description:
                        return f"OpenCode Go {limit.name} | {limit.reset_description}"
        return ""

    @staticmethod
    def _notify(title: str, body: str, sound: Optional[str] = None) -> None:
        try:
            notification = Notify.Notification.new(title, body, "dialog-warning")
            notification.show()
            if sound:
                # Volume 33% is roughly -10dB in canberra-gtk-play
                import subprocess
                subprocess.Popen(
                    ["canberra-gtk-play", "-i", sound, "-V", "-10.0"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except Exception:
            logger.exception("Failed to show notification or play sound")

    def run(self) -> None:
        self._running = True
        logger.info("Starting codexbar-linux tray app...")
        threading.Thread(target=self.refresh, daemon=True).start()
        self._schedule_refresh()
        self.tray.run()

    def quit(self) -> None:
        self._running = False
        if self._timer:
            self._timer.cancel()
        Notify.uninit()
        self.tray.quit()
        sys.exit(0)
