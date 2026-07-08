# codexbar-linux

Tray icon app for Linux to monitor AI coding provider usage limits.
Consumes the official `codexbar` CLI as backend and displays data via
GTK/AppIndicator tray icon.

## Supported Providers

- **Codex** (via OpenAI OAuth API directly — no longer depends on `codex-cli` since 0.128.0+ broke the PTY /status interface)
- **Claude** (via `claude` CLI)
- **Gemini** (via API)
- **Kiro** (via `kiro-cli`)
- **OpenCode Go** (API validation + dashboard scraping)

## Requirements

- Python 3.10+
- GTK 3 / Ayatana AppIndicator
- `codexbar` CLI installed and working

## Install

```bash
cd ~/Projects/codexbar-linux
./install.sh
```

## Run

```bash
codexbar-linux
```

One-shot JSON output for Waybar/scripts:

```bash
codexbar-linux --json
```

## OpenCode Go Usage

To show current OpenCode Go usage, store your dashboard cookie locally:

```bash
mkdir -p ~/.local/share/codexbar-linux
chmod 700 ~/.local/share/codexbar-linux
nano ~/.local/share/codexbar-linux/opencode_auth_cookie
chmod 600 ~/.local/share/codexbar-linux/opencode_auth_cookie
```

The file should contain the dashboard cookie header, for example:

```text
auth=...; oc_locale=br
```

Do not commit this file.

## Config

Optional config file:

```bash
~/.config/codexbar-linux/config.json
```

Example:

```json
{
  "refresh_interval_seconds": 300,
  "threshold_info": 70,
  "threshold_warning": 85,
  "threshold_critical": 95,
  "provider_display_window": "worst",
  "provider_display_percent": "used",
  "provider_icon_progress": "risk",
  "reset_drop_percent": 50,
  "recovery_below_percent": 50
}
```

`provider_display_window` controls which provider quota window is shown in the
top-level provider menu labels and tray label. Provider submenu rows still show
each available window. Supported values are `worst`, `session`, `weekly`, and
`tertiary`. Invalid values safely fall back to `worst`.

`provider_display_percent` controls whether provider percentages are shown as
`used` or `remaining` in the visible provider labels, tray label, header
recommendation, and provider submenu window rows. Submenu rows include explicit
suffixes such as `14% used` or `86% remaining`; their bars follow the displayed
percentage. The default is `used` to preserve upstream behavior. Invalid values
safely fall back to `used`. Alert thresholds, notification logic, and icon risk
remain based on used percentage.

`provider_icon_progress` controls the tray icon circular progress ring. Supported
values are `risk`, `used`, `remaining`, and `display`. The default is `risk` to
preserve the original risk/status semantics: icon color follows the worst raw
used percentage, and the ring uses that same raw risk percentage. `used` and
`remaining` use the selected provider window's raw used or remaining percentage,
falling back to the worst used percentage when no selected provider window is
available. `display` makes the ring match the visible provider percentage after
`provider_display_window` and `provider_display_percent` are applied. Invalid
values safely fall back to `risk`. Icon color, alerts, and notification
thresholds remain based on raw used percentage.

To show weekly provider remaining percentage in the visible UI, matching the
Codex dashboard style:

```json
{
  "provider_display_window": "weekly",
  "provider_display_percent": "remaining",
  "provider_icon_progress": "display"
}
```

Or start automatically on login:

```bash
cp assets/codexbar-linux.desktop ~/.config/autostart/
```

## Uninstall

```bash
rm -rf ~/.local/share/codexbar-linux ~/.local/bin/codexbar-linux
rm ~/.config/autostart/codexbar-linux.desktop 2>/dev/null
```
