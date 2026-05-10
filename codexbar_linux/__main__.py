"""Entrypoint for codexbar-linux."""

import argparse
import json
import logging


def _json_output() -> None:
    from .codexbar import fetch_all
    from .opencode_provider import fetch_opencode_stats
    from .state import snapshot

    print(json.dumps(snapshot(fetch_all(), fetch_opencode_stats()), sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="Print one usage snapshot as JSON and exit")
    args = parser.parse_args()

    if args.json:
        _json_output()
        return

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    from .app import CodexBarLinuxApp

    app = CodexBarLinuxApp()
    try:
        app.run()
    except KeyboardInterrupt:
        app.quit()


if __name__ == "__main__":
    main()
