"""Generate all 8 ArUco markers, blind printable player cards, and host reference sheet."""

from pathlib import Path
from src.cv.aruco_tools import generate_all_marker_assets


def main() -> None:
    root = Path(__file__).resolve().parent
    outputs = generate_all_marker_assets(root)
    print(f"Generated {len(outputs['individual'])} individual marker images.")
    print(f"Generated {len(outputs['cards'])} blind player cards.")
    print(f"Generated {len(outputs['sheets'])} printable 2x2 sheets.")
    print(f"Generated host reference sheet: {outputs['reference'][0]}")


if __name__ == "__main__":
    main()
