"""Dynamic SVG icon generation with status badges and GNOME theme detection."""

import hashlib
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

# Simple radial-gauge SVG: accent arc shows usage, center dot is status color
_SVG_TEMPLATE = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="12" fill="{bg}"/>
  <circle cx="32" cy="32" r="24" fill="none" stroke="{fg}" stroke-width="2" opacity="0.3"/>
  <path d="M32 8 A24 24 0 0 1 32 56 A24 24 0 0 1 32 8" fill="none" stroke="{accent}" stroke-width="4" stroke-linecap="round" stroke-dasharray="{dash}" stroke-dashoffset="0" transform="rotate(-90 32 32)"/>
  <circle cx="32" cy="32" r="10" fill="{accent}" opacity="0.9"/>
  <text x="32" y="37" text-anchor="middle" font-size="14" font-family="sans-serif" font-weight="bold" fill="{bg}">{badge}</text>
</svg>"""


def _svg_fingerprint(bg: str, fg: str, accent: str, pct: int) -> str:
    """Hash the SVG parameters so we can detect when regeneration is needed."""
    payload = f"{bg}:{fg}:{accent}:{pct}:{_SVG_TEMPLATE}"
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def _dash_array(pct: int) -> str:
    """Compute stroke-dasharray for a partial arc.

    Circumference of r=24 is ~150.8. We map pct 0-100 to 0-150.
    """
    circumference = 150.8
    filled = circumference * min(max(pct, 0), 100) / 100
    return f"{filled:.1f} {circumference:.1f}"


def _write_svg(path: str, bg: str, fg: str, accent: str, pct: int, badge: str) -> str:
    svg = _SVG_TEMPLATE.format(
        bg=bg, fg=fg, accent=accent,
        dash=_dash_array(pct),
        badge=badge,
    )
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


def _accent_for_pct(pct: int) -> str:
    if pct >= 90:
        return COLOR_RED
    if pct >= 70:
        return COLOR_YELLOW
    return COLOR_GREEN


def _badge_for_pct(pct: int) -> str:
    if pct >= 90:
        return "!"
    if pct >= 70:
        return "~"
    return "✓"


def ensure_icons(base_dir: str, theme: Optional[str] = None) -> dict[str, str]:
    """Generate status icons for the given theme. Returns paths by status.

    Icons now include a usage-gauge arc and a badge character in the center.
    """
    if theme is None:
        theme = detect_gnome_theme()

    icons_dir = os.path.join(base_dir, "icons")
    os.makedirs(icons_dir, exist_ok=True)

    bg = BG_DARK if theme == "dark" else BG_LIGHT
    fg = "#e2e8f0" if theme == "dark" else "#334155"

    paths = {}
    # Generate icons for specific percentage buckets + a neutral one
    for status, pct in [
        ("neutral", 0),
        ("ok", 30),
        ("warning", 80),
        ("critical", 95),
    ]:
        accent = _accent_for_pct(pct)
        badge = _badge_for_pct(pct)
        fingerprint = _svg_fingerprint(bg, fg, accent, pct)
        path = os.path.join(icons_dir, f"icon-{status}-{fingerprint}.svg")
        if not os.path.exists(path):
            _write_svg(path, bg, fg, accent, pct, badge)
        paths[status] = path

    return paths
