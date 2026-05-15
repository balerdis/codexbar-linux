"""GTK tray icon using Ayatana AppIndicator3."""

import logging
import os
import webbrowser
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import AyatanaAppIndicator3 as AppIndicator3
from gi.repository import GLib, Gtk

from .core.models import ProviderUsage, UsageWindow
from .opencode_provider import OpenCodeStats

logger = logging.getLogger("codexbar-linux")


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

    def _build_menu(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats],
        next_reset: str = "",
    ) -> Gtk.Menu:
        menu = Gtk.Menu()

        if next_reset:
            reset_item = Gtk.MenuItem(label=f"Next reset: {next_reset}")
            reset_item.set_sensitive(False)
            menu.append(reset_item)
            menu.append(Gtk.SeparatorMenuItem())

        if not usages and not opencode:
            item = Gtk.MenuItem(label="No data")
            item.set_sensitive(False)
            menu.append(item)
        else:
            for usage in usages:
                item = self._provider_menu_item(usage)
                menu.append(item)

            if opencode:
                menu.append(Gtk.SeparatorMenuItem())
                item = self._opencode_menu_item(opencode)
                menu.append(item)

        menu.append(Gtk.SeparatorMenuItem())

        refresh_item = Gtk.MenuItem(label="Refresh")
        refresh_item.connect("activate", lambda *_: self.on_refresh())
        menu.append(refresh_item)

        menu.append(Gtk.SeparatorMenuItem())

        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", lambda *_: self.on_quit())
        menu.append(quit_item)

        menu.show_all()
        return menu

    @staticmethod
    def _window_label(w: UsageWindow) -> str:
        pct = w.used_percent
        bar_len = 12
        filled = int(bar_len * pct / 100)
        bar = "█" * filled + "░" * (bar_len - filled)
        return f"{bar} {pct}%"

    def _provider_menu_item(self, usage: ProviderUsage) -> Gtk.MenuItem:
        label = usage.provider.capitalize()
        if usage.version:
            label += f" {usage.version}"

        if usage.error:
            label += " ❌"
        elif usage.primary:
            pct = usage.primary.used_percent
            if pct >= 90:
                label += " 🔴"
            elif pct >= 70:
                label += " 🟡"
            else:
                label += " 🟢"

        item = Gtk.MenuItem(label=label)
        submenu = Gtk.Menu()

        if usage.error:
            err_item = Gtk.MenuItem(label=f"Error: {usage.error}")
            err_item.set_sensitive(False)
            submenu.append(err_item)
        else:
            if usage.account_email:
                email_item = Gtk.MenuItem(label=f"Account: {usage.account_email}")
                email_item.set_sensitive(False)
                submenu.append(email_item)

            if usage.login_method:
                plan_item = Gtk.MenuItem(label=f"Plan: {usage.login_method}")
                plan_item.set_sensitive(False)
                submenu.append(plan_item)

            if usage.credits_remaining is not None:
                cred_item = Gtk.MenuItem(label=f"Credits: {usage.credits_remaining}")
                cred_item.set_sensitive(False)
                submenu.append(cred_item)

            if usage.primary:
                submenu.append(self._window_item("Session", usage.primary))
            if usage.secondary:
                submenu.append(self._window_item("Weekly", usage.secondary))
            if usage.tertiary:
                submenu.append(self._window_item("Tertiary", usage.tertiary))

            if usage.updated_at:
                updated = usage.updated_at.strftime("%H:%M:%S")
                upd_item = Gtk.MenuItem(label=f"Updated: {updated}")
                upd_item.set_sensitive(False)
                submenu.append(upd_item)

            self._append_open_item(submenu, usage.provider)

        item.set_submenu(submenu)
        return item

    def _opencode_menu_item(self, stats: OpenCodeStats) -> Gtk.MenuItem:
        if stats.error:
            item = Gtk.MenuItem(label=f"OpenCode ❌")
            submenu = Gtk.Menu()
            err = Gtk.MenuItem(label=f"Error: {stats.error}")
            err.set_sensitive(False)
            submenu.append(err)
            item.set_submenu(submenu)
            return item

        worst = max((limit.used_percent or 0) for limit in stats.limits)
        if worst >= 90:
            label = "OpenCode Go 🔴"
        elif worst >= 70:
            label = "OpenCode Go 🟡"
        else:
            label = "OpenCode Go 🟢"
        item = Gtk.MenuItem(label=label)
        submenu = Gtk.Menu()

        plan = Gtk.MenuItem(label=f"Plan: {stats.plan}")
        plan.set_sensitive(False)
        submenu.append(plan)

        if stats.model_count:
            models = Gtk.MenuItem(label=f"Models available: {stats.model_count}")
            models.set_sensitive(False)
            submenu.append(models)

        for limit in stats.limits:
            if limit.used_percent is None:
                label_text = f"{limit.name}: ${limit.amount_usd}"
            else:
                used_usd = limit.amount_usd * limit.used_percent / 100
                remaining_usd = max(0, limit.amount_usd - used_usd)
                bar = self._window_label(UsageWindow(limit.used_percent))
                label_text = (
                    f"{limit.name}: {bar} | "
                    f"${used_usd:.2f}/${limit.amount_usd} used, "
                    f"${remaining_usd:.2f} left"
                )
                if limit.reset_description:
                    label_text += f" | {limit.reset_description}"
            limit_item = Gtk.MenuItem(label=label_text)
            limit_item.set_sensitive(False)
            submenu.append(limit_item)

        if not stats.usage_available:
            usage = Gtk.MenuItem(label="Current usage: set OPENCODE_AUTH_COOKIE for scraping")
            usage.set_sensitive(False)
            submenu.append(usage)

        self._append_open_item(submenu, "opencode-go")

        item.set_submenu(submenu)
        return item

    def _append_open_item(self, menu: Gtk.Menu, provider: str) -> None:
        url = self.open_urls.get(provider)
        if not url:
            return
        menu.append(Gtk.SeparatorMenuItem())
        open_item = Gtk.MenuItem(label="Open dashboard")
        open_item.connect("activate", lambda *_: webbrowser.open(url))
        menu.append(open_item)

    def _window_item(self, name: str, window: UsageWindow) -> Gtk.MenuItem:
        text = f"{name}: {self._window_label(window)}"
        if window.reset_description:
            text += f" | {window.reset_description}"
        item = Gtk.MenuItem(label=text)
        item.set_sensitive(False)
        return item

    def _icon_for_worst(self, worst_pct: int) -> str:
        if worst_pct >= 90:
            return self.icon_paths.get("critical", "")
        if worst_pct >= 70:
            return self.icon_paths.get("warning", "")
        return self.icon_paths.get("ok", "")

    def update(
        self,
        usages: list[ProviderUsage],
        opencode: Optional[OpenCodeStats] = None,
        next_reset: str = "",
    ) -> None:
        if self.indicator is None:
            return
        self.menu = self._build_menu(usages, opencode, next_reset)
        self.indicator.set_menu(self.menu)

        # Determine worst usage among providers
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

        Gtk.main()

    def quit(self) -> None:
        Gtk.main_quit()
