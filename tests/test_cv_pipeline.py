"""Unit tests for orientation calculation and temporal marker event processing."""

import unittest
from pathlib import Path

import cv2
import numpy as np

from src.cv.aruco_tools import ArucoMarkerDetector, DetectedMarker, generate_marker_image
from src.cv.marker_events import MarkerEventProcessor
from src.cv.orientation import (
    angular_difference_deg,
    calculate_marker_angle_deg,
    is_angle_within_tolerance,
)


class TestCVPipeline(unittest.TestCase):
    """Test 4-corner orientation math and temporal anti-flicker/sequence rules."""

    def setUp(self) -> None:
        self.detector = ArucoMarkerDetector("DICT_4X4_50")

    def test_rotation_angles_0_90_180_270(self) -> None:
        upright = generate_marker_image(6, size_px=260, quiet_zone_px=40)
        cases = [
            (upright, 0.0),
            (cv2.rotate(upright, cv2.ROTATE_90_CLOCKWISE), 90.0),
            (cv2.rotate(upright, cv2.ROTATE_180), 180.0),
            (cv2.rotate(upright, cv2.ROTATE_90_COUNTERCLOCKWISE), 270.0),
        ]
        for img, expected in cases:
            dets = self.detector.detect(img)
            self.assertEqual(len(dets), 1)
            angle = calculate_marker_angle_deg(dets[0].corners)
            self.assertTrue(
                is_angle_within_tolerance(angle, expected, tolerance_deg=5.0),
                f"Expected {expected}, got {angle}",
            )

    def test_wraparound_angular_difference(self) -> None:
        self.assertAlmostEqual(angular_difference_deg(355.0, 5.0), 10.0)
        self.assertTrue(is_angle_within_tolerance(342.0, 0.0, tolerance_deg=25.0))
        self.assertFalse(is_angle_within_tolerance(40.0, 0.0, tolerance_deg=25.0))

    def test_sequence_anti_spam_and_dropout_grace(self) -> None:
        proc = MarkerEventProcessor(
            hold_duration_sec=0.6,
            sequence_hold_sec=0.3,
            dropout_grace_sec=0.25,
            sequence_absence_cooldown_sec=0.7,
        )
        fake_corners = np.array([[0, 0], [100, 0], [100, 100], [0, 100]], dtype=np.float32)
        m1 = [DetectedMarker(marker_id=1, corners=fake_corners, center=(50.0, 50.0))]

        # Initial sight at t=0.0 -> not yet stable or triggered
        s0 = proc.update(m1, now=0.0)
        self.assertEqual(s0.newly_appeared_ids, [])
        self.assertEqual(s0.stable_ids, set())

        # Held through t=0.35 -> sequence triggers ONCE
        s1 = proc.update(m1, now=0.35)
        self.assertEqual(s1.newly_appeared_ids, [1])

        # Held continuously at t=0.65 -> becomes stable, does NOT re-trigger sequence
        s2 = proc.update(m1, now=0.65)
        self.assertEqual(s2.newly_appeared_ids, [])
        self.assertEqual(s2.stable_ids, {1})

        # Brief 0.15s flicker dropout at t=0.80 -> remains active/stable via grace window
        s3 = proc.update([], now=0.80)
        self.assertIn(1, s3.active_ids)
        self.assertIn(1, s3.stable_ids)

        # Returns at t=0.90 -> still does not re-trigger sequence
        s4 = proc.update(m1, now=0.90)
        self.assertEqual(s4.newly_appeared_ids, [])

        # Absent for >= 0.70s -> re-arms sequence for next legitimate appearance
        proc.update([], now=1.0)
        proc.update([], now=1.8)
        proc.update(m1, now=2.0)
        s5 = proc.update(m1, now=2.35)
        self.assertEqual(s5.newly_appeared_ids, [1])


if __name__ == "__main__":
    unittest.main()
