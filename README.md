# ArUco Escape — The Meridian Archive

**A Story-Driven Interactive Virtual Escape Room Using Computer Vision**

Players explore three interconnected chambers (**Haunted Mansion**, **Ancient Tomb**, and **Secret Laboratory**) across **18 puzzles** by moving around photorealistic panoramic rooms, clicking objects to discover clues, and physically presenting, combining, rotating, and sequencing **8 blind printed ArUco marker cards (`RELIC #0` – `RELIC #7`)** in front of a laptop webcam.

---

## Key Features

- **Real-Time Computer Vision (`DICT_4X4_50`)**: Detects single markers, simultaneous multi-marker combinations, anti-spam marker sequences, 4-corner orientation angles (`0° / 90° / 180° / 270° ± 25°`), and multi-step challenges.
- **Blind Relic Mystery**: Printable player cards carry only neutral labels (`RELIC #0`–`RELIC #7`) and a `▲ TOP ▲` arrow—**no object names are printed on the cards**. Meanings (`Key`, `Torch`, `Magnifying Glass`, `Crystal`, `Gear`, `Moon`, `Star`, `Book`) are deduced from clues and unlocked in the in-game **Discovery Journal**.
- **Panoramic Exploration (Zero Spoiler Pins)**: Rooms render across a `1920 × 1040` panoramic space inside a `1280 × 780` viewport with no visible puzzle circles or numbers—players move around and click objects directly to discover what is interactive.
- **Overarching Storyline**: Typewriter-animated main introduction, room introductions, level transitions, room completion stories, and a final epilogue rescue reveal.
- **Voice Narration & Procedural Foley Audio**: Built-in Windows SAPI voice narration (`VOICE: ON/OFF`), per-room ambient soundscapes, footsteps, search taps, and 21 synthesized sound effects (door creaks, padlock clicks, clock gongs, stone chest rumbles, fire ignition, sci-fi terminals, reactor shutdown).
- **Gameplay Systems**: Progressive 3-tier hints (`-15 PTS`), one-shot wrong-answer feedback (`-10 PTS`), attempt tracking, 60-second timed finale (`3.6`), scoring & rank evaluation (`S`–`C`), and level/room unlocking.
- **Simulator Fallback Mode**: Automatically engages if no webcam is connected, or via `--simulate`, allowing full testing with virtual clickable cards and angle presets.

---

## Hardware & Software Prerequisites

### Hardware
- Windows laptop or desktop computer
- Built-in or USB webcam *(optional if running `--simulate`)*
- Printed ArUco marker cards *(or display card images from `assets/markers/cards/` on a phone screen)*

### Software
- **Python**: Verified on `Python 3.14.6` (compatible with Python `3.10+`)
- **Packages** (`requirements.txt`):
  - `opencv-python>=4.7.0` *(includes `cv2.aruco`)*
  - `numpy>=1.26.0`
  - `pygame-ce>=2.5.0` *(recommended over `pygame` for Python 3.14 wheel support)*
  - `pillow>=10.0.0`
  - `pywin32` *(optional, preinstalled on Windows setups for SAPI voice narration)*

---

## Installation & Setup

Open PowerShell inside `C:\Users\Rupa\Downloads\CV_ASSIGNMENT`:

```powershell
cd C:\Users\Rupa\Downloads\CV_ASSIGNMENT
pip install -r requirements.txt
```

*(If Windows SAPI voice is needed on a clean Python install and not present, `pip install pywin32` enables offline narration; the game falls back silently to SFX-only if SAPI is unavailable.)*

---

## Preparing Printable ArUco Cards

All 8 markers, blind cards, printable sheets, and the reference key are already generated inside `assets\markers\`. To regenerate them cleanly at any time:

```powershell
python generate_markers.py
```

### Files Generated
- `assets/markers/individual/marker_0_key.png` … `marker_7_book.png` — Raw `DICT_4X4_50` PNGs with white quiet zones.
- `assets/markers/cards/card_0_relic.png` … `card_7_relic.png` — Individual blind player cards (`RELIC #0`–`#7` + `▲ TOP ▲`).
- `assets/markers/cards/printable_cards_page_1.png` & `printable_cards_page_2.png` — Ready-to-print 2×2 A4/Letter sheets.
- `assets/markers/reference_sheet.png` — **Host / Evaluator Answer Key** mapping `RELIC #0–#7` to `Key, Torch, Magnifying Glass, Crystal, Gear, Moon, Star, Book`. Keep this hidden from players during actual gameplay.

**Tip (No Printer?):** Open `assets\markers\cards\card_0_relic.png` through `card_7_relic.png` on a smartphone and hold the phone screen up to the webcam—OpenCV detects them identically to printed paper.

