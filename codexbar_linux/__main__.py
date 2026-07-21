"""Entrypoint for codexbar-linux."""

import argparse
import json


def _json_output() -> None:
    from .codexbar import fetch_all
    from .opencode_provider import fetch_opencode_stats
    from .state import snapshot

    print(json.dumps(snapshot(fetch_all(), fetch_opencode_stats()), sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="Print one usage snapshot as JSON and exit")
    parser.add_argument("--test-confetti", action="store_true", help="Show the confetti overlay and exit")
    parser.add_argument("--no-confetti-sound", action="store_true", help="Mute the --test-confetti celebration sound")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    if args.json:
        _json_output()
        return

    if args.test_confetti:
        from .confetti import run_confetti_demo
        from .config import load_config
        from .core.logging import setup_logging

        setup_logging(verbose=args.verbose)
        config = load_config()
        sound_file = None
        sound_player = None
        sound_event = None
        if not args.no_confetti_sound and config.celebration_sound_enabled:
            sound_file = config.celebration_sound_file
            sound_player = config.celebration_sound_player
            sound_event = config.celebration_sound_event
        run_confetti_demo(
            sound_file=sound_file,
            sound_player=sound_player,
            sound_event=sound_event,
        )
        return

    from .app import CodexBarLinuxApp

    app = CodexBarLinuxApp(verbose=args.verbose)
    try:
        app.run()
    except KeyboardInterrupt:
        app.quit()


if __name__ == "__main__":
    main()
