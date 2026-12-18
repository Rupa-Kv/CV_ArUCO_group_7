"""Marker orientation calculation and angular tolerance helpers."""

from __future__ import annotations

import math
import numpy as np


def calculate_marker_angle_deg(corners: np.ndarray) -> float:
    """Compute clockwise screen rotation angle in [0, 360) from ArUco corners [TL, TR, BR, BL].

    0 deg = upright (top edge horizontal left->right)
    90 deg = rotated 90 deg clockwise
    180 deg = upside down
    270 deg = rotated 90 deg counter-clockwise
    """
    pts = np.asarray(corners, dtype=np.float32).reshape(4, 2)
    tl, tr = pts[0], pts[1]
    dx = float(tr[0] - tl[0])
    dy = float(tr[1] - tl[1])
    angle = math.degrees(math.atan2(dy, dx)) % 360.0
    return angle


def angular_difference_deg(angle_a: float, angle_b: float) -> float:
    """Return shortest unsigned angular distance between two angles in [0, 180]."""
    diff = (float(angle_a) - float(angle_b) + 180.0) % 360.0 - 180.0
    return abs(diff)


def is_angle_within_tolerance(
    detected_deg: float,
    target_deg: float,
    tolerance_deg: float = 25.0,
) -> bool:
    """Check whether detected_deg is within tolerance_deg of target_deg (wrap-safe)."""
    return angular_difference_deg(detected_deg, target_deg) <= float(tolerance_deg)
