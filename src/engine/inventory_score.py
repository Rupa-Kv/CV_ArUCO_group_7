"""Discovery Journal (inventory), attempt tracking, hint penalties, and scoring."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple


@dataclass
class RelicEntry:
    """Metadata and discovery state for one of the 8 ArUco relics."""

    marker_id: int
    card_label: str
    true_name: str
    archetype: str
    description: str
    discovered: bool = False
    discovered_in: str = ""


class InventoryScoreManager:
    """Tracks discovered relic meanings, hints used, attempts, and score."""

    WRONG_PENALTY = 10
    HINT_PENALTY = 15

    def __init__(self, markers_cfg: Dict) -> None:
        self.relics: Dict[int, RelicEntry] = {}
        for str_id, meta in markers_cfg["markers"].items():
            mid = int(str_id)
            self.relics[mid] = RelicEntry(
                marker_id=mid,
                card_label=meta["card_label"],
                true_name=meta["name"],
                archetype=meta["archetype"],
                description=meta["description"],
                discovered=False,
                discovered_in="",
            )

        self.score: int = 0
        self.total_attempts: int = 0
        self.wrong_attempts: int = 0
        self.hints_used: int = 0
        self.solved_puzzles: Set[str] = set()
        self.hint_tier_by_puzzle: Dict[str, int] = {}

    def get_discovered_name_map(self) -> Dict[int, str]:
        """Return {marker_id: true_name} ONLY for markers already discovered by the player."""
        return {mid: r.true_name for mid, r in self.relics.items() if r.discovered}

    def reveal_markers(self, marker_ids: List[int], puzzle_name: str) -> List[RelicEntry]:
        """Unlock marker meanings in the Discovery Journal after legitimate solve."""
        newly_unlocked: List[RelicEntry] = []
        for mid in marker_ids:
            entry = self.relics.get(mid)
            if entry and not entry.discovered:
                entry.discovered = True
                entry.discovered_in = puzzle_name
                newly_unlocked.append(entry)
        return newly_unlocked

    def record_wrong_attempt(self) -> None:
        self.total_attempts += 1
        self.wrong_attempts += 1
        self.score = max(0, self.score - self.WRONG_PENALTY)

    def record_puzzle_solved(self, puzzle_id: str, base_points: int, time_bonus: int = 0) -> int:
        """Award points once per puzzle; returns points awarded."""
        self.total_attempts += 1
        if puzzle_id in self.solved_puzzles:
            return 0
        self.solved_puzzles.add(puzzle_id)
        earned = int(base_points) + max(0, int(time_bonus))
        self.score += earned
        return earned

    def reveal_next_hint(self, puzzle_id: str, hints: List[str]) -> Tuple[str, int, int]:
        """Reveal the next progressive hint for puzzle_id.

        Returns (hint_text, current_tier, total_tiers).
        """
        total = len(hints)
        if total == 0:
            return ("No hints available.", 0, 0)

        current = self.hint_tier_by_puzzle.get(puzzle_id, 0)
        if current < total:
            current += 1
            self.hint_tier_by_puzzle[puzzle_id] = current
            self.hints_used += 1
            self.score = max(0, self.score - self.HINT_PENALTY)

        return (hints[current - 1], current, total)

    def get_revealed_hints(self, puzzle_id: str, hints: List[str]) -> List[str]:
        tier = self.hint_tier_by_puzzle.get(puzzle_id, 0)
        return hints[:tier]

    def get_rank(self) -> str:
        if len(self.solved_puzzles) < 18:
            return "IN PROGRESS"
        if self.score >= 2500 and self.wrong_attempts <= 3 and self.hints_used <= 2:
            return "S — GRAND ARCHIVIST"
        if self.score >= 2100:
            return "A — MASTER SEEKER"
        if self.score >= 1600:
            return "B — FIELD INVESTIGATOR"
        return "C — SURVIVOR"
