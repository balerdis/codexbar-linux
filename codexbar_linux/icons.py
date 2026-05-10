"""Dynamic SVG icon generation and GNOME theme detection."""

import os
import subprocess
from typing import Optional


# Colors for icon status
COLOR_GREEN = "#4ade80"   # green-400
COLOR_YELLOW = "#facc15"  # yellow-400
COLOR_RED = "#f87171"     # red-400
COLOR_NEUTRAL = "#94a3b8"  # slate-400

# Background colors for light/dark theme
BG_DARK = "#1e293b"
BG_LIGHT = "#f8fafc"


_SVG_TEMPLATE = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="12" fill="{bg}"/>
  <circle cx="32" cy="32" r="20" fill="none" stroke="{fg}" stroke-width="3"/>
  <circle cx="32" cy="32" r="8" fill="{accent}"/>
  <path d="M32 12 L32 20 M32 44 L32 52 M12 32 L20 32 M44 32 L52 32" stroke="{accent}" stroke-width="3" stroke-linecap="round"/>
</svg>"""


def _write_svg(path: str, bg: str, fg: str, accent: str) -> str:
    svg = _SVG_TEMPLATE.format(bg=bg, fg=fg, accent=accent)
    with open(path, "w") as f:
        f.write(svg)
    return path


def detect_gnome_theme() -> str:
    """Detect if GNOME is using dark or light theme."""
    try:
        result = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            value = result.stdout.strip().strip("'")
            if "dark" in value.lower():
                return "dark"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    # Fallback: check GTK theme name
    try:
        result = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            theme = result.stdout.strip().strip("'").lower()
            if "dark" in theme:
                return "dark"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    return "light"


def ensure_icons(base_dir: str, theme: Optional[str] = None) -> dict[str, str]:
    """Generate status icons for the given theme. Returns paths by status."""
    if theme is None:
        theme = detect_gnome_theme()

    icons_dir = os.path.join(base_dir, "icons")
    os.makedirs(icons_dir, exist_ok=True)

    bg = BG_DARK if theme == "dark" else BG_LIGHT
    fg = "#e2e8f0" if theme == "dark" else "#334155"

    paths = {}
    for status, accent in [
        ("neutral", COLOR_NEUTRAL),
        ("ok", COLOR_GREEN),
        ("warning", COLOR_YELLOW),
        ("critical", COLOR_RED),
    ]:
        path = os.path.join(icons_dir, f"icon-{status}.svg")
        _write_svg(path, bg, fg, accent)
        paths[status] = path

    return paths
