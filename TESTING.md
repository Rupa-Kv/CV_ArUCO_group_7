# Testing Documentation — ArUco Escape

## 1. Automated Test Suite

Run all automated tests from `C:\Users\Rupa\Downloads\CV_ASSIGNMENT`:

```powershell
python -m unittest discover -s tests -v
```

### Covered Automated Suites
1. **`tests/test_aruco_roundtrip.py`**
   - Verifies all 8 `DICT_4X4_50` individual markers, 8 blind printable cards, 2 printable 2×2 sheets, and the reference sheet are generated.
   - Verifies OpenCV `ArucoDetector` decodes every single marker and blind card to its exact ID (`0–7`).
   - Verifies multi-marker simultaneous detection on a synthetic scene.
2. **`tests/test_cv_pipeline.py`**
   - Verifies 4-corner orientation calculation across `0°`, `90°`, `180°`, and `270°` rotations.
   - Verifies wrap-around tolerance math (e.g., `342°` within `±25°` of `0°`).
   - Verifies `MarkerEventProcessor` dwell timing, brief frame-dropout grace, and sequence anti-spam cooldown.
3. **`tests/test_engine_and_progression.py`**
   - Validates exact structure: 3 rooms × 3 difficulty levels × 2 puzzles = **18 puzzles**.
   - Verifies initial room/difficulty locking and blind Discovery Journal (`0/8` revealed at start).
   - Verifies unrelated markers fail without solving or leaking marker identities.
   - Verifies timed countdown expiration and retry reset on Puzzle `3.6` (60s Emergency Shutdown).
   - Executes a complete end-to-end 18-puzzle playthrough unlocking all 3 rooms, 8 relics, and final completion state.
4. **`tests/test_ui_smoke.py`**
   - Runs `ArUcoEscapeApp` headlessly via SDL dummy drivers in `--simulate` mode and renders Menu, Story Modal, Gameplay, Discovery Journal, Room Select, and Victory screens.

---

## 2. Live Webcam Manual Verification Checklist

Before final demonstration, verify with physical printed cards in front of the laptop webcam:
- [ ] **Lighting Check**: Test under normal indoor room light; avoid harsh glossy reflections on card faces.
- [ ] **Single Marker (`1.1`, `1.2`)**: Hold `RELIC #1` steady for `~0.65s` on Puzzle `1.1`; verify lock bar fills and Journal unlocks `RELIC #1 -> Torch`.
- [ ] **Wrong Marker Rejection**: Present `RELIC #4` on Puzzle `1.1`; verify `-10 PTS` penalty and wrong-answer banner without unlocking `RELIC #4`.
- [ ] **Orientation (`1.3`, `2.3`)**: Rotate `RELIC #6` (`Star`) to `0°` (`TOP ↑`) and `RELIC #4` (`Gear`) to `90°` clockwise; verify live Angle Gauge turns green and solves.
- [ ] **Combination (`1.4`, `2.4`, `3.4`)**: Hold both required cards side-by-side in frame without overlapping borders.
- [ ] **Sequence (`1.5`, `2.5`, `3.3`)**: Hold first card until step `1/N` registers, remove completely for `~0.7s`, then present next card.
- [ ] **Multi-Step & 60s Timer (`1.6`, `2.6`, `3.5`, `3.6`)**: Verify Stage 1→Stage 2 transition and countdown alarm tick during `3.6`.
