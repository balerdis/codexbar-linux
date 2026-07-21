"""Non-blocking, safe playback for celebration sounds."""

import logging
import re
import shutil
import subprocess
from pathlib import Path


logger = logging.getLogger("codexbar-linux")

CANBERRA_GTK_PLAY = "/usr/bin/canberra-gtk-play"
DEFAULT_CELEBRATION_SOUND_EVENT = ""
DEFAULT_CELEBRATION_SOUND_FILE = "assets/sounds/celebration.ogg"
DEFAULT_CELEBRATION_SOUND_PLAYER = "paplay"
DEFAULT_INSTALL_DIR = Path.home() / ".local/share/codexbar-linux"
_SOUND_EVENT_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SOUND_PLAYER_PATTERN = re.compile(r"^[A-Za-z0-9._+-]{1,64}$")


def is_valid_sound_event(event: object) -> bool:
    """Return whether an event is safe to pass to canberra-gtk-play."""
    return isinstance(event, str) and (not event or bool(_SOUND_EVENT_PATTERN.fullmatch(event)))


def is_valid_sound_file(sound_file: object) -> bool:
    """Return whether a configured sound-file value is a safe optional path."""
    return isinstance(sound_file, str) and "\x00" not in sound_file


def is_valid_sound_player(player: object) -> bool:
    """Return whether a player command is safe to execute without a shell."""
    return isinstance(player, str) and bool(_SOUND_PLAYER_PATTERN.fullmatch(player))


def resolve_celebration_sound_file(sound_file: object, install_dir: Path | None = None) -> Path | None:
    """Resolve a configured relative-or-absolute sound file when it exists."""
    if not is_valid_sound_file(sound_file):
        logger.warning("Ignoring invalid celebration sound file: %r", sound_file)
        return None

    if not sound_file.strip():
        return None

    candidate = Path(sound_file).expanduser()
    if not candidate.is_absolute():
        base_dir = (install_dir or DEFAULT_INSTALL_DIR).expanduser().resolve()
        candidate = (base_dir / candidate).resolve()
        if not candidate.is_relative_to(base_dir):
            logger.warning("Ignoring celebration sound path outside install directory: %r", sound_file)
            return None

    if not candidate.is_file():
        logger.warning("Celebration sound file does not exist: %s", candidate)
        return None
    return candidate


def _play_sound_file(sound_file: object, player: object) -> bool:
    path = resolve_celebration_sound_file(sound_file)
    if path is None:
        return False
    if not is_valid_sound_player(player):
        logger.warning("Ignoring invalid celebration sound player: %r", player)
        return False
    executable = shutil.which(player)
    if executable is None:
        logger.warning("Celebration sound player is unavailable: %s", player)
        return False
    try:
        subprocess.Popen(
            [executable, str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        logger.warning("Unable to play celebration sound file %s: %s", path, exc)
        return False
    return True


def _play_sound_event(event: object) -> bool:
    """Play an explicitly configured legacy canberra event."""
    if not is_valid_sound_event(event):
        return False
    if not Path(CANBERRA_GTK_PLAY).is_file():
        logger.warning("Legacy celebration sound player is unavailable: %s", CANBERRA_GTK_PLAY)
        return False
    try:
        subprocess.Popen(
            [CANBERRA_GTK_PLAY, "-i", event],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        logger.warning("Unable to play legacy celebration sound event %r: %s", event, exc)
        return False
    return True


def play_celebration_sound(
    sound_file: object,
    player: object = DEFAULT_CELEBRATION_SOUND_PLAYER,
    event: object = None,
) -> bool:
    """Start a configured sound file without blocking, with optional event fallback."""
    if _play_sound_file(sound_file, player):
        return True
    if is_valid_sound_event(event) and event:
        return _play_sound_event(event)
    return False
