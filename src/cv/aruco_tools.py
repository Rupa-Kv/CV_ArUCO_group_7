"""ArUco marker generation, blind printable card creation, and marker detection."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


DICT_MAP = {
    "DICT_4X4_50": cv2.aruco.DICT_4X4_50,
    "DICT_4X4_100": cv2.aruco.DICT_4X4_100,
    "DICT_5X5_50": cv2.aruco.DICT_5X5_50,
    "DICT_6X6_50": cv2.aruco.DICT_6X6_50,
}


@dataclass(frozen=True)
class DetectedMarker:
    """Single detected ArUco marker in image coordinates."""

    marker_id: int
    corners: np.ndarray  # shape (4, 2): [TL, TR, BR, BL]
    center: Tuple[float, float]


def load_markers_config(config_path: Path) -> Dict:
    """Load marker configuration JSON from disk."""
    with open(config_path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def get_aruco_dictionary(dict_name: str = "DICT_4X4_50"):
    """Return an OpenCV predefined ArUco dictionary."""
    if dict_name not in DICT_MAP:
        raise ValueError(f"Unsupported ArUco dictionary: {dict_name}")
    return cv2.aruco.getPredefinedDictionary(DICT_MAP[dict_name])


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    """Load a clean TrueType font with safe fallback to Pillow's default font."""
    candidates = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf", "calibrib.ttf"]
        if bold
        else ["arial.ttf", "DejaVuSans.ttf", "calibri.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def generate_marker_image(
    marker_id: int,
    size_px: int = 400,
    quiet_zone_px: int = 40,
    dict_name: str = "DICT_4X4_50",
) -> np.ndarray:
    """Generate a grayscale ArUco marker image with a white quiet-zone border."""
    dictionary = get_aruco_dictionary(dict_name)
    raw = cv2.aruco.generateImageMarker(dictionary, int(marker_id), int(size_px), borderBits=1)
    if quiet_zone_px > 0:
        canvas = np.full(
            (size_px + 2 * quiet_zone_px, size_px + 2 * quiet_zone_px),
            255,
            dtype=np.uint8,
        )
        canvas[quiet_zone_px : quiet_zone_px + size_px, quiet_zone_px : quiet_zone_px + size_px] = raw
        return canvas
    return raw


