"""Overall game state, room/difficulty unlocking, and active puzzle context."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from src.data.config_loader import GameConfig
from src.engine.inventory_score import InventoryScoreManager
from src.engine.puzzle_engine import ActivePuzzleSession, PuzzleEngine


class GameStateManager:
    """Manages progression across 3 rooms, 3 difficulty levels per room, and 18 puzzles."""

    def __init__(self, config: GameConfig) -> None:
        self.config = config
        self.inventory = InventoryScoreManager(config.markers)
        tol = float(config.markers.get("orientation_tolerance_deg", 25.0))
        self.puzzle_engine = PuzzleEngine(default_tolerance_deg=tol)

        self.current_room_id: str = config.room_order[0]
        self.current_difficulty: str = config.difficulty_order[0]
        self.active_session: Optional[ActivePuzzleSession] = None
        self.game_completed: bool = False

    def is_room_unlocked(self, room_id: str) -> bool:
        idx = self.config.room_order.index(room_id)
        if idx == 0:
            return True
        prev_room = self.config.room_order[idx - 1]
        return self.is_room_completed(prev_room)

    def is_difficulty_unlocked(self, room_id: str, difficulty: str) -> bool:
        if not self.is_room_unlocked(room_id):
            return False
        d_idx = self.config.difficulty_order.index(difficulty)
        if d_idx == 0:
            return True
        prev_diff = self.config.difficulty_order[d_idx - 1]
        return self.is_difficulty_completed(room_id, prev_diff)

    def is_difficulty_completed(self, room_id: str, difficulty: str) -> bool:
        puzzles = self.config.rooms[room_id]["difficulties"][difficulty]
        return all(p["puzzle_id"] in self.inventory.solved_puzzles for p in puzzles)

    def is_room_completed(self, room_id: str) -> bool:
        return all(
            self.is_difficulty_completed(room_id, diff)
            for diff in self.config.difficulty_order
        )

    def get_room_solved_count(self, room_id: str) -> Tuple[int, int]:
        puzzles = self.get_all_room_puzzles(room_id)
        solved = sum(1 for p in puzzles if p["puzzle_id"] in self.inventory.solved_puzzles)
        return solved, len(puzzles)

    def get_all_room_puzzles(self, room_id: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for diff in self.config.difficulty_order:
            out.extend(self.config.rooms[room_id]["difficulties"][diff])
        return out

    def get_current_puzzles(self) -> List[Dict[str, Any]]:
        return self.config.rooms[self.current_room_id]["difficulties"][self.current_difficulty]

    def select_room_and_difficulty(self, room_id: str, difficulty: str) -> bool:
        if not self.is_difficulty_unlocked(room_id, difficulty):
            return False
        self.current_room_id = room_id
        self.current_difficulty = difficulty
        self.active_session = None
        return True

    def activate_puzzle(self, puzzle_id: str) -> ActivePuzzleSession:
        for p in self.get_current_puzzles():
            if p["puzzle_id"] == puzzle_id:
                already = puzzle_id in self.inventory.solved_puzzles
                self.active_session = self.puzzle_engine.create_session(p, already_solved=already)
                return self.active_session
        raise KeyError(f"Puzzle '{puzzle_id}' not found in {self.current_room_id}/{self.current_difficulty}")

    def retry_active_puzzle(self) -> Optional[ActivePuzzleSession]:
        if self.active_session is None:
            return None
        pid = self.active_session.puzzle_def["puzzle_id"]
        already = pid in self.inventory.solved_puzzles
        self.active_session = self.puzzle_engine.create_session(
            self.active_session.puzzle_def,
            already_solved=already,
        )
        return self.active_session

    def check_transitions_after_solve(self) -> Dict[str, Any]:
        """Determine if solving the current puzzle unlocked a difficulty, room, or final victory."""
        room_id = self.current_room_id
        diff = self.current_difficulty
        diff_done = self.is_difficulty_completed(room_id, diff)
        room_done = self.is_room_completed(room_id)
        all_done = all(self.is_room_completed(r) for r in self.config.room_order)
        if all_done:
            self.game_completed = True

        next_diff: Optional[str] = None
        if diff_done and not room_done:
            d_idx = self.config.difficulty_order.index(diff)
            if d_idx + 1 < len(self.config.difficulty_order):
                next_diff = self.config.difficulty_order[d_idx + 1]

        next_room: Optional[str] = None
        if room_done and not all_done:
            r_idx = self.config.room_order.index(room_id)
            if r_idx + 1 < len(self.config.room_order):
                next_room = self.config.room_order[r_idx + 1]

        return {
            "difficulty_completed": diff_done,
            "room_completed": room_done,
            "game_completed": all_done,
            "next_difficulty": next_diff,
            "next_room": next_room,
        }