---

## How to Run the Game

### 1. Live Webcam Mode (Standard)
```powershell
cd C:\Users\Rupa\Downloads\CV_ASSIGNMENT
python main.py
```

### 2. Virtual Simulator Mode (No Webcam / Quick Testing)
```powershell
cd C:\Users\Rupa\Downloads\CV_ASSIGNMENT
python main.py --simulate
```

---

## Player Controls & HUD Guide

| Control | Action |
|---|---|
| **`W A S D` / Arrow Keys** | Move / look around the panoramic chamber (plays footsteps) |
| **Click & Drag** (on scene) | Pan the camera freely in any direction |
| **`<` / `>` Edge Arrows** | Quick-look left or right across the chamber |
| **Left Click** (on scene) | Inspect object under cursor (cursor shifts to a magnifying lens over interactive items) |
| **`H` Key** or **`HIDE UI`** | Toggle bottom Clue Drawer & Scanner Dock to view the full room unobstructed |
| **`SPACE`** (Story Screen) | Skip typewriter animation / advance to next scene |
| **`ESC`** | Close Journal overlay or return to Chamber Selection |
| **`JOURNAL (X/8)`** | View discovered relic identities (`???` until solved) |
| **`CHAMBERS`** | Switch between unlocked rooms and difficulty tiers |
| **`SFX: ON/OFF`** | Toggle ambient room soundscapes and Foley sound effects |
| **`VOICE: ON/OFF`** | Toggle Windows SAPI voice narration |

---

## Game Structure: 3 Rooms, 3 Difficulties, 18 Puzzles

| Room | Basic (Single) | Intermediate (Orientation / Combo) | Hard (Sequence / Multi-Step) |
|---|---|---|---|
| **1. Haunted Mansion** | `1.1` The Painting That Watches (`1`)<br>`1.2` The Locked Cupboard (`0`) | `1.3` The Grandfather Clock (`6 @ 0°`)<br>`1.4` The Secret Passage (`7 + 4`) | `1.5` The Three Stars (`1 → 5 → 6`)<br>`1.6` The Final Door (`0+3`, then `5 @ 180°`) |
| **2. Ancient Tomb** | `2.1` The Forgotten Inscription (`2`)<br>`2.2` The Sealed Stone Chest (`5`) | `2.3` The Rotating Guardian (`4 @ 90°`)<br>`2.4` The Sacred Altar (`1 + 3`) | `2.5` The Guardian's Sequence (`7 → 2 → 0 → 3`)<br>`2.6` The Artifact Chamber (`6 @ 270°`, then `3+5`) |
| **3. Secret Laboratory** | `3.1` The Access Terminal (`7`)<br>`3.2` The Power Generator (`4`) | `3.3` The Security Protocol (`0 → 2 → 4`)<br>`3.4` The Power Circuit (`3 + 6`) | `3.5` The Security Override (`2+7`, then `0 @ 90°`)<br>`3.6` The Emergency Shutdown (**60s**: `4→5→1`, then `0+3`) |

---

## Project Architecture

```text
CV_ASSIGNMENT/
├── main.py                      # Entry point (--simulate supported)
├── generate_markers.py          # Marker, blind card, and reference sheet generator
├── requirements.txt             # Python dependencies
├── README.md                    # Setup, controls, and run instructions
├── TESTING.md                   # Automated & manual webcam test checklist
├── PROJECT_REPORT.md            # Complete technical report & problems solved
├── config/
│   ├── markers.json             # 8 marker definitions, DICT_4X4_50, CV timings
│   ├── story.json               # Main intro, room intros, transitions, final epilogue
│   └── rooms/                   # haunted_mansion.json, ancient_tomb.json, secret_lab.json
├── assets/
│   ├── markers/                 # Individual PNGs, blind player cards, 2x2 sheets, reference_sheet.png
│   └── rooms/                   # 9 bespoke photorealistic 16:9 room scenes
├── src/
│   ├── cv/                      # webcam.py, aruco_tools.py, orientation.py, marker_events.py
│   ├── engine/                  # puzzle_engine.py, game_state.py, story_manager.py, inventory_score.py
│   ├── data/                    # config_loader.py
│   └── ui/                      # app.py, theme.py, audio.py
└── tests/                       # 14 automated unit & headless UI smoke tests
```

---

## Running Automated Tests

Run the entire test suite from `C:\Users\Rupa\Downloads\CV_ASSIGNMENT`:

```powershell
python -m unittest discover -s tests -v
```

For manual webcam lighting, rotation, and physical-card checks, see [TESTING.md](TESTING.md). For architecture details and engineering challenges resolved, see [PROJECT_REPORT.md](PROJECT_REPORT.md).