def render_blind_player_card(
    marker_id: int,
    card_label: str,
    dict_name: str = "DICT_4X4_50",
    card_size: Tuple[int, int] = (640, 820),
    marker_size_px: int = 420,
) -> Image.Image:
    """Render a spoiler-free printable player card with TOP arrow and neutral relic label."""
    width, height = card_size
    card = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(card)

    # Outer cut guide and inner decorative border
    draw.rectangle([(12, 12), (width - 13, height - 13)], outline=(140, 140, 140), width=2)
    draw.rectangle([(28, 28), (width - 29, height - 29)], outline=(30, 35, 45), width=4)

    font_top = _load_font(34, bold=True)
    font_title = _load_font(44, bold=True)
    font_sub = _load_font(22, bold=False)

    # TOP orientation cue (critical for rotation puzzles without spoiling meaning)
    top_text = "▲   TOP   ▲"
    bbox = draw.textbbox((0, 0), top_text, font=font_top)
    tw = bbox[2] - bbox[0]
    draw.text(((width - tw) // 2, 52), top_text, fill=(25, 30, 40), font=font_top)

    # ArUco pattern with generous white quiet zone
    marker_np = generate_marker_image(
        marker_id=marker_id,
        size_px=marker_size_px,
        quiet_zone_px=36,
        dict_name=dict_name,
    )
    marker_pil = Image.fromarray(marker_np).convert("RGB")
    mx = (width - marker_pil.width) // 2
    my = 128
    card.paste(marker_pil, (mx, my))

    # Neutral card identifier (no spoiler object names)
    label_bbox = draw.textbbox((0, 0), card_label, font=font_title)
    lw = label_bbox[2] - label_bbox[0]
    draw.text(((width - lw) // 2, 650), card_label, fill=(20, 24, 32), font=font_title)

    subtitle = "THE MERIDIAN ARCHIVE  •  SCAN FACE CAMERA"
    sub_bbox = draw.textbbox((0, 0), subtitle, font=font_sub)
    sw = sub_bbox[2] - sub_bbox[0]
    draw.text(((width - sw) // 2, 718), subtitle, fill=(95, 102, 115), font=font_sub)

    return card


def render_printable_sheets(
    cards: List[Image.Image],
    output_dir: Path,
    cards_per_page: int = 4,
) -> List[Path]:
    """Arrange blind player cards in a 2x2 grid per printable page."""
    output_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: List[Path] = []
    margin = 70
    gap = 60

    for page_idx in range(0, len(cards), cards_per_page):
        chunk = cards[page_idx : page_idx + cards_per_page]
        cw, ch = chunk[0].size
        sheet_w = margin * 2 + cw * 2 + gap
        sheet_h = margin * 2 + ch * 2 + gap + 70
        sheet = Image.new("RGB", (sheet_w, sheet_h), (255, 255, 255))
        draw = ImageDraw.Draw(sheet)
        header_font = _load_font(28, bold=True)
        page_num = (page_idx // cards_per_page) + 1
        draw.text(
            (margin, 24),
            f"ARUCO ESCAPE — PRINTABLE PLAYER CARDS (PAGE {page_num}) — CUT ALONG OUTER GRAY LINE",
            fill=(50, 55, 65),
            font=header_font,
        )

        for slot, card in enumerate(chunk):
            row = slot // 2
            col = slot % 2
            x = margin + col * (cw + gap)
            y = margin + 55 + row * (ch + gap)
            sheet.paste(card, (x, y))

        out_path = output_dir / f"printable_cards_page_{page_num}.png"
        sheet.save(out_path)
        saved_paths.append(out_path)

    return saved_paths


def render_reference_sheet(markers_cfg: Dict, output_path: Path) -> Path:
    """Create a Host / Answer-Key reference sheet mapping IDs 0-7 to internal objects."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    dict_name = markers_cfg.get("dictionary", "DICT_4X4_50")
    markers = markers_cfg["markers"]

    sheet_w, sheet_h = 1500, 1180
    sheet = Image.new("RGB", (sheet_w, sheet_h), (248, 249, 252))
    draw = ImageDraw.Draw(sheet)

    title_font = _load_font(38, bold=True)
    warn_font = _load_font(22, bold=True)
    item_font = _load_font(26, bold=True)
    desc_font = _load_font(18, bold=False)

    draw.text((55, 36), "ARUCO ESCAPE — HOST / EVALUATOR REFERENCE SHEET", fill=(20, 25, 38), font=title_font)
    draw.text(
        (55, 88),
        "KEEP HIDDEN FROM PLAYERS DURING GAMEPLAY! (Players use blind cards RELIC #0 - RELIC #7)",
        fill=(180, 45, 45),
        font=warn_font,
    )

    cols = 2
    cell_w, cell_h = 680, 230
    start_x, start_y = 55, 145
    gap_x, gap_y = 30, 22

    sorted_ids = sorted(markers.keys(), key=lambda x: int(x))
    for idx, str_id in enumerate(sorted_ids):
        mid = int(str_id)
        meta = markers[str_id]
        r = idx // cols
        c = idx % cols
        x = start_x + c * (cell_w + gap_x)
        y = start_y + r * (cell_h + gap_y)

        draw.rounded_rectangle([(x, y), (x + cell_w, y + cell_h)], radius=14, fill=(255, 255, 255), outline=(200, 206, 218), width=2)
        thumb_np = generate_marker_image(mid, size_px=155, quiet_zone_px=14, dict_name=dict_name)
        thumb = Image.fromarray(thumb_np).convert("RGB")
        sheet.paste(thumb, (x + 20, y + (cell_h - thumb.height) // 2))

        tx = x + 225
        draw.text((tx, y + 24), f"ID {mid}  |  {meta['card_label']}  ->  {meta['name'].upper()}", fill=(20, 26, 40), font=item_font)
        draw.text((tx, y + 68), f"Archetype: {meta['archetype']}", fill=(50, 95, 165), font=desc_font)

        # Simple word wrap for description
        words = meta["description"].split()
        lines: List[str] = []
        current = ""
        for w in words:
            candidate = f"{current} {w}".strip()
            if len(candidate) <= 44:
                current = candidate
            else:
                lines.append(current)
                current = w
        if current:
            lines.append(current)
        for li, line in enumerate(lines[:3]):
            draw.text((tx, y + 108 + li * 26), line, fill=(75, 82, 95), font=desc_font)

    sheet.save(output_path)
    return output_path


def generate_all_marker_assets(project_root: Path) -> Dict[str, List[Path]]:
    """Generate individual marker images, blind player cards, printable pages, and reference sheet."""
    config_path = project_root / "config" / "markers.json"
    cfg = load_markers_config(config_path)
    dict_name = cfg.get("dictionary", "DICT_4X4_50")

    assets_dir = project_root / "assets" / "markers"
    indiv_dir = assets_dir / "individual"
    cards_dir = assets_dir / "cards"
    indiv_dir.mkdir(parents=True, exist_ok=True)
    cards_dir.mkdir(parents=True, exist_ok=True)

    individual_paths: List[Path] = []
    card_paths: List[Path] = []
    cards: List[Image.Image] = []

    for str_id in sorted(cfg["markers"].keys(), key=lambda x: int(x)):
        mid = int(str_id)
        meta = cfg["markers"][str_id]
        slug = meta["name"].lower().replace(" ", "_")

        # 1. Individual raw marker PNG (with quiet zone)
        marker_img = generate_marker_image(mid, size_px=400, quiet_zone_px=40, dict_name=dict_name)
        indiv_path = indiv_dir / f"marker_{mid}_{slug}.png"
        cv2.imwrite(str(indiv_path), marker_img)
        individual_paths.append(indiv_path)

        # 2. Blind printable player card PNG (NO object name spoiler)
        card = render_blind_player_card(mid, meta["card_label"], dict_name=dict_name)
        card_path = cards_dir / f"card_{mid}_relic.png"
        card.save(card_path)
        card_paths.append(card_path)
        cards.append(card)

    # 3. 2x2 printable pages
    sheet_paths = render_printable_sheets(cards, cards_dir)

    # 4. Host / Evaluator Reference Sheet
    ref_path = render_reference_sheet(cfg, assets_dir / "reference_sheet.png")

    return {
        "individual": individual_paths,
        "cards": card_paths,
        "sheets": sheet_paths,
        "reference": [ref_path],
    }


class ArucoMarkerDetector:
    """Real-time OpenCV ArUco marker detector using DICT_4X4_50."""

    def __init__(self, dict_name: str = "DICT_4X4_50") -> None:
        self.dict_name = dict_name
        self.dictionary = get_aruco_dictionary(dict_name)
        params = cv2.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        params.adaptiveThreshWinSizeMin = 3
        params.adaptiveThreshWinSizeMax = 23
        params.adaptiveThreshWinSizeStep = 10
        self.detector = cv2.aruco.ArucoDetector(self.dictionary, params)

    def detect(self, frame_bgr: np.ndarray) -> List[DetectedMarker]:
        """Detect ArUco markers in a BGR or grayscale frame and return sorted detections."""
        if frame_bgr is None or frame_bgr.size == 0:
            return []
        if frame_bgr.ndim == 3:
            gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        else:
            gray = frame_bgr

        corners_list, ids, _ = self.detector.detectMarkers(gray)
        if ids is None or len(ids) == 0:
            return []

        detections: List[DetectedMarker] = []
        for raw_corners, raw_id in zip(corners_list, ids.flatten()):
            pts = raw_corners.reshape(4, 2).astype(np.float32)
            cx = float(np.mean(pts[:, 0]))
            cy = float(np.mean(pts[:, 1]))
            detections.append(DetectedMarker(marker_id=int(raw_id), corners=pts, center=(cx, cy)))

        detections.sort(key=lambda d: d.marker_id)
        return detections

    @staticmethod
    def draw_detections(
        frame_bgr: np.ndarray,
        detections: Iterable[DetectedMarker],
        angles_deg: Optional[Dict[int, float]] = None,
        discovered_names: Optional[Dict[int, str]] = None,
    ) -> np.ndarray:
        """Draw bounding polygons, top-edge highlight, and spoiler-safe labels on a frame copy."""
        annotated = frame_bgr.copy()
        angles_deg = angles_deg or {}
        discovered_names = discovered_names or {}

        for det in detections:
            pts = det.corners.astype(np.int32)
            cv2.polylines(annotated, [pts], isClosed=True, color=(70, 230, 140), thickness=2)
            # Highlight top edge (TL -> TR) in amber so player sees orientation clearly
            cv2.line(annotated, tuple(pts[0]), tuple(pts[1]), (0, 200, 255), 3)
            cv2.circle(annotated, tuple(pts[0]), 5, (0, 110, 255), -1)

            label = f"RELIC #{det.marker_id}"
            if det.marker_id in discovered_names:
                label += f" ({discovered_names[det.marker_id]})"
            if det.marker_id in angles_deg:
                label += f" {angles_deg[det.marker_id]:.0f}deg"

            tx = max(8, int(pts[0][0]))
            ty = max(22, int(pts[0][1]) - 10)
            cv2.putText(
                annotated,
                label,
                (tx, ty),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (20, 240, 160),
                2,
                cv2.LINE_AA,
            )
        return annotated
