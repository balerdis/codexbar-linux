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
  "reset_drop_percent": 50,
  "recovery_below_percent": 50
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
