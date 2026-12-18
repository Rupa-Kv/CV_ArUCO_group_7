"""Context-based ArUco puzzle validation engine across all 5 interaction types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from src.cv.marker_events import MarkerFrameSnapshot
from src.cv.orientation import is_angle_within_tolerance


@dataclass
class PuzzleEvalResult:
    """Result of evaluating one frame snapshot against the active puzzle."""

    status: str  # idle | progress | stage_complete | solved | wrong | timeout
    message: str = ""
    progress_ratio: float = 0.0
    newly_discovered_ids: List[int] = field(default_factory=list)
    angle_info: Optional[Dict[str, Any]] = None
    sequence_progress: List[int] = field(default_factory=list)
    sequence_total: int = 0
    stage_label: str = ""


@dataclass
class ActivePuzzleSession:
    """Runtime state for the currently selected puzzle."""

    puzzle_def: Dict[str, Any]
    stage_index: int = 0
    sequence_progress: List[int] = field(default_factory=list)
    orient_hold_elapsed: float = 0.0
    remaining_sec: Optional[float] = None
    timed_out: bool = False
    solved: bool = False
    last_wrong_sig: Optional[Tuple[int, ...]] = None
    last_wrong_at: float = -100.0


class PuzzleEngine:
    """Evaluates CV detections ONLY against the currently active puzzle context."""

    ORIENT_HOLD_REQUIRED_SEC = 0.55
    WRONG_COOLDOWN_SEC = 1.6

    def __init__(self, default_tolerance_deg: float = 25.0) -> None:
        self.default_tolerance_deg = float(default_tolerance_deg)

    def create_session(self, puzzle_def: Dict[str, Any], already_solved: bool = False) -> ActivePuzzleSession:
        time_limit = puzzle_def.get("time_limit_sec")
        return ActivePuzzleSession(
            puzzle_def=puzzle_def,
            stage_index=0,
            sequence_progress=[],
            orient_hold_elapsed=0.0,
            remaining_sec=float(time_limit) if time_limit is not None else None,
            timed_out=False,
            solved=already_solved,
        )

    @staticmethod
    def get_current_step(session: ActivePuzzleSession) -> Dict[str, Any]:
        stages = session.puzzle_def.get("stages")
        if stages:
            idx = min(session.stage_index, len(stages) - 1)
            return stages[idx]
        return session.puzzle_def

    def evaluate(
        self,
        session: Optional[ActivePuzzleSession],
        snapshot: MarkerFrameSnapshot,
        dt: float = 0.0,
    ) -> PuzzleEvalResult:
        """Validate marker snapshot against active puzzle session."""
        if session is None:
            return PuzzleEvalResult(status="idle", message="Select an interactive object to activate a puzzle.")

        if session.solved:
            return PuzzleEvalResult(status="solved", message=session.puzzle_def["success_message"], progress_ratio=1.0)

        if session.timed_out:
            return PuzzleEvalResult(
                status="timeout",
                message=session.puzzle_def.get("timeout_response", "Time expired! Click Retry."),
            )

        # Countdown timer for timed puzzles (e.g. Puzzle 3.6)
        if session.remaining_sec is not None:
            session.remaining_sec = max(0.0, session.remaining_sec - max(0.0, dt))
            if session.remaining_sec <= 0.0:
                session.timed_out = True
                return PuzzleEvalResult(
                    status="timeout",
                    message=session.puzzle_def.get("timeout_response", "Time expired! Click Retry."),
                )

        step = self.get_current_step(session)
        itype = step["interaction_type"]
        stage_label = step.get("label", "")

        if itype == "single":
            res = self._eval_single(session, step, snapshot)
        elif itype == "combination":
            res = self._eval_combination(session, step, snapshot)
        elif itype == "orientation":
            res = self._eval_orientation(session, step, snapshot, dt)
        elif itype == "sequence":
            res = self._eval_sequence(session, step, snapshot)
        else:
            raise ValueError(f"Unsupported interaction_type: {itype}")

        res.stage_label = stage_label

        # Clear wrong signature lock once player removes wrong markers
        if not snapshot.stable_ids and not snapshot.newly_appeared_ids:
            session.last_wrong_sig = None

        if res.status == "solved":
            req_ids = [int(x) for x in step["required_markers"]]
            stages = session.puzzle_def.get("stages")
            if stages and session.stage_index < len(stages) - 1:
                session.stage_index += 1
                session.sequence_progress.clear()
                session.orient_hold_elapsed = 0.0
                session.last_wrong_sig = None
                next_label = stages[session.stage_index].get("label", f"Stage {session.stage_index + 1}")
                return PuzzleEvalResult(
                    status="stage_complete",
                    message=f"Stage cleared! Next -> {next_label}",
                    progress_ratio=1.0,
                    newly_discovered_ids=req_ids,
                    stage_label=next_label,
                )
            session.solved = True
            all_req = [int(x) for x in session.puzzle_def.get("required_markers", req_ids)]
            res.newly_discovered_ids = list(dict.fromkeys(req_ids + all_req))
            res.message = session.puzzle_def["success_message"]

        return res

    def _emit_wrong(
        self,
        session: ActivePuzzleSession,
        snapshot: MarkerFrameSnapshot,
        message: str,
        sig: Tuple[int, ...],
    ) -> PuzzleEvalResult:
        # Fire once per continuous wrong card presentation; re-arms only when markers are removed or changed
        if session.last_wrong_sig == sig:
            return PuzzleEvalResult(status="idle")
        session.last_wrong_sig = sig
        session.last_wrong_at = snapshot.timestamp
        return PuzzleEvalResult(status="wrong", message=message)

    def _eval_single(
        self,
        session: ActivePuzzleSession,
        step: Dict[str, Any],
        snapshot: MarkerFrameSnapshot,
    ) -> PuzzleEvalResult:
        req = int(step["required_markers"][0])
        if req in snapshot.stable_ids:
            return PuzzleEvalResult(status="solved", progress_ratio=1.0)
        if req in snapshot.active_ids:
            prog = snapshot.hold_progress.get(req, 0.0)
            return PuzzleEvalResult(
                status="progress",
                message=f"Scanning RELIC #{req}... hold steady",
                progress_ratio=prog,
            )
        if snapshot.stable_ids:
            sig = tuple(sorted(snapshot.stable_ids))
            return self._emit_wrong(session, snapshot, step["wrong_response"], sig)
        return PuzzleEvalResult(status="idle")

    def _eval_combination(
        self,
        session: ActivePuzzleSession,
        step: Dict[str, Any],
        snapshot: MarkerFrameSnapshot,
    ) -> PuzzleEvalResult:
        req_set = {int(x) for x in step["required_markers"]}
        if req_set.issubset(snapshot.stable_ids):
            return PuzzleEvalResult(status="solved", progress_ratio=1.0)

        if req_set.issubset(snapshot.active_ids):
            prog = min(snapshot.hold_progress.get(mid, 0.0) for mid in req_set)
            return PuzzleEvalResult(
                status="progress",
                message="Both relics detected! Hold both steady...",
                progress_ratio=prog,
            )

        matched = req_set & snapshot.active_ids
        if matched:
            best_prog = max(snapshot.hold_progress.get(mid, 0.0) for mid in matched) * 0.45
            return PuzzleEvalResult(
                status="progress",
                message=step.get("partial_response", "Partial match—present all required relics together!"),
                progress_ratio=best_prog,
            )

        if snapshot.stable_ids:
            sig = tuple(sorted(snapshot.stable_ids))
            return self._emit_wrong(session, snapshot, step["wrong_response"], sig)
        return PuzzleEvalResult(status="idle")

    def _eval_orientation(
        self,
        session: ActivePuzzleSession,
        step: Dict[str, Any],
        snapshot: MarkerFrameSnapshot,
        dt: float,
    ) -> PuzzleEvalResult:
        req = int(step["required_markers"][0])
        target = float(step.get("target_angle_deg", 0.0))
        tol = float(step.get("tolerance_deg", self.default_tolerance_deg))

        if req in snapshot.active_ids:
            ang = snapshot.angles_deg[req]
            in_range = is_angle_within_tolerance(ang, target, tol)
            angle_info = {
                "marker_id": req,
                "detected": ang,
                "target": target,
                "tolerance": tol,
                "in_range": in_range,
            }
            if in_range:
                session.orient_hold_elapsed += max(0.05, dt)
                prog = min(1.0, session.orient_hold_elapsed / self.ORIENT_HOLD_REQUIRED_SEC)
                if session.orient_hold_elapsed >= self.ORIENT_HOLD_REQUIRED_SEC:
                    return PuzzleEvalResult(status="solved", progress_ratio=1.0, angle_info=angle_info)
                return PuzzleEvalResult(
                    status="progress",
                    message=f"Aligned ({ang:.0f} deg)! Hold steady...",
                    progress_ratio=prog,
                    angle_info=angle_info,
                )
            else:
                session.orient_hold_elapsed = 0.0
                msg = step.get("wrong_angle_response", f"Rotate to {target:.0f} deg (now {ang:.0f} deg).")
                return PuzzleEvalResult(
                    status="progress",
                    message=f"{msg} [Now: {ang:.0f} deg]",
                    progress_ratio=0.0,
                    angle_info=angle_info,
                )

        session.orient_hold_elapsed = 0.0
        if snapshot.stable_ids:
            sig = tuple(sorted(snapshot.stable_ids))
            return self._emit_wrong(session, snapshot, step["wrong_response"], sig)
        return PuzzleEvalResult(status="idle")

    def _eval_sequence(
        self,
        session: ActivePuzzleSession,
        step: Dict[str, Any],
        snapshot: MarkerFrameSnapshot,
    ) -> PuzzleEvalResult:
        req_seq = [int(x) for x in step["required_markers"]]
        total = len(req_seq)

        for mid in snapshot.newly_appeared_ids:
            expected = req_seq[len(session.sequence_progress)]
            if mid == expected:
                session.sequence_progress.append(mid)
                if len(session.sequence_progress) >= total:
                    return PuzzleEvalResult(
                        status="solved",
                        progress_ratio=1.0,
                        sequence_progress=list(session.sequence_progress),
                        sequence_total=total,
                    )
                return PuzzleEvalResult(
                    status="progress",
                    message=f"Step {len(session.sequence_progress)}/{total} accepted (RELIC #{mid}). Remove and show next relic.",
                    progress_ratio=len(session.sequence_progress) / total,
                    sequence_progress=list(session.sequence_progress),
                    sequence_total=total,
                )
            else:
                session.sequence_progress.clear()
                return PuzzleEvalResult(
                    status="wrong",
                    message=step["wrong_response"],
                    progress_ratio=0.0,
                    sequence_progress=[],
                    sequence_total=total,
                )

        if session.sequence_progress:
            return PuzzleEvalResult(
                status="progress",
                message=f"Sequence {len(session.sequence_progress)}/{total} locked. Present next relic.",
                progress_ratio=len(session.sequence_progress) / total,
                sequence_progress=list(session.sequence_progress),
                sequence_total=total,
            )
        return PuzzleEvalResult(status="idle", sequence_progress=[], sequence_total=total)
