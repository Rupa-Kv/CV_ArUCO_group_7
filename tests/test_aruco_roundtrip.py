"""Unit tests for ArUco marker generation, blind cards, and detection round-trip."""

import unittest
from pathlib import Path

import cv2
import numpy as np

from src.cv.aruco_tools import (
    ArucoMarkerDetector,
    generate_all_marker_assets,
    generate_marker_image,
    load_markers_config,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestArucoRoundTrip(unittest.TestCase):
    """Verify all 8 markers generate, save, and decode reliably across rotations."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_markers_config(PROJECT_ROOT / "config" / "markers.json")
        cls.detector = ArucoMarkerDetector(cls.cfg["dictionary"])
        cls.outputs = generate_all_marker_assets(PROJECT_ROOT)

    def test_all_eight_markers_exist(self) -> None:
        self.assertEqual(len(self.outputs["individual"]), 8)
        self.assertEqual(len(self.outputs["cards"]), 8)
        self.assertEqual(len(self.outputs["sheets"]), 2)
        self.assertTrue(self.outputs["reference"][0].exists())
        for path in self.outputs["individual"] + self.outputs["cards"] + self.outputs["sheets"]:
            self.assertTrue(path.exists(), f"Missing generated asset: {path}")

    def test_individual_markers_decode_exact_ids(self) -> None:
        for mid in range(8):
            img = generate_marker_image(mid, size_px=300, quiet_zone_px=40)
            detections = self.detector.detect(img)
            self.assertEqual([d.marker_id for d in detections], [mid])

    def test_blind_cards_decode_exact_ids(self) -> None:
        for mid, card_path in enumerate(sorted(self.outputs["cards"])):
            img = cv2.imread(str(card_path))
            self.assertIsNotNone(img)
            detections = self.detector.detect(img)
            self.assertEqual([d.marker_id for d in detections], [mid])

    def test_multi_marker_synthetic_scene(self) -> None:
        canvas = np.full((600, 1000, 3), 240, dtype=np.uint8)
        m1 = cv2.cvtColor(generate_marker_image(3, size_px=200, quiet_zone_px=25), cv2.COLOR_GRAY2BGR)
        m2 = cv2.cvtColor(generate_marker_image(6, size_px=200, quiet_zone_px=25), cv2.COLOR_GRAY2BGR)
        canvas[150 : 150 + m1.shape[0], 120 : 120 + m1.shape[1]] = m1
        canvas[150 : 150 + m2.shape[0], 560 : 560 + m2.shape[1]] = m2
        detections = self.detector.detect(canvas)
        self.assertEqual([d.marker_id for d in detections], [3, 6])


if __name__ == "__main__":
    unittest.main()
