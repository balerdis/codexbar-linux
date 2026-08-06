"""GTK tray icon using Ayatana AppIndicator3.

GNOME's AppIndicator extension renders menu items as plain text and does NOT
support Pango markup or custom widgets in top-level items.  We use plain-text
labels with Unicode blocks + emoji for colour, and keep rich markup only in
submenus (which are rendered by native GTK and do support markup).
"""

import logging
import os
import subprocess
import webbrowser
from datetime import datetime, timezone
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import AyatanaAppIndicator3 as AppIndicator3
from gi.repository import GLib, Gtk

from . import __version__
from .core.models import ProviderUsage, UsageWindow
from .display import (
    icon_progress_percent,
    icon_status_used_percent,
    normalize_provider_display_percent,
    normalize_provider_display_window,
    visible_provider_percent,
    visible_provider_percent_label,
    normalize_provider_icon_progress,
    normalize_provider_icon_provider,
    worst_usage_percent,
)
from .opencode_provider import OpenCodeStats

logger = logging.getLogger("codexbar-linux")

_DISPLAY_WINDOW_LABELS: dict[str, str] = {
    "session": "Session",
    "weekly": "Weekly",
    "tertiary": "Tertiary",
}
_DISPLAY_WINDOW_FIELDS: dict[str, str] = {
    "session": "primary",
    "weekly": "secondary",
    "tertiary": "tertiary",
}

# ── Colour helpers (for icons / tray label; NOT for menu labels) ──


def _color_for_pct(pct: int) -> str:
    if pct >= 90:
        return "#f87171"  # red
    if pct >= 70:
        return "#facc15"  # yellow
    return "#4ade80"      # green


def _status_icon_name(worst: int) -> str:
    if worst >= 90:
        return "critical"
    if worst >= 70:
        return "warning"
    return "ok"


# ── Unicode block-bar (works everywhere, no Pango needed) ──

def _block_bar(pct: int, width: int = 10) -> str:
    filled = int(width * pct / 100)
    return "█" * filled + "░" * (width - filled)


