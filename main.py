"""Entry point for ArUco Escape — The Meridian Archive."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.ui.app import ArUcoEscapeApp


def main() -> None:
    parser = argparse.ArgumentParser(description="ArUco Escape — Interactive CV Escape Room")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Run with interactive virtual marker buttons instead of physical webcam.",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent
    app = ArUcoEscapeApp(project_root=project_root, simulate_mode=args.simulate)
    app.run()


if __name__ == "__main__":
    main()
