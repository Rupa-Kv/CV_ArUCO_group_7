# Project Technical Report — ArUco Escape (*The Meridian Archive*)

**Project Title:** ArUco Escape – A Story-Driven Interactive Virtual Escape Room Using Computer Vision  
**Location:** `C:\Users\Rupa\Downloads\CV_ASSIGNMENT`  
**Tech Stack:** Python 3.14.6, OpenCV 5.0.0 (`cv2.aruco`), NumPy 2.5.1, Pillow 12.3.0, Pygame-CE 2.5.8, Windows SAPI (`pywin32`), JSON  

---

## 1. Executive Summary

**ArUco Escape – The Meridian Archive** is a complete software-based virtual escape room powered by real-time webcam computer vision and fiducial ArUco markers (`DICT_4X4_50`). Without requiring any external microcontrollers or sensors (no Arduino, Raspberry Pi, or ESP32), the application turns a standard laptop webcam and 8 printed cards into a tangible puzzle-solving interface across **3 interconnected rooms**, **3 difficulty levels per room**, and **18 context-validated puzzles**.

The project balances real-world CV robustness (subpixel corner refinement, temporal dwell stabilization, sequence anti-spam cooldowns, wrap-around orientation math) with immersive game design (panoramic room exploration, zero-spoiler object discovery, blind relic cards, progressive Discovery Journal, synthesized Foley soundscapes, and non-blocking voice narration).

---

## 2. System Architecture & Module Breakdown

The codebase separates computer vision, puzzle logic, configuration, and UI cleanly into 10 modular components:

   - Background daemon thread reading frames non-blockingly so the Pygame UI maintains 30 FPS without I/O stalls.
   - Uses `cv2.CAP_DSHOW` on Windows with fallback to default backend, and safely reports `unavailable` if no camera is present so the app switches seamlessly to Simulator Mode.
2. **ArUco Generation & Detection (`src/cv/aruco_tools.py`, `generate_markers.py`)**
   - Generates all 8 markers (`IDs 0–7`) from `DICT_4X4_50` with generous white quiet-zone borders.
   - Renders spoiler-free printable cards (`RELIC #0`–`#7` + `▲ TOP ▲`), 2×2 print sheets, and a separate Host Reference Sheet.
   - Runs OpenCV 5.0 `cv2.aruco.ArucoDetector` with `CORNER_REFINE_SUBPIX`.
3. **Marker Orientation Calculation (`src/cv/orientation.py`)**
   - Computes clockwise screen rotation `[0°, 360°)` from the top edge vector (`TR - TL`) of the 4 detected corners using `atan2(dy, dx)`.
   - Provides wrap-around-safe angular difference checking (e.g., `342°` is within `±25°` of `0°`).
4. **Marker Event Processing (`src/cv/marker_events.py`)**
   - Converts raw per-frame detections into stable temporal events:
     - **Dwell Stability**: Requires `0.65s` continuous hold (`0.35s` for sequence pulses) before confirming.
     - **Dropout Grace**: Bridges brief `≤ 0.25s` motion-blur/glare frame drops without resetting progress.
     - **Sequence Cooldown**: Prevents a continuously visible card from re-triggering until absent for `≥ 0.70s`.
5. **Context-Based Puzzle Engine (`src/engine/puzzle_engine.py`)**
   - Evaluates CV snapshots **strictly against the active puzzle** (`GameStateManager.active_session`). Unrelated markers are rejected without revealing clues or solving inactive objects.
   - Implements all 5 required interaction types: `single`, `combination`, `sequence`, `orientation`, and `multi_step` (including a 60-second countdown timer on Puzzle `3.6`).
6. **Game State & Progression Manager (`src/engine/game_state.py`)**
   - Enforces room locking (`Haunted Mansion → Ancient Tomb → Secret Laboratory`) and per-room difficulty progression (`Basic → Intermediate → Hard`).
7. **Story Manager (`src/engine/story_manager.py`)**
   - Drives typewriter-animated narrative passages for the main intro, room intros, level transitions, room completions, and final epilogue, alongside color-coded live scanner feedback.
