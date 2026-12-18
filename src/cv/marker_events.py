"""Temporal marker event processing: dwell stability, dropout grace, and sequence cooldown."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from src.cv.aruco_tools import DetectedMarker
from src.cv.orientation import calculate_marker_angle_deg


@dataclass
class _TrackState:
    first_seen_at: float
    last_seen_at: float
    last_angle_deg: float
    center: Tuple[float, float]
    sequence_armed: bool = True
    sequence_triggered: bool = False
    last_absent_since: Optional[float] = None


@dataclass
class MarkerFrameSnapshot:
    """Processed CV state for a single tick/frame."""

    timestamp: float
    raw_visible_ids: Set[int]
    active_ids: Set[int]  # Includes brief dropout grace window
    stable_ids: Set[int]  # Held >= hold_duration_sec
    newly_appeared_ids: List[int]  # One-shot sequence events
    angles_deg: Dict[int, float]
    hold_progress: Dict[int, float]


class MarkerEventProcessor:
    """Converts noisy per-frame detections into stable hold and sequence events."""

    def __init__(
        self,
        hold_duration_sec: float = 0.65,
        sequence_hold_sec: float = 0.35,
        dropout_grace_sec: float = 0.25,
        sequence_absence_cooldown_sec: float = 0.70,
    ) -> None:
        self.hold_duration_sec = float(hold_duration_sec)
        self.sequence_hold_sec = float(sequence_hold_sec)
        self.dropout_grace_sec = float(dropout_grace_sec)
        self.sequence_absence_cooldown_sec = float(sequence_absence_cooldown_sec)
        self._tracks: Dict[int, _TrackState] = {}

    def reset(self) -> None:
        """Clear all tracked marker state (e.g., when switching active puzzle)."""
        self._tracks.clear()

    def update(
        self,
        detections: List[DetectedMarker],
        now: Optional[float] = None,
    ) -> MarkerFrameSnapshot:
        """Update temporal state with current frame detections and return snapshot."""
        ts = time.monotonic() if now is None else float(now)
        raw_visible_ids: Set[int] = set()

        for det in detections:
            mid = det.marker_id
            raw_visible_ids.add(mid)
            angle = calculate_marker_angle_deg(det.corners)

            if mid not in self._tracks:
                self._tracks[mid] = _TrackState(
                    first_seen_at=ts,
                    last_seen_at=ts,
                    last_angle_deg=angle,
                    center=det.center,
                    sequence_armed=True,
                    sequence_triggered=False,
                    last_absent_since=None,
                )
            else:
                tr = self._tracks[mid]
                # If marker returned after longer than dropout grace, reset its dwell timer
                if tr.last_absent_since is not None and (ts - tr.last_seen_at) > self.dropout_grace_sec:
                    tr.first_seen_at = ts
                    if (ts - tr.last_absent_since) >= self.sequence_absence_cooldown_sec:
                        tr.sequence_armed = True
                        tr.sequence_triggered = False
                tr.last_seen_at = ts
                tr.last_angle_deg = angle
                tr.center = det.center
                tr.last_absent_since = None

        # Mark absent markers and prune stale ones
        stale_ids: List[int] = []
        for mid, tr in self._tracks.items():
            if mid not in raw_visible_ids:
                if tr.last_absent_since is None:
                    tr.last_absent_since = ts
                # Once gone longer than absence cooldown, re-arm sequence trigger and prune
                if (ts - tr.last_absent_since) >= max(self.sequence_absence_cooldown_sec, self.dropout_grace_sec):
                    stale_ids.append(mid)

        for mid in stale_ids:
            del self._tracks[mid]

        active_ids: Set[int] = set()
        stable_ids: Set[int] = set()
        newly_appeared_ids: List[int] = []
        angles_deg: Dict[int, float] = {}
        hold_progress: Dict[int, float] = {}

        for mid, tr in sorted(self._tracks.items()):
            absent_time = 0.0 if tr.last_absent_since is None else (ts - tr.last_absent_since)
            if absent_time <= self.dropout_grace_sec:
                active_ids.add(mid)
                angles_deg[mid] = tr.last_angle_deg
                held = max(0.0, ts - tr.first_seen_at)
                progress = min(1.0, held / self.hold_duration_sec) if self.hold_duration_sec > 0 else 1.0
                hold_progress[mid] = progress
                if held >= self.hold_duration_sec:
                    stable_ids.add(mid)
                if tr.sequence_armed and not tr.sequence_triggered and held >= self.sequence_hold_sec:
                    tr.sequence_triggered = True
                    tr.sequence_armed = False
                    newly_appeared_ids.append(mid)

        return MarkerFrameSnapshot(
            timestamp=ts,
            raw_visible_ids=raw_visible_ids,
            active_ids=active_ids,
            stable_ids=stable_ids,
            newly_appeared_ids=newly_appeared_ids,
            angles_deg=angles_deg,
            hold_progress=hold_progress,
        )
