"""Comprehensive unit tests for all 18 puzzles, context validation, journal, and progression."""

import unittest
from pathlib import Path

from src.cv.marker_events import MarkerFrameSnapshot
from src.data.config_loader import load_game_config
from src.engine.game_state import GameStateManager


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def make_snapshot(
    ts: float,
    stable=(),
    active=None,
    newly=(),
    angles=None,
    hold=None,
) -> MarkerFrameSnapshot:
    stable_set = set(stable)
    active_set = set(active) if active is not None else set(stable_set)
    angles_dict = angles or {}
    hold_dict = hold or {mid: 1.0 for mid in active_set}
    return MarkerFrameSnapshot(
        timestamp=ts,
        raw_visible_ids=active_set,
        active_ids=active_set,
        stable_ids=stable_set,
        newly_appeared_ids=list(newly),
        angles_deg=angles_dict,
        hold_progress=hold_dict,
    )


class TestEngineAndProgression(unittest.TestCase):
    """Test configuration integrity, context validation, all 18 puzzles, and progression."""

    def setUp(self) -> None:
        self.cfg = load_game_config(PROJECT_ROOT)
        self.gsm = GameStateManager(self.cfg)

    def test_config_counts_exact_18_puzzles(self) -> None:
        self.assertEqual(len(self.cfg.room_order), 3)
        total = 0
        for rid in self.cfg.room_order:
            for diff in self.cfg.difficulty_order:
                puzzles = self.cfg.rooms[rid]["difficulties"][diff]
                self.assertEqual(len(puzzles), 2)
                total += len(puzzles)
        self.assertEqual(total, 18)

    def test_initial_locks_and_blind_journal(self) -> None:
        self.assertTrue(self.gsm.is_room_unlocked("haunted_mansion"))
        self.assertFalse(self.gsm.is_room_unlocked("ancient_tomb"))
        self.assertFalse(self.gsm.is_room_unlocked("secret_lab"))
        self.assertTrue(self.gsm.is_difficulty_unlocked("haunted_mansion", "basic"))
        self.assertFalse(self.gsm.is_difficulty_unlocked("haunted_mansion", "intermediate"))
        self.assertEqual(self.gsm.inventory.get_discovered_name_map(), {})

    def test_unrelated_markers_do_not_solve_or_reveal(self) -> None:
        session = self.gsm.activate_puzzle("1.1")  # Requires Marker 1 (Torch)
        res = self.gsm.puzzle_engine.evaluate(session, make_snapshot(1.0, stable={4}), dt=0.1)
        self.assertEqual(res.status, "wrong")
        self.assertEqual(self.gsm.inventory.get_discovered_name_map(), {})

    def test_wrong_marker_held_continuously_fires_once_until_removed(self) -> None:
        session = self.gsm.activate_puzzle("1.1")
        # Holding wrong Relic #0 across 5 seconds must fire "wrong" only ONCE
        r1 = self.gsm.puzzle_engine.evaluate(session, make_snapshot(1.0, stable={0}), dt=0.1)
        r2 = self.gsm.puzzle_engine.evaluate(session, make_snapshot(2.0, stable={0}), dt=0.1)
        r3 = self.gsm.puzzle_engine.evaluate(session, make_snapshot(6.0, stable={0}), dt=0.1)
        self.assertEqual(r1.status, "wrong")
        self.assertEqual(r2.status, "idle")
        self.assertEqual(r3.status, "idle")

        # Removing Relic #0 re-arms wrong-answer feedback for a new attempt
        self.gsm.puzzle_engine.evaluate(session, make_snapshot(6.5, stable=set()), dt=0.1)
        r4 = self.gsm.puzzle_engine.evaluate(session, make_snapshot(7.5, stable={0}), dt=0.1)
        self.assertEqual(r4.status, "wrong")

    def test_timed_puzzle_3_6_timeout_and_retry(self) -> None:
        # Unlock secret_lab hard directly on inventory for isolated timer test
        for rid in ["haunted_mansion", "ancient_tomb"]:
            for diff in self.cfg.difficulty_order:
                for p in self.cfg.rooms[rid]["difficulties"][diff]:
                    self.gsm.inventory.solved_puzzles.add(p["puzzle_id"])
        for diff in ["basic", "intermediate"]:
            for p in self.cfg.rooms["secret_lab"]["difficulties"][diff]:
                self.gsm.inventory.solved_puzzles.add(p["puzzle_id"])

        self.assertTrue(self.gsm.select_room_and_difficulty("secret_lab", "hard"))
        session = self.gsm.activate_puzzle("3.6")
        res = self.gsm.puzzle_engine.evaluate(session, make_snapshot(1.0), dt=61.0)
        self.assertEqual(res.status, "timeout")
        retried = self.gsm.retry_active_puzzle()
        self.assertFalse(retried.timed_out)
        self.assertAlmostEqual(retried.remaining_sec, 60.0)

    def _solve_step(self, session, step, t_ref):
        itype = step["interaction_type"]
        if itype == "single":
            mid = step["required_markers"][0]
            return self.gsm.puzzle_engine.evaluate(session, make_snapshot(t_ref[0], stable={mid}), dt=0.1)
        if itype == "combination":
            mids = set(step["required_markers"])
            return self.gsm.puzzle_engine.evaluate(session, make_snapshot(t_ref[0], stable=mids), dt=0.1)
        if itype == "orientation":
            mid = step["required_markers"][0]
            ang = step["target_angle_deg"]
            res = None
            for _ in range(10):
                t_ref[0] += 0.1
                res = self.gsm.puzzle_engine.evaluate(
                    session,
                    make_snapshot(t_ref[0], active={mid}, stable={mid}, angles={mid: ang}),
                    dt=0.1,
                )
                if res.status in ("solved", "stage_complete"):
                    break
            return res
        if itype == "sequence":
            res = None
            for mid in step["required_markers"]:
                t_ref[0] += 0.8
                res = self.gsm.puzzle_engine.evaluate(
                    session,
                    make_snapshot(t_ref[0], active={mid}, newly=[mid]),
                    dt=0.1,
                )
            return res
        raise ValueError(itype)

    def test_full_18_puzzle_playthrough(self) -> None:
        t_ref = [1.0]
        for r_idx, rid in enumerate(self.cfg.room_order):
            self.assertTrue(self.gsm.is_room_unlocked(rid))
            for d_idx, diff in enumerate(self.cfg.difficulty_order):
                self.assertTrue(self.gsm.select_room_and_difficulty(rid, diff))
                for p in self.cfg.rooms[rid]["difficulties"][diff]:
                    session = self.gsm.activate_puzzle(p["puzzle_id"])
                    if p["interaction_type"] == "multi_step":
                        for s_idx, stage in enumerate(p["stages"]):
                            t_ref[0] += 1.0
                            res = self._solve_step(session, stage, t_ref)
                            expected_status = "solved" if s_idx == len(p["stages"]) - 1 else "stage_complete"
                            self.assertEqual(res.status, expected_status, f"Failed on {p['puzzle_id']} stage {s_idx}")
                            self.gsm.inventory.reveal_markers(res.newly_discovered_ids, p["name"])
                    else:
                        t_ref[0] += 1.0
                        res = self._solve_step(session, p, t_ref)
                        self.assertEqual(res.status, "solved", f"Failed on {p['puzzle_id']}")
                        self.gsm.inventory.reveal_markers(res.newly_discovered_ids, p["name"])

                    self.gsm.inventory.record_puzzle_solved(p["puzzle_id"], p["points"])
                    self.gsm.check_transitions_after_solve()

        self.assertTrue(self.gsm.game_completed)
        self.assertEqual(len(self.gsm.inventory.solved_puzzles), 18)
        self.assertEqual(len(self.gsm.inventory.get_discovered_name_map()), 8)
        self.assertGreaterEqual(self.gsm.inventory.score, 2500)


if __name__ == "__main__":
    unittest.main()
