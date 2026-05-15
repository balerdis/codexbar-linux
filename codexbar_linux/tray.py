"""GTK tray icon using Ayatana AppIndicator3 with rich UX.

Features:
- Usage-gauge icons with arc + badge
- Colored Pango markup progress bars
- Stale data shown in muted gray
- Live countdown timer (updates every minute without API call)
- Settings / Logs / About menu actions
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

from .core.models import ProviderUsage, UsageWindow
from .opencode_provider import OpenCodeStats

logger = logging.getLogger("codexbar-linux")

# Pango color palette (works in both light and dark themes)
_COLOR_OK = "#4ade80"
_COLOR_WARN = "#facc15"
_COLOR_CRIT = "#f87171"
_COLOR_FG = "#cbd5e1"
_COLOR_STALE = "#94a3b8"
_COLOR_INFO = "#38bdf8"


def _color_for_pct(pct: int) -> str:
    if pct >= 90:
        return _COLOR_CRIT
    if pct >= 70:
        return _COLOR_WARN
    return _COLOR_OK


def _pango_bar(pct: int, width: int = 14) -> str:
    """Return a Pango markup colored bar."""
    filled = int(width * pct / 100)
    color = _color_for_pct(pct)
    bar = "█" * filled + "░" * (width - filled)
    return f'<span foreground="{color}">{bar}</span> <b>{pct}%</b>'


def _pango_label(text: str, color: Optional[str] = None, size: Optional[str] = None, bold: bool = False) -> str:
    """Build a Pango markup string for use with Gtk.Label."""
    attrs = []
    if color:
        attrs.append(f'foreground="{color}"')
    if size:
        attrs.append(f'size="{size}"')
    if bold:
        attrs.append('weight="bold"')
    if not attrs:
        return text
    return f'<span {" ".join(attrs)}>{text}</span>'


def _format_time_left(target: Optional[datetime]) -> str:
    """Human-readable time remaining."""
    if not target:
        return ""
    now = datetime.now(timezone.utc)
    delta = target - now
    if delta.total_seconds() <= 0:
        return "resetting…"
    mins = int(delta.total_seconds() // 60)
    if mins < 60:
        return f"{mins}m"
    hrs = mins // 60
    if hrs < 24:
        return f"{hrs}h"
    days = hrs // 24
    rem_hrs = hrs % 24
    return f"{days}d {rem_hrs}h"


def _status_icon_name(worst: int) -> str:
    if worst >= 90:
        return "critical"
    if worst >= 70:
        return "warning"
    return "ok"


class TrayApp:
    def __init__(
        self,
        icon_paths: dict[str, str],
        on_refresh: Callable[[], None],
        on_quit: Callable[[], None],
        open_urls: dict[str, str] | None = None,
    ):
        self.icon_paths = icon_paths
        self.on_refresh = on_refresh
        self.on_quit = on_quit
        self.open_urls = open_urls or {}
        self.indicator: Optional[AppIndicator3.Indicator] = None
        self.menu: Optional[Gtk.Menu] = None
        self._countdown_tag: int = 0
        self._last_usages: list[ProviderUsage] = []
        self._last_opencode: Optional[OpenCodeStats] = None
        self._last_next_reset: str = ""

    # ──────────────────────────────────────────────────────────────
    # Menu building
    # ──────────────────────────────────────────────────────────────

    def _build_menu(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats],
        next_reset: str = "",
    ) -> Gtk.Menu:
        menu = Gtk.Menu()

        # Header: summary line
        header_text = self._build_header_text(usages, opencode, next_reset)
        if header_text:
            header = Gtk.MenuItem()
            lbl = Gtk.Label()
            lbl.set_markup(header_text)
            lbl.set_halign(Gtk.Align.START)
            lbl.set_margin_start(12)
            lbl.set_margin_end(12)
            lbl.set_margin_top(4)
            lbl.set_margin_bottom(4)
            header.add(lbl)
            header.set_sensitive(False)
            menu.append(header)
            menu.append(Gtk.SeparatorMenuItem())

        if not usages and not opencode:
            item = Gtk.MenuItem(label="No data")
            item.set_sensitive(False)
            menu.append(item)
        else:
            for i, usage in enumerate(usages):
                if i > 0:
                    menu.append(Gtk.SeparatorMenuItem())
                item = self._provider_menu_item(usage)
                menu.append(item)

            if opencode:
                menu.append(Gtk.SeparatorMenuItem())
                item = self._opencode_menu_item(opencode)
                menu.append(item)

        menu.append(Gtk.SeparatorMenuItem())

        # Actions
        actions = Gtk.MenuItem(label="Actions ▶")
        actions_sub = Gtk.Menu()

        refresh_item = Gtk.MenuItem(label="🔄  Refresh now")
        refresh_item.connect("activate", lambda *_: self.on_refresh())
        actions_sub.append(refresh_item)

        settings_item = Gtk.MenuItem(label="⚙️  Open settings")
        settings_item.connect("activate", lambda *_: self._open_settings())
        actions_sub.append(settings_item)

        logs_item = Gtk.MenuItem(label="📄  Open logs")
        logs_item.connect("activate", lambda *_: self._open_logs())
        actions_sub.append(logs_item)

        about_item = Gtk.MenuItem(label="ℹ️  About")
        about_item.connect("activate", lambda *_: self._show_about())
        actions_sub.append(about_item)

        actions.set_submenu(actions_sub)
        menu.append(actions)

        menu.append(Gtk.SeparatorMenuItem())

        quit_item = Gtk.MenuItem(label="⏻  Quit")
        quit_item.connect("activate", lambda *_: self.on_quit())
        menu.append(quit_item)

        menu.show_all()
        return menu

    def _build_header_text(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats],
        next_reset: str,
    ) -> str:
        parts: list[str] = []

        # Worst provider
        worst_name = ""
        worst_pct = 0
        for u in usages:
            if u.primary:
                if u.primary.used_percent > worst_pct:
                    worst_pct = u.primary.used_percent
                    worst_name = u.provider.capitalize()
        if opencode:
            for limit in opencode.limits:
                if limit.used_percent is not None and limit.used_percent > worst_pct:
                    worst_pct = limit.used_percent
                    worst_name = "OpenCode"

        if worst_name:
            color = _color_for_pct(worst_pct)
            parts.append(f'<span foreground="{color}">●</span> <b>{worst_name}</b> {worst_pct}%')

        # Next reset
        if next_reset:
            parts.append(f'<span foreground="{_COLOR_INFO}">⏱</span> {next_reset}')

        return "  |  ".join(parts) if parts else ""

    def _provider_menu_item(self, usage: ProviderUsage) -> Gtk.MenuItem:
        is_stale = usage.error and "stale" in usage.error.lower()

        label = usage.provider.capitalize()
        if usage.version:
            label += f" {usage.version}"

        if usage.error and not is_stale:
            label += " ⚠"
        elif usage.primary:
            pct = usage.primary.used_percent
            color = _color_for_pct(pct)
            label = f'<span foreground="{color}">●</span> {label}'

        item = Gtk.MenuItem()
        lbl = Gtk.Label()
        lbl.set_markup(label)
        lbl.set_halign(Gtk.Align.START)
        lbl.set_margin_start(8)
        item.add(lbl)

        submenu = Gtk.Menu()

        if usage.error:
            err_text = usage.error
            if is_stale:
                err_markup = _pango_label(f"⚠ {err_text}", color=_COLOR_STALE)
            else:
                err_markup = _pango_label(f"⚠ {err_text}", color=_COLOR_CRIT)
            err_item = Gtk.MenuItem()
            err_lbl = Gtk.Label()
            err_lbl.set_markup(err_markup)
            err_lbl.set_halign(Gtk.Align.START)
            err_lbl.set_margin_start(12)
            err_item.add(err_lbl)
            err_item.set_sensitive(False)
            submenu.append(err_item)
        else:
            if usage.account_email:
                self._add_markup_row(submenu, f"Account: {usage.account_email}")
            if usage.login_method:
                self._add_markup_row(submenu, f"Plan: {usage.login_method}", color=_COLOR_INFO)
            if usage.credits_remaining is not None:
                self._add_markup_row(submenu, f"Credits: {usage.credits_remaining}")

            if usage.primary:
                submenu.append(self._window_item("Session", usage.primary, is_stale))
            if usage.secondary:
                submenu.append(self._window_item("Weekly", usage.secondary, is_stale))
            if usage.tertiary:
                submenu.append(self._window_item("Tertiary", usage.tertiary, is_stale))

            if usage.updated_at:
                age = datetime.now(timezone.utc) - usage.updated_at
                age_text = self._human_age(age)
                self._add_markup_row(submenu, f"Updated {age_text}", color=_COLOR_STALE, size="smaller")

            self._append_open_item(submenu, usage.provider)

        item.set_submenu(submenu)
        return item

    def _opencode_menu_item(self, stats: OpenCodeStats) -> Gtk.MenuItem:
        if stats.error:
            item = Gtk.MenuItem()
            lbl = Gtk.Label()
            lbl.set_markup(_pango_label(f"OpenCode ⚠ {stats.error}", color=_COLOR_CRIT))
            lbl.set_halign(Gtk.Align.START)
            lbl.set_margin_start(8)
            item.add(lbl)
            submenu = Gtk.Menu()
            err = Gtk.MenuItem(label=f"Error: {stats.error}")
            err.set_sensitive(False)
            submenu.append(err)
            item.set_submenu(submenu)
            return item

        worst = max((limit.used_percent or 0) for limit in stats.limits)
        color = _color_for_pct(worst)
        item = Gtk.MenuItem()
        lbl = Gtk.Label()
        lbl.set_markup(f'<span foreground="{color}">●</span> OpenCode Go')
        lbl.set_halign(Gtk.Align.START)
        lbl.set_margin_start(8)
        item.add(lbl)
        submenu = Gtk.Menu()

        self._add_markup_row(submenu, f"Plan: {stats.plan}", color=_COLOR_INFO)
        if stats.model_count:
            self._add_markup_row(submenu, f"Models: {stats.model_count}")

        for limit in stats.limits:
            if limit.used_percent is None:
                text = f"{limit.name}: ${limit.amount_usd}"
                self._add_markup_row(submenu, text)
            else:
                pct = limit.used_percent
                bar = _pango_bar(pct)
                used_usd = limit.amount_usd * pct / 100
                remaining_usd = max(0, limit.amount_usd - used_usd)
                reset = limit.reset_description or ""
                if reset:
                    reset = f' <span foreground="{_COLOR_STALE}">| {reset}</span>'
                text = f"{limit.name}: {bar}  ${used_usd:.0f}/${limit.amount_usd}{reset}"
                self._add_markup_row(submenu, text)

        if not stats.usage_available:
            self._add_markup_row(submenu, "Set OPENCODE_AUTH_COOKIE for live usage", color=_COLOR_STALE)

        self._append_open_item(submenu, "opencode-go")
        item.set_submenu(submenu)
        return item

    def _window_item(self, name: str, window: UsageWindow, stale: bool = False) -> Gtk.MenuItem:
        pct = window.used_percent
        bar = _pango_bar(pct)
        reset = window.reset_description or ""
        if not reset and window.resets_at:
            reset = _format_time_left(window.resets_at)

        color = _COLOR_STALE if stale else _COLOR_FG
        text = f'<span foreground="{color}">{name}:</span> {bar}'
        if reset:
            text += f'  <span foreground="{_COLOR_STALE}">{reset}</span>'

        item = Gtk.MenuItem()
        lbl = Gtk.Label()
        lbl.set_markup(text)
        lbl.set_halign(Gtk.Align.START)
        lbl.set_margin_start(12)
        item.add(lbl)
        item.set_sensitive(False)
        return item

    def _add_markup_row(self, menu: Gtk.Menu, text: str, color: Optional[str] = None, size: Optional[str] = None) -> None:
        item = Gtk.MenuItem()
        lbl = Gtk.Label()
        markup = _pango_label(text, color=color, size=size)
        lbl.set_markup(markup)
        lbl.set_halign(Gtk.Align.START)
        lbl.set_margin_start(12)
        item.add(lbl)
        item.set_sensitive(False)
        menu.append(item)

    def _append_open_item(self, menu: Gtk.Menu, provider: str) -> None:
        url = self.open_urls.get(provider)
        if not url:
            return
        menu.append(Gtk.SeparatorMenuItem())
        open_item = Gtk.MenuItem(label="🌐  Open dashboard")
        open_item.connect("activate", lambda *_: webbrowser.open(url))
        menu.append(open_item)

    # ──────────────────────────────────────────────────────────────
    # Actions
    # ──────────────────────────────────────────────────────────────

    def _open_settings(self) -> None:
        path = os.path.expanduser("~/.config/codexbar-linux/config.json")
        if os.path.exists(path):
            webbrowser.open(f"file://{path}")
        else:
            logger.warning("Settings file not found: %s", path)

    def _open_logs(self) -> None:
        log_dir = os.path.expanduser("~/.local/share/codexbar-linux/log")
        if os.path.exists(log_dir):
            subprocess.Popen(["xdg-open", log_dir], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            logger.warning("Log directory not found: %s", log_dir)

    def _show_about(self) -> None:
        dialog = Gtk.AboutDialog()
        dialog.set_program_name("CodexBar Linux")
        dialog.set_version("0.2.0")
        dialog.set_comments("AI coding provider usage monitor for Linux")
        dialog.set_website("https://github.com/caiolombello/codexbar-linux")
        dialog.set_website_label("GitHub")
        dialog.run()
        dialog.destroy()

    # ──────────────────────────────────────────────────────────────
    # Icon & label logic
    # ──────────────────────────────────────────────────────────────

    def _icon_for_worst(self, worst_pct: int) -> str:
        return self.icon_paths.get(_status_icon_name(worst_pct), "")

    def _tray_label(self, usages: list[ProviderUsage], opencode: Optional[OpenCodeStats]) -> str:
        """Compact label for the tray (e.g. '93%')."""
        worst = 0
        for u in usages:
            if u.primary:
                worst = max(worst, u.primary.used_percent)
        if opencode:
            for limit in opencode.limits:
                if limit.used_percent is not None:
                    worst = max(worst, limit.used_percent)
        if worst > 0:
            return f"{worst}%"
        return ""

    # ──────────────────────────────────────────────────────────────
    # Countdown timer
    # ──────────────────────────────────────────────────────────────

    def _start_countdown(self) -> None:
        if self._countdown_tag:
            GLib.source_remove(self._countdown_tag)
        self._countdown_tag = GLib.timeout_add(60_000, self._on_countdown_tick)

    def _on_countdown_tick(self) -> bool:
        """Called every 60s: rebuild menu with updated countdowns, no API call."""
        if self.indicator is None:
            return False
        self.menu = self._build_menu(self._last_usages, self._last_opencode, self._last_next_reset)
        self.indicator.set_menu(self.menu)
        return True

    def _stop_countdown(self) -> None:
        if self._countdown_tag:
            GLib.source_remove(self._countdown_tag)
            self._countdown_tag = 0

    # ──────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────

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
            if u.primary:
                worst = max(worst, u.primary.used_percent)
        if opencode:
            for limit in opencode.limits:
                if limit.used_percent is not None:
                    worst = max(worst, limit.used_percent)

        icon_path = self._icon_for_worst(worst)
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

    # ──────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────

    @staticmethod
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
        days = hrs // 24
        return f"{days}d ago"