def _time_left(target: Optional[datetime]) -> str:
    if not target:
        return ""
    delta = target - datetime.now(timezone.utc)
    secs = delta.total_seconds()
    if secs <= 0:
        return "resetting…"
    mins = int(secs // 60)
    if mins < 60:
        return f"{mins}m"
    hrs = mins // 60
    if hrs < 24:
        return f"{hrs}h"
    return f"{hrs // 24}d {hrs % 24}h"


def _worst_usage_pct(usage: ProviderUsage) -> int:
    return worst_usage_percent(usage)


def _normalize_display_window(window: str) -> str:
    return normalize_provider_display_window(window)


def _provider_display_pct(usage: ProviderUsage, display_window: str, percent_basis: str = "used") -> tuple[str, int, bool]:
    display_window = _normalize_display_window(display_window)
    if display_window != "worst":
        window = getattr(usage, _DISPLAY_WINDOW_FIELDS[display_window])
        if window:
            return _DISPLAY_WINDOW_LABELS[display_window], visible_provider_percent(window.used_percent, percent_basis), True
    has_window = any((usage.primary, usage.secondary, usage.tertiary))
    return "", visible_provider_percent(_worst_usage_pct(usage), percent_basis), has_window


def _minimax_window(usage: ProviderUsage) -> tuple[str, int, int]:
    """Return (best_window_name, best_pct, worst_pct) using minimax logic.

    worst_pct = max across all windows (the bottleneck).
    best_window_name = the window within this provider with the lowest pct.
    """
    candidates: list[tuple[str, int]] = []
    for name, window in (
        ("Session", usage.primary),
        ("Weekly", usage.secondary),
        ("Tertiary", usage.tertiary),
    ):
        if window:
            candidates.append((name, window.used_percent))
    if not candidates:
        return ("", 0, 0)
    worst = max(candidates, key=lambda item: item[1])
    best = min(candidates, key=lambda item: item[1])
    return (best[0], best[1], worst[1])


def _human_age(delta) -> str:
    secs = int(delta.total_seconds())
    if secs < 60:
        return "just now"
    mins = secs // 60
    if mins < 60:
        return f"{mins}m ago"
    hrs = mins // 60
    if hrs < 24:
        return f"{hrs}h ago"
    return f"{hrs // 24}d ago"


# ── TrayApp ──

class TrayApp:
    def __init__(
        self,
        icon_paths: dict[str, str],
        on_refresh: Callable[[], None],
        on_refresh_provider: Callable[[str], None],
        on_refresh_opencode: Callable[[], None],
        on_quit: Callable[[], None],
        open_urls: dict[str, str] | None = None,
        provider_display_window: str = "worst",
        provider_display_percent: str = "used",
        provider_icon_progress: str = "risk",
        provider_icon_provider: str = "recommended",
        icon_builder: Callable[[str, int], str] | None = None,
    ):
        self.icon_paths = icon_paths
        self.on_refresh = on_refresh
        self.on_refresh_provider = on_refresh_provider
        self.on_refresh_opencode = on_refresh_opencode
        self.on_quit = on_quit
        self.open_urls = open_urls or {}
        self.provider_display_window = _normalize_display_window(provider_display_window)
        self.provider_display_percent = normalize_provider_display_percent(provider_display_percent)
        self.provider_icon_progress = normalize_provider_icon_progress(provider_icon_progress)
        self.provider_icon_provider = normalize_provider_icon_provider(provider_icon_provider)
        self.icon_builder = icon_builder
        self.indicator: Optional[AppIndicator3.Indicator] = None
        self.menu: Optional[Gtk.Menu] = None
        self._countdown_tag: int = 0
        self._last_usages: list[ProviderUsage] = []
        self._last_opencode: Optional[OpenCodeStats] = None
        self._last_next_reset: str = ""

    # ═══════════════════════════════════════════════════════════════
    #  Menu building
    # ═══════════════════════════════════════════════════════════════

    def _build_menu(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats],
        next_reset: str = "",
    ) -> Gtk.Menu:
        menu = Gtk.Menu()

        # ── Header (plain text — GNOME renders it) ──
        header = self._build_header_label(usages, opencode, next_reset)
        if header:
            item = Gtk.MenuItem(label=header)
            item.set_sensitive(False)
            menu.append(item)
            menu.append(Gtk.SeparatorMenuItem())

        # ── Providers ──
        if not usages and not opencode:
            no_data = Gtk.MenuItem(label="No data")
            no_data.set_sensitive(False)
            menu.append(no_data)
        else:
            for i, usage in enumerate(usages):
                if i > 0:
                    menu.append(Gtk.SeparatorMenuItem())
                menu.append(self._provider_item(usage))

            if opencode:
                menu.append(Gtk.SeparatorMenuItem())
                menu.append(self._opencode_item(opencode))

        # ── Actions ──
        menu.append(Gtk.SeparatorMenuItem())
        actions = Gtk.MenuItem(label="Actions ▸")
        sub = Gtk.Menu()

        refresh = Gtk.MenuItem(label="🔄  Refresh now")
        refresh.connect("activate", lambda *_: self.on_refresh())
        sub.append(refresh)

        settings = Gtk.MenuItem(label="⚙️  Open settings")
        settings.connect("activate", lambda *_: self._open_settings())
        sub.append(settings)

        logs = Gtk.MenuItem(label="📄  Open logs")
        logs.connect("activate", lambda *_: self._open_logs())
        sub.append(logs)

        about = Gtk.MenuItem(label="ℹ️  About")
        about.connect("activate", lambda *_: self._show_about())
        sub.append(about)

        actions.set_submenu(sub)
        menu.append(actions)

        menu.append(Gtk.SeparatorMenuItem())
        quit_it = Gtk.MenuItem(label="⏻  Quit")
        quit_it.connect("activate", lambda *_: self.on_quit())
        menu.append(quit_it)

        menu.show_all()
        return menu

    # ── Header (plain text) ──

    def _recommendation(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats],
    ) -> tuple[str, str, int]:
        """Return (provider_name, window_name, used_percent) for the best provider to use.

        Uses minimax: the provider whose bottleneck (worst window) is lowest wins.
        """
        best_name = ""
        best_window = ""
        best_pct = 0
        best_worst = 101
        for u in usages:
            _, _, worst = _minimax_window(u)
            window_name, pct, has_pct = _provider_display_pct(u, self.provider_display_window, self.provider_display_percent)
            if has_pct and worst < best_worst:
                best_worst = worst
                best_pct = pct
                best_name = self._DISPLAY_NAMES.get(u.provider, u.provider.capitalize())
                best_window = window_name
        if opencode and opencode.limits:
            opencode_worst = max(
                (limit.used_percent for limit in opencode.limits if limit.used_percent is not None),
                default=0,
            )
            opencode_best = min(
                (limit for limit in opencode.limits if limit.used_percent is not None and limit.used_percent > 0),
                key=lambda lim: lim.used_percent,
                default=None,
            )
            if opencode_best and opencode_worst < best_worst:
                best_worst = opencode_worst
                best_pct = opencode_best.used_percent
                best_name = "OpenCode"
                best_window = opencode_best.name
        return best_name, best_window, best_pct

    def _build_header_label(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats],
        next_reset: str,
    ) -> str:
        parts: list[str] = []

        best_name, best_window, best_pct = self._recommendation(usages, opencode)
        if best_name:
            if best_window:
                parts.append(f"Use {best_name} {best_window} ({best_pct}%)")
            else:
                parts.append(f"Use {best_name} ({best_pct}%)")

        if next_reset:
            parts.append(f"Next: {next_reset}")

        return "  |  ".join(parts)

    # ── Provider top-level item (plain text label + submenu) ──

    _DISPLAY_NAMES: dict[str, str] = {
        "codex": "Codex",
        "claude": "Claude",
        "claude-api": "Claude API",
        "gemini": "Gemini",
        "gemini-api": "Gemini API",
        "kiro": "Kiro",
        "openai-api": "OpenAI API",
        "zen": "Zen",
    }

    def _provider_item(self, usage: ProviderUsage) -> Gtk.MenuItem:
        is_stale = usage.error and "stale" in usage.error.lower()
        label = self._DISPLAY_NAMES.get(usage.provider, usage.provider.capitalize())

        if usage.version:
            label += f" {usage.version}"

        if usage.error and not is_stale:
            label = f"⚠ {label}"
        else:
            _, pct, has_pct = _provider_display_pct(usage, self.provider_display_window, self.provider_display_percent)
            if has_pct and (pct > 0 or self.provider_display_percent == "remaining"):
                bar = _block_bar(pct, width=6)
                label = f"{bar}  {label}  {pct}%"
            else:
                label = f"○ {label}"

        item = Gtk.MenuItem(label=label)
        submenu = Gtk.Menu()

        if usage.error:
            err_text = usage.error
            if is_stale:
                err_label = f"⚠ {err_text}"
            else:
                err_label = f"⚠ {err_text}"
            err_item = Gtk.MenuItem(label=err_label)
            err_item.set_sensitive(False)
            submenu.append(err_item)
        else:
            if usage.account_email:
                self._plain_row(submenu, f"Account: {usage.account_email}")
            if usage.login_method:
                self._plain_row(submenu, f"Plan: {usage.login_method}")
            if usage.balance_usd is not None:
                self._plain_row(submenu, f"Balance: ${usage.balance_usd:.2f}")
            if usage.credits_remaining is not None:
                self._plain_row(submenu, f"Credits: {usage.credits_remaining}")

            if usage.primary:
                submenu.append(self._window_item("Session", usage.primary))
            if usage.secondary:
                submenu.append(self._window_item("Weekly", usage.secondary))
            if usage.tertiary:
                submenu.append(self._window_item("Tertiary", usage.tertiary))

            if usage.updated_at:
                age = datetime.now(timezone.utc) - usage.updated_at
                self._plain_row(submenu, f"Updated {_human_age(age)}", sensitive=False)

        self._append_refresh_provider_item(submenu, usage.provider)
        self._append_open_item(submenu, usage.provider)

        item.set_submenu(submenu)
        return item

    # ── OpenCode top-level item ──

    def _opencode_item(self, stats: OpenCodeStats) -> Gtk.MenuItem:
        if stats.error:
            item = Gtk.MenuItem(label=f"⚠ OpenCode: {stats.error}")
            submenu = Gtk.Menu()
            err = Gtk.MenuItem(label=stats.error)
            err.set_sensitive(False)
            submenu.append(err)
            self._append_refresh_opencode_item(submenu)
            self._append_open_item(submenu, "opencode-go")
            item.set_submenu(submenu)
            return item

        worst = max((limit.used_percent or 0) for limit in stats.limits)
        bar = _block_bar(worst, width=6)
        label = f"{bar}  OpenCode Go  {worst}%"
        item = Gtk.MenuItem(label=label)
        submenu = Gtk.Menu()

        self._plain_row(submenu, f"Plan: {stats.plan}")
        if stats.model_count:
            self._plain_row(submenu, f"Models: {stats.model_count}")

        for limit in stats.limits:
            if limit.used_percent is None:
                self._plain_row(submenu, f"{limit.name}: ${limit.amount_usd}")
            else:
                pct = limit.used_percent
                bar = _block_bar(pct, width=10)
                used_usd = limit.amount_usd * pct / 100
                remaining_usd = max(0, limit.amount_usd - used_usd)
                reset = limit.reset_description or ""
                if reset:
                    reset = f"  |  {reset}"
                text = f"{limit.name}: {bar}  {pct}%  ${used_usd:.0f}/${limit.amount_usd}{reset}"
                self._plain_row(submenu, text)

        if not stats.usage_available:
            self._plain_row(submenu, "Set OPENCODE_AUTH_COOKIE for live usage")

        self._append_refresh_opencode_item(submenu)
        self._append_open_item(submenu, "opencode-go")
        item.set_submenu(submenu)
        return item

    # ── Submenu helpers ──

    def _window_item(self, name: str, window: UsageWindow) -> Gtk.MenuItem:
        pct = visible_provider_percent(window.used_percent, self.provider_display_percent)
        bar = _block_bar(pct, width=10)
        reset = window.reset_description or ""
        if not reset and window.resets_at:
            reset = _time_left(window.resets_at)
        pct_label = visible_provider_percent_label(window.used_percent, self.provider_display_percent)
        text = f"{name}: {bar}  {pct_label}"
        if reset:
            text += f"  ({reset})"
        item = Gtk.MenuItem(label=text)
        item.set_sensitive(False)
        return item

    def _plain_row(self, menu: Gtk.Menu, text: str, sensitive: bool = False) -> None:
        item = Gtk.MenuItem(label=text)
        item.set_sensitive(sensitive)
        menu.append(item)

    def _append_open_item(self, menu: Gtk.Menu, provider: str) -> None:
        url = self.open_urls.get(provider)
        if not url:
            return
        menu.append(Gtk.SeparatorMenuItem())
        item = Gtk.MenuItem(label="🌐  Open dashboard")
        item.connect("activate", lambda *_: webbrowser.open(url))
        menu.append(item)

    def _append_refresh_provider_item(self, menu: Gtk.Menu, provider: str) -> None:
        label = self._DISPLAY_NAMES.get(provider, provider.capitalize())
        menu.append(Gtk.SeparatorMenuItem())
        item = Gtk.MenuItem(label=f"🔄  Refresh {label}")
        item.connect("activate", lambda *_: self.on_refresh_provider(provider))
        menu.append(item)

    def _append_refresh_opencode_item(self, menu: Gtk.Menu) -> None:
        menu.append(Gtk.SeparatorMenuItem())
        item = Gtk.MenuItem(label="🔄  Refresh OpenCode Go")
        item.connect("activate", lambda *_: self.on_refresh_opencode())
        menu.append(item)

    # ═══════════════════════════════════════════════════════════════
    #  Actions
    # ═══════════════════════════════════════════════════════════════

    def _open_settings(self) -> None:
        path = os.path.expanduser("~/.config/codexbar-linux/config.json")
        if os.path.exists(path):
            webbrowser.open(f"file://{path}")
        else:
            logger.warning("Settings file not found: %s", path)

    def _open_logs(self) -> None:
        log_dir = os.path.expanduser("~/.local/share/codexbar-linux/log")
        if os.path.exists(log_dir):
            subprocess.Popen(
                ["xdg-open", log_dir],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            logger.warning("Log directory not found: %s", log_dir)

    def _show_about(self) -> None:
        dialog = Gtk.AboutDialog()
        dialog.set_program_name("CodexBar Linux")
        dialog.set_version(__version__)
        dialog.set_comments("AI coding provider usage monitor for Linux")
        dialog.set_website("https://github.com/caiolombello/codexbar-linux")
        dialog.set_website_label("GitHub")
        dialog.run()
        dialog.destroy()

    # ═══════════════════════════════════════════════════════════════
    #  Icon / label
    # ═══════════════════════════════════════════════════════════════

    def _icon_for_worst(self, worst_pct: int) -> str:
        return self.icon_paths.get(_status_icon_name(worst_pct), "")

    def _icon_path(self, status_pct: int, progress_pct: int) -> str:
        status = _status_icon_name(status_pct)
        if self.icon_builder:
            return self.icon_builder(status, progress_pct)
        if self.provider_icon_progress == "risk":
            return self._icon_for_worst(status_pct)
        return self.icon_paths.get(status, "")

    def _tray_label(self, usages: list[ProviderUsage], opencode: Optional[OpenCodeStats]) -> str:
        best_name, _, best_pct = self._recommendation(usages, opencode)
        if best_name:
            return f"{best_name} {best_pct}%"
        return ""

    # ═══════════════════════════════════════════════════════════════
    #  Countdown timer
    # ═══════════════════════════════════════════════════════════════

    def _start_countdown(self) -> None:
        if self._countdown_tag:
            GLib.source_remove(self._countdown_tag)
        self._countdown_tag = GLib.timeout_add(60_000, self._on_countdown_tick)

    def _on_countdown_tick(self) -> bool:
        if self.indicator is None:
            return False
        self.menu = self._build_menu(self._last_usages, self._last_opencode, self._last_next_reset)
        self.indicator.set_menu(self.menu)
        return True

    def _stop_countdown(self) -> None:
        if self._countdown_tag:
            GLib.source_remove(self._countdown_tag)
            self._countdown_tag = 0

    # ═══════════════════════════════════════════════════════════════
    #  Public API
    # ═══════════════════════════════════════════════════════════════

    def update(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats] = None,
        next_reset: str = "",
    ) -> None:
        if self.indicator is None:
            return
        self._last_usages = usages
        self._last_opencode = opencode
        self._last_next_reset = next_reset

        self.menu = self._build_menu(usages, opencode, next_reset)
        self.indicator.set_menu(self.menu)

        worst = 0
        for u in usages:
            worst = max(worst, _worst_usage_pct(u))
        if opencode:
            for limit in opencode.limits:
                if limit.used_percent is not None:
                    worst = max(worst, limit.used_percent)

        progress_pct = icon_progress_percent(
            self.provider_icon_progress,
            usages,
            self.provider_display_window,
            self.provider_display_percent,
            worst,
            self.provider_icon_provider,
        )
        status_pct = icon_status_used_percent(
            self.provider_icon_provider,
            usages,
            self.provider_display_window,
            worst,
        )
        icon_path = self._icon_path(status_pct, progress_pct)
        if icon_path and os.path.exists(icon_path):
            self.indicator.set_icon_full(icon_path, "CodexBar")
        self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)

        label = self._tray_label(usages, opencode)
        if label:
            self.indicator.set_label(label, label)

    def run(self) -> None:
        import signal
        signal.signal(signal.SIGINT, signal.SIG_DFL)

        icon_path = self.icon_paths.get("neutral", "")
        if not icon_path or not os.path.exists(icon_path):
            icon_path = "applications-system"

        self.indicator = AppIndicator3.Indicator.new(
            "codexbar-linux",
            icon_path,
            AppIndicator3.IndicatorCategory.APPLICATION_STATUS,
        )
        self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
        self.indicator.set_icon_full(icon_path, "CodexBar")

        self.menu = self._build_menu([], None, "")
        self.indicator.set_menu(self.menu)
        self._start_countdown()

        Gtk.main()

    def quit(self) -> None:
        self._stop_countdown()
        Gtk.main_quit()