8. **Inventory & Scoring (`src/engine/inventory_score.py`)**
   - Implements the **Blind Discovery Journal** (`0/8` unlocked initially; each relic's true name and archetype unlock only upon legitimate solve), attempt tracking, `-10 PTS` wrong penalties, 3-tier hints (`-15 PTS`), and final `S/A/B/C` rank calculation.
9. **Pygame Interface, Exploration & Audio (`src/ui/app.py`, `theme.py`, `audio.py`)**
   - Renders 9 bespoke photorealistic 16:9 scenes across a `1920 × 1040` panoramic viewport (`WASD` / Arrows / Click-Drag / `< >` arrows) with floating translucent dark-glass HUD panels.
   - Synthesizes 21 NumPy Foley & ambient soundscapes and runs non-blocking Windows SAPI narration.
10. **Configuration Loader (`src/data/config_loader.py`, `config/*.json`)**
    - Validates structural invariants at load time (exact 8 markers, 3 rooms × 3 difficulties × 2 puzzles = 18 puzzles).

---

## 3. Story, Marker Mapping & Puzzle Coverage

### Connected Narrative (*The Meridian Archive*)
Dr. Aris Thorne vanished while testing the **Aethelgard Core**, locking its controls across 8 Relic Glyphs spanning three connected eras beneath his estate:
- **Act I — Haunted Mansion**: Uncover Thorne's manor clues, align the Grandfather Clock, open the Secret Passage bookcase, and unseal the Cellar Vault.
- **Act II — Ancient Tomb**: Translate eroded sandstone glyphs, appease the Basalt Guardian, ignite the Obsidian Altar, and uncover the hidden steel lift beneath the Artifact Chamber.
- **Act III — Secret Laboratory**: Authenticate Thorne's optical terminal, restore auxiliary power, bypass the laser handshake, balance the plasma circuit, and complete the 60-second Emergency Shutdown to free Thorne from temporal stasis.

### Marker Reuse Summary (`DICT_4X4_50`)

| ID | Internal Object | Card Label | Used In Puzzles |
|---:|---|---|---|
| `0` | Key | `RELIC #0` | `1.2`, `1.6`, `2.5`, `3.3`, `3.5`, `3.6` |
| `1` | Torch | `RELIC #1` | `1.1`, `1.5`, `2.4`, `3.6` |
| `2` | Magnifying Glass | `RELIC #2` | `2.1`, `2.5`, `3.3`, `3.5` |
| `3` | Crystal | `RELIC #3` | `1.6`, `2.4`, `2.5`, `2.6`, `3.4`, `3.6` |
| `4` | Gear | `RELIC #4` | `1.4`, `2.3`, `3.2`, `3.3`, `3.6` |
| `5` | Moon | `RELIC #5` | `1.5`, `1.6`, `2.2`, `2.6`, `3.6` |
| `6` | Star | `RELIC #6` | `1.3`, `1.5`, `2.6`, `3.4` |
| `7` | Book | `RELIC #7` | `1.4`, `2.5`, `3.1`, `3.5` |

---

## 4. Technical & Design Problems Encountered and Solutions Implemented

During design, implementation, and interactive testing, several real engineering and UX problems emerged. Each was diagnosed and resolved as documented below:

### Problem 1: OpenCV 5.0 API Changes & Python 3.14 Compatibility
- **Issue:** The environment runs `Python 3.14.6` with `opencv-python 5.0.0`. Traditional ArUco snippets calling `cv2.aruco.detectMarkers()` or `cv2.aruco.drawMarker()` fail in OpenCV 4.7+/5.0, and legacy `pygame` lacked prebuilt Python 3.14 wheels.
- **Solution:** Built `aruco_tools.py` on the modern `cv2.aruco.ArucoDetector` and `cv2.aruco.generateImageMarker` APIs (verified built into `opencv-python 5.0.0`), and adopted `pygame-ce 2.5.8` (which provides native `cp314-win_amd64` wheels and the standard `pygame` API).

### Problem 2: Webcam Mirroring Breaking ArUco Decoding & Rotation Sign
- **Issue:** Horizontally flipping a webcam frame before detection corrupts the asymmetric binary grid of `DICT_4X4_50` markers, causing detection failure. Conversely, without an orientation reference on physical cards, players cannot tell which edge corresponds to `0°`.
- **Solution:** Detection runs strictly on the **raw unmirrored camera frame**. Printable cards include a bold `▲ TOP ▲` header arrow (without spoiling the card's name), and the scanner UI overlays a live circular **Angle Gauge** showing current degrees vs. target tolerance (`±25°`).

### Problem 3: Marker Flicker & Sequence Entry Spam
- **Issue:** Raw frame-by-frame detection drops markers briefly under motion blur and registers stationary cards 30 times per second, making `sequence` puzzles impossible without debouncing.
- **Solution:** Implemented `MarkerEventProcessor` with a `0.65s` dwell hold bar, a `0.25s` brief-dropout grace window, and a `0.70s` absence cooldown before an already-seen ID can re-trigger as a new sequence entry.

### Problem 4: Printable Card Labels Spoiling Puzzle Deduction
- **Issue:** Printing object names (`KEY`, `TORCH`, `STAR`) directly onto the physical cards turned every puzzle into trivial word matching rather than deduction.
- **Solution:** Separated assets into **blind player cards** (`RELIC #0`–`#7` only) and a separate evaluator **Reference Sheet** (`reference_sheet.png`). In-game, the **Discovery Journal** starts with all 8 cards as `???` and reveals each card's identity only after the player legitimately solves a puzzle/stage using it.

### Problem 5: Repeated Wrong-Answer Loop & TTS Stuttering on `RELIC #0`
- **Issue:** Testing `RELIC #0` on Puzzle `1.1` initially triggered a repeating loop: `_emit_wrong` used a `1.6s` cooldown timer, so leaving a wrong card active in Simulator Mode (or held in front of the webcam) re-fired `"wrong"` every `1.6s`, draining `-10 PTS` repeatedly and interrupting the Windows SAPI speech mid-sentence over and over.
- **Solution:**
  1. Changed `_emit_wrong` in `puzzle_engine.py` to **one-shot per continuous wrong marker signature**—re-arming only when the wrong card is removed or changed.
  2. Added simulator auto-clear on `"wrong"` in `app.py` so players can click the next relic immediately.
  3. Added `pythoncom.PumpWaitingMessages()` and a `1.0s` duplicate-text debounce in `AudioManager` (`audio.py`) so SAPI narration stays responsive and never loops.

### Problem 6: Multi-Step Stage State Bleed (`Puzzle 2.6`)
- **Issue:** Unit testing `Puzzle 2.6` caught that when Stage 0 (`orientation` of Star) completed and immediately incremented `stage_index` to Stage 1 (`combination` of Crystal + Moon), continuing detections from Stage 0 evaluated against Stage 1 and emitted `"wrong"`.
- **Solution:** Updated `app.py` to call `marker_processor.reset()` and clear simulator selections immediately upon `stage_complete`, ensuring Stage 2 starts with a clean temporal buffer.

### Problem 7: Unimmersive Geometric UI & Visible Hotspot Spoilers
- **Issue:** Early UI prototypes used procedural shapes and visible yellow circular badges (`1.1`, `1.3`) overlaid on objects, revealing exactly where to click and breaking escape-room immersion.
- **Solution:** Generated **9 bespoke photorealistic 16:9 scenes** (one per room × difficulty tier; retrying a transient HTTP 503 capacity error on `secret_lab_hard`), replaced boxy panels with translucent dark-glass edge drawers, removed all visible target pins, and implemented a `1920 × 1040` panoramic exploration camera (`WASD`/Arrows/Click-Drag) with a subtle cursor shift over inspectable objects.

### Problem 8: Flat Generic Beeps vs. Interactive Escape-Room Audio
- **Issue:** TTS defaulted to OFF and puzzle completions played only basic sine tones, lacking physical feedback for doors, locks, clocks, and mechanisms.
- **Solution:** Enabled `VOICE: ON` and `SFX: ON` by default, initialized `pygame.mixer` at `44100 Hz` before `pygame.init()`, and synthesized 21 zero-dependency NumPy Foley & ambient tracks (`padlock_unlock` with metallic snap + wooden door creak, `clock_chime`, `bookcase_slide`, `stone_chest`, `fire_whoosh`, `guardian_gear`, `core_shutdown`, `footstep`, etc.) mapped via `"solve_sfx"` in room configs.

---

## 5. Verification & Test Results

Automated verification was run via `python -m unittest discover -s tests -v` after the final code edit (**14/14 tests passed in 1.161s**):

| Test Suite | Scope Verified | Result |
|---|---|---|
| `tests/test_aruco_roundtrip.py` (4 tests) | Generation & exact OpenCV decoding of 8 individual markers, 8 blind cards, 2 printable sheets, reference sheet, and multi-marker scene | Passed |
| `tests/test_cv_pipeline.py` (3 tests) | `0° / 90° / 180° / 270°` corner angle accuracy, wrap-around tolerance, dropout grace, and sequence anti-spam cooldown | Passed |
| `tests/test_engine_and_progression.py` (6 tests) | 18-puzzle schema validation, blind journal isolation, one-shot wrong-marker protection, 60s timer expiry & retry, full 18-puzzle playthrough | Passed |
| `tests/test_ui_smoke.py` (1 test) | Headless SDL rendering of Menu, Story, Room Select, Journal, Victory, panoramic panning, empty-click vs. discovery, and all 21 SFX + 3 ambience tracks | Passed |

*Note:* Automated tests run headlessly with synthetic marker snapshots and dummy SDL drivers; physical paper-card lighting accuracy and live speaker audio should be verified interactively during demo setup using `TESTING.md`.
