"""Loads and validates marker, story, and 3-room (18-puzzle) JSON configurations."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List


ROOM_ORDER = ["haunted_mansion", "ancient_tomb", "secret_lab"]
DIFFICULTY_ORDER = ["basic", "intermediate", "hard"]


@dataclass
class GameConfig:
    """Complete validated configuration bundle."""

    markers: Dict[str, Any]
    story: Dict[str, Any]
    rooms: Dict[str, Dict[str, Any]]
    room_order: List[str]
    difficulty_order: List[str]


def _load_json(path: Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_game_config(project_root: Path) -> GameConfig:
    """Load markers, story, and all 3 room JSON files with structural validation."""
    config_dir = project_root / "config"
    markers = _load_json(config_dir / "markers.json")
    story = _load_json(config_dir / "story.json")

    if len(markers.get("markers", {})) != 8:
        raise ValueError("markers.json must define exactly 8 markers (IDs 0-7).")

    rooms: Dict[str, Dict[str, Any]] = {}
    total_puzzles = 0
    for room_id in ROOM_ORDER:
        room_path = config_dir / "rooms" / f"{room_id}.json"
        room_data = _load_json(room_path)
        diffs = room_data.get("difficulties", {})
        for diff in DIFFICULTY_ORDER:
            puzzles = diffs.get(diff, [])
            if len(puzzles) != 2:
                raise ValueError(
                    f"Room '{room_id}' difficulty '{diff}' must contain exactly 2 puzzles, found {len(puzzles)}."
                )
            total_puzzles += len(puzzles)
        rooms[room_id] = room_data

    if total_puzzles != 18:
        raise ValueError(f"Expected 18 puzzles total, found {total_puzzles}.")

    return GameConfig(
        markers=markers,
        story=story,
        rooms=rooms,
        room_order=list(ROOM_ORDER),
        difficulty_order=list(DIFFICULTY_ORDER),
    )
