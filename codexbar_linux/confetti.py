"""Small GTK/Cairo confetti overlay for desktop celebrations."""

import logging
import random
from dataclasses import dataclass

logger = logging.getLogger("codexbar-linux")


@dataclass
class _Particle:
    x: float
    y: float
    size: float
    speed: float
    drift: float
    angle: float
    spin: float
    color: tuple[float, float, float]


class _ConfettiOverlay:
    """Transparent, non-focusable overlay windows for the active display."""

    _COLORS = (
        (0.95, 0.20, 0.33),
        (1.00, 0.71, 0.13),
        (0.20, 0.71, 0.42),
        (0.20, 0.55, 0.95),
        (0.66, 0.31, 0.91),
    )

    def __init__(self, Gtk, Gdk, GLib, cairo, duration_ms: int, on_finished=None):
        self.Gtk = Gtk
        self.Gdk = Gdk
        self.GLib = GLib
        self.cairo = cairo
        self.duration_ms = duration_ms
        self.on_finished = on_finished
        self.windows = []
        self.particles: dict[object, list[_Particle]] = {}
        self._closed = False

    def show(self) -> None:
        display = self.Gdk.Display.get_default()
        if display is None:
            raise RuntimeError("No graphical display is available")

        for index in range(display.get_n_monitors()):
            monitor = display.get_monitor(index)
            geometry = monitor.get_geometry()
            window = self._create_window(geometry)
            self.windows.append(window)
            self.particles[window] = self._make_particles(geometry.width, geometry.height)
            window.show_all()

        if not self.windows:
            raise RuntimeError("No monitors are available")
        self.GLib.timeout_add(33, self._animate)
        self.GLib.timeout_add(self.duration_ms, self.close)

    def _create_window(self, geometry):
        window = self.Gtk.Window(type=self.Gtk.WindowType.POPUP)
        screen = window.get_screen()
        visual = screen.get_rgba_visual()
        if visual is None:
            raise RuntimeError("The current display does not support transparency")
        window.set_visual(visual)
        window.set_app_paintable(True)
        window.set_decorated(False)
        window.set_keep_above(True)
        window.set_skip_taskbar_hint(True)
        window.set_skip_pager_hint(True)
        window.set_accept_focus(False)
        window.set_focus_on_map(False)
        window.move(geometry.x, geometry.y)
        window.set_size_request(geometry.width, geometry.height)
        window.connect("draw", self._draw)
        return window

    def _make_particles(self, width: int, height: int) -> list[_Particle]:
        count = max(90, min(240, (width * height) // 12000))
        return [
            _Particle(
                x=random.uniform(0, width),
                y=random.uniform(-height, 0),
                size=random.uniform(7, 15),
                speed=random.uniform(8, 18),
                drift=random.uniform(-2.5, 2.5),
                angle=random.uniform(0, 6.28),
                spin=random.uniform(-0.25, 0.25),
                color=random.choice(self._COLORS),
            )
            for _ in range(count)
        ]

    def _draw(self, window, context) -> bool:
        context.save()
        context.set_operator(self.cairo.OPERATOR_SOURCE)
        context.set_source_rgba(0, 0, 0, 0)
        context.paint()
        context.restore()

        context.set_operator(self.cairo.OPERATOR_OVER)
        for particle in self.particles.get(window, []):
            context.save()
            context.translate(particle.x, particle.y)
            context.rotate(particle.angle)
            context.set_source_rgba(*particle.color, 0.95)
            context.rectangle(-particle.size / 2, -particle.size / 3, particle.size, particle.size * 0.66)
            context.fill()
            context.restore()
        return False

    def _animate(self) -> bool:
        if self._closed:
            return False
        for window, particles in self.particles.items():
            _, height = window.get_size()
            for particle in particles:
                particle.y += particle.speed
                particle.x += particle.drift
                particle.angle += particle.spin
                if particle.y > height + particle.size:
                    particle.y = -particle.size
            window.queue_draw()
        return True

    def close(self) -> bool:
        if self._closed:
            return False
        self._closed = True
        for window in self.windows:
            window.destroy()
        if self.on_finished:
            self.on_finished()
        return False


def show_confetti(duration_ms: int, on_finished=None) -> bool:
    """Show a transparent overlay. Return ``False`` for ``GLib.idle_add``."""
    try:
        import cairo
        import gi

        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk, GLib, Gtk

        _ConfettiOverlay(Gtk, Gdk, GLib, cairo, duration_ms, on_finished).show()
    except Exception as exc:
        logger.warning("Unable to show confetti overlay: %s", exc)
        if on_finished:
            on_finished()
    return False


def run_confetti_demo(
    duration_ms: int = 3000,
    sound_file: str | None = None,
    sound_player: str | None = None,
    sound_event: str | None = None,
) -> bool:
    """Run a standalone confetti demo without fetching provider data."""
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
    except Exception as exc:
        logger.warning("Unable to start confetti demo: %s", exc)
        return False

    shown = {"value": False}

    def quit_demo() -> None:
        if shown["value"]:
            Gtk.main_quit()

    def show_demo() -> bool:
        shown["value"] = True
        if sound_file or sound_event:
            from .sound import play_celebration_sound

            play_celebration_sound(sound_file, sound_player, sound_event)
        return show_confetti(duration_ms, on_finished=quit_demo)

    from gi.repository import GLib

    GLib.idle_add(show_demo)
    Gtk.main()
    return True
