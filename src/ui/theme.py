"""Photorealistic room scene loader, glassmorphism panels, particle atmosphere, and hotspot reticles."""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pygame


Color = Tuple[int, int, int]

BG_DARK: Color = (10, 12, 18)
PANEL_BG: Color = (16, 20, 30)
PANEL_ALT: Color = (26, 32, 46)
BORDER_SUBTLE: Color = (78, 86, 108)
TEXT_PRIMARY: Color = (242, 240, 234)
TEXT_MUTED: Color = (180, 184, 196)
GOLD: Color = (232, 184, 92)
EMERALD: Color = (74, 214, 148)
CYAN: Color = (88, 212, 242)
CRIMSON: Color = (238, 88, 96)
AMBER: Color = (245, 174, 68)


class DustMoteField:
    """Subtle drifting dust/ember particles for living room atmosphere."""

    def __init__(self, count: int = 38, width: int = 1280, height: int = 780) -> None:
        rng = random.Random(42)
        self.width = width
        self.height = height
        self.motes = [
            [
                rng.uniform(0, width),
                rng.uniform(40, height - 40),
                rng.uniform(-10.0, 10.0),
                rng.uniform(-14.0, -4.0),
                rng.uniform(1.2, 2.8),
                rng.randint(45, 125),
            ]
            for _ in range(count)
        ]

    def update_and_draw(self, surface: pygame.Surface, dt: float, color: Color) -> None:
        for m in self.motes:
            m[0] = (m[0] + m[2] * dt) % self.width
            m[1] += m[3] * dt
            if m[1] < 40:
                m[1] = self.height - 40
            alpha_surf = pygame.Surface((8, 8), pygame.SRCALPHA)
            pygame.draw.circle(alpha_surf, (*color, int(m[5])), (4, 4), int(m[4]))
            surface.blit(alpha_surf, (int(m[0]) - 4, int(m[1]) - 4))


class RoomArtworkCache:
    """Loads, cover-scales, and caches photorealistic room scene images."""

    def __init__(self, assets_rooms_dir: Path) -> None:
        self.rooms_dir = assets_rooms_dir
        self._cache: Dict[Tuple[str, int, int], pygame.Surface] = {}
        self._vignette_cache: Dict[Tuple[int, int], pygame.Surface] = {}

    def get_scene_surface(self, filename: str, width: int, height: int) -> Optional[pygame.Surface]:
        key = (filename, width, height)
        if key in self._cache:
            return self._cache[key]

        path = self.rooms_dir / filename
        if not path.exists():
            return None

        raw = pygame.image.load(str(path)).convert()
        rw, rh = raw.get_size()
        scale = max(width / rw, height / rh)
        sw, sh = int(round(rw * scale)), int(round(rh * scale))
        scaled = pygame.transform.smoothscale(raw, (sw, sh))
        crop_x = max(0, (sw - width) // 2)
        crop_y = max(0, (sh - height) // 2)
        cropped = scaled.subsurface(pygame.Rect(crop_x, crop_y, width, height)).copy()
        self._cache[key] = cropped
        return cropped

    def get_vignette(self, width: int, height: int) -> pygame.Surface:
        key = (width, height)
        if key in self._vignette_cache:
            return self._vignette_cache[key]

        vig = pygame.Surface((width, height), pygame.SRCALPHA)
        # Subtle top and bottom cinematic darkening so HUD text stays legible
        for y in range(72):
            alpha = int(175 * (1.0 - y / 72.0))
            pygame.draw.line(vig, (8, 10, 16, alpha), (0, y), (width, y))
        bottom_band = 270
        for i in range(bottom_band):
            y = height - bottom_band + i
            alpha = int(195 * (i / bottom_band) ** 1.4)
            pygame.draw.line(vig, (8, 10, 16, alpha), (0, y), (width, y))
        self._vignette_cache[key] = vig
        return vig


def draw_glass_panel(
    surface: pygame.Surface,
    rect: pygame.Rect,
    border_color: Color = BORDER_SUBTLE,
    alpha: int = 205,
    radius: int = 12,
    border_width: int = 1,
    fill_color: Color = (12, 15, 24),
) -> None:
    """Draw a translucent dark-glass HUD panel that preserves room immersion."""
    panel = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    pygame.draw.rect(panel, (*fill_color, alpha), (0, 0, rect.width, rect.height), border_radius=radius)
    surface.blit(panel, rect.topleft)
    pygame.draw.rect(surface, border_color, rect, width=border_width, border_radius=radius)


def draw_flashlight_glow(
    surface: pygame.Surface,
    pos: Tuple[int, int],
    room_id: str,
) -> None:
    """Render a subtle soft inspection lantern glow around the mouse cursor."""
    if room_id == "secret_lab":
        col = (140, 220, 255, 20)
    elif room_id == "ancient_tomb":
        col = (110, 235, 225, 24)
    else:
        col = (255, 205, 130, 26)
    glow = pygame.Surface((260, 260), pygame.SRCALPHA)
    pygame.draw.circle(glow, (col[0], col[1], col[2], col[3] // 2), (130, 130), 125)
    pygame.draw.circle(glow, col, (130, 130), 75)
    surface.blit(glow, (pos[0] - 130, pos[1] - 130))


def draw_explore_cursor(
    surface: pygame.Surface,
    pos: Tuple[int, int],
    is_inspectable: bool,
    accent: Color,
) -> None:
    """Render a subtle clean exploration cursor (shifts to inspect lens over objects, zero spoilers)."""
    mx, my = pos
    if is_inspectable:
        # Clean magnifying-lens cursor when pointing at an inspectable object
        pygame.draw.circle(surface, accent, (mx, my), 13, 2)
        pygame.draw.circle(surface, (255, 255, 255), (mx, my), 3)
        pygame.draw.line(surface, accent, (mx + 9, my + 9), (mx + 18, my + 18), 3)
    else:
        # Subtle minimal exploration ring
        pygame.draw.circle(surface, (215, 220, 230), (mx, my), 6, 1)
        pygame.draw.circle(surface, (215, 220, 230), (mx, my), 2)


def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> List[str]:
    """Wrap text preserving explicit newline breaks."""
    lines: List[str] = []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            lines.append("")
            continue
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip() if current else word
            if font.size(candidate)[0] <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines


def draw_wrapped_text(
    surface: pygame.Surface,
    text: str,
    font: pygame.font.Font,
    color: Color,
    rect: pygame.Rect,
    line_spacing: int = 4,
) -> int:
    """Draw word-wrapped text inside rect and return bottom y coordinate."""
    y = rect.y
    line_h = font.get_linesize() + line_spacing
    for line in wrap_text(text, font, rect.width):
        if y + line_h > rect.bottom:
            break
        if line:
            surf = font.render(line, True, color)
            surface.blit(surf, (rect.x, y))
        y += line_h
    return y


def draw_room_backdrop(
    surface: pygame.Surface,
    rect: pygame.Rect,
    room_id: str,
    elapsed_sec: float,
    artwork: Optional[RoomArtworkCache] = None,
    scene_image: Optional[str] = None,
) -> None:
    """Render photorealistic room scene (with fallback procedural tint if missing)."""
    filename = scene_image or f"{room_id}_basic.jpg"
    if artwork is not None:
        img = artwork.get_scene_surface(filename, rect.width, rect.height)
        if img is not None:
            surface.blit(img, rect.topleft)
            return

    colors = {
        "haunted_mansion": (26, 20, 34),
        "ancient_tomb": (34, 27, 20),
        "secret_lab": (14, 24, 36),
    }
    pygame.draw.rect(surface, colors.get(room_id, BG_DARK), rect)
