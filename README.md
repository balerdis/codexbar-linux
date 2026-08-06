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
- PulseAudio `paplay` to play the bundled celebration sound. If it is unavailable,
  the confetti animation still runs without blocking the tray UI.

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

## Celebration confetti (v1.1.0)

Sergio's Pegasus fork (`codexbar_linux_pegasus`) enables a full-screen confetti
celebration and the bundled sound by default when a Codex quota window resets.
Preview it without fetching provider data:

```bash
codexbar-linux --test-confetti
```

The demo plays the bundled audio when its configured file exists. Use
`codexbar-linux --test-confetti --no-confetti-sound` to force a silent preview.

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
  "provider_icon_provider": "recommended",
  "reset_drop_percent": 50,
  "recovery_below_percent": 50,
  "celebration_enabled": true,
  "celebration_duration_ms": 3000,
  "celebration_sound_enabled": true,
  "celebration_sound_file": "assets/sounds/celebration.ogg",
  "celebration_sound_player": "paplay",
  "celebration_sound_event": ""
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

`provider_icon_provider` controls the provider used only for the tray icon ring
and status color. Supported values are `recommended` (default) and `codex`.
`recommended` preserves the current behavior: recommendation and all-provider
risk semantics remain unchanged. With `codex`, the icon uses Codex's raw used
percentage for `provider_display_window`, falling back to Codex's worst window
when that window is unavailable. If Codex data is unavailable, it falls back to
the existing all-provider behavior. In `codex` mode, the icon status color also
uses that same raw Codex percentage, so Codex can be warning/critical even while
Claude is green. This does not change the top-level recommendation or menu.

`celebration_enabled` shows a transparent full-screen confetti overlay when a
Codex quota window resets. It defaults to `true` in Sergio's Pegasus fork. A reset is the existing
large used-percentage drop (`reset_drop_percent`) to 10% used or less, which
means quota has returned to roughly 90–100% remaining. The first observed
value never triggers it. `celebration_duration_ms` defaults to `3000` and is
clamped to 1000–8000 milliseconds; invalid values use the default.

Celebration configuration keys:

| Key | Default | Purpose |
| --- | --- | --- |
| `celebration_enabled` | `true` | Enables reset-triggered confetti. |
| `celebration_duration_ms` | `3000` | Overlay duration, clamped to 1000–8000 ms. |
| `celebration_sound_enabled` | `true` | Enables the bundled or configured audio for celebrations and the demo. |
| `celebration_sound_file` | `assets/sounds/celebration.ogg` | Bundled sound file, relative to the install directory. |
| `celebration_sound_player` | `paplay` | Executable used to play the sound file. |
| `celebration_sound_event` | `""` | Optional legacy `canberra-gtk-play` fallback event. |

Confetti and sound are independently configurable. The Pegasus fork enables
both by default, and the installer deploys the bundled asset at
`assets/sounds/celebration.ogg`. `celebration_enabled` controls reset-triggered
confetti; `celebration_sound_enabled` controls audio for those celebrations and
for `--test-confetti`. Set either value to `false` in the user config to disable
that effect. `celebration_sound_file` may instead be an absolute path or a path
relative to `~/.local/share/codexbar-linux` (the install directory).

For example, to disable both effects:

```json
{
  "celebration_enabled": false,
  "celebration_sound_enabled": false
}
```

See [`assets/sounds/README.md`](assets/sounds/README.md) for the bundled
asset's source metadata conclusion and replacement instructions.

`paplay` must be available on `PATH` to play the configured file. Optionally,
set `celebration_sound_event` to a safe event name such as `complete` to use
`canberra-gtk-play -i <event>` only as a fallback when file playback fails. A
missing file, player, or event never blocks the tray UI.

To show weekly provider remaining percentage in the visible UI, matching the
Codex dashboard style:

```json
{
  "provider_display_window": "weekly",
  "provider_display_percent": "remaining",
  "provider_icon_progress": "display",
  "provider_icon_provider": "codex"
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
