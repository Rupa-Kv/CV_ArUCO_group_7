"""Full-bleed photorealistic Pygame graphical interface for ArUco Escape."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import pygame

from src.cv.aruco_tools import ArucoMarkerDetector, DetectedMarker
from src.cv.marker_events import MarkerEventProcessor, MarkerFrameSnapshot
from src.cv.webcam import WebcamCapture
from src.data.config_loader import load_game_config
from src.engine.game_state import GameStateManager
from src.engine.story_manager import StoryManager
from src.ui.audio import AudioManager
from src.ui.theme import (
    AMBER,
    BG_DARK,
    BORDER_SUBTLE,
    CRIMSON,
    CYAN,
    EMERALD,
    GOLD,
    PANEL_ALT,
    PANEL_BG,
    TEXT_MUTED,
    TEXT_PRIMARY,
    DustMoteField,
    RoomArtworkCache,
    draw_explore_cursor,
    draw_flashlight_glow,
    draw_glass_panel,
    draw_room_backdrop,
    draw_wrapped_text,
)


class ArUcoEscapeApp:
    """Immersive story-driven escape room application powered by Pygame + OpenCV."""

    WIDTH = 1280
    HEIGHT = 780
    SCENE_W = 1920
    SCENE_H = 1040

    def __init__(self, project_root: Path, simulate_mode: bool = False) -> None:
        self.project_root = project_root
        self.config = load_game_config(project_root)
        self.gsm = GameStateManager(self.config)
        self.story = StoryManager(chars_per_sec=75.0)

        dict_name = self.config.markers.get("dictionary", "DICT_4X4_50")
        self.detector = ArucoMarkerDetector(dict_name)
        self.marker_processor = MarkerEventProcessor(
            hold_duration_sec=float(self.config.markers.get("hold_duration_sec", 0.65)),
            sequence_hold_sec=0.35,
            dropout_grace_sec=float(self.config.markers.get("dropout_grace_sec", 0.25)),
            sequence_absence_cooldown_sec=float(
                self.config.markers.get("sequence_absence_cooldown_sec", 0.70)
            ),
        )

        self.webcam = WebcamCapture(camera_index=0, width=640, height=480)
        self.simulate_mode = simulate_mode
        if not self.simulate_mode:
            if not self.webcam.start():
                self.simulate_mode = True

        # Simulator fallback controls
        self.sim_selected_ids: set[int] = set()
        self.sim_angle_deg: float = 0.0
        self.sim_pulse_newly: List[int] = []

        # UI state
        self.screen_mode: str = "menu"  # menu | story | room_select | gameplay | victory
        self.show_journal: bool = False
        self.minimal_hud: bool = False
        self.story_next_action: str = "enter_room"
        self.start_timestamp: Optional[float] = None
        self.total_elapsed_sec: float = 0.0
        self.last_eval_progress: float = 0.0
        self.last_angle_info: Optional[dict] = None
        self.last_sequence_progress: List[int] = []
        self.last_sequence_total: int = 0
        self.last_stage_label: str = ""
        self.last_tick_second: int = -1
        self.pending_transition: Optional[dict] = None

        # Panoramic camera & exploration state
        self.cam_x: float = (self.SCENE_W - self.WIDTH) / 2.0
        self.cam_y: float = (self.SCENE_H - self.HEIGHT) / 2.0
        self.cam_target: Optional[Tuple[float, float]] = None
        self._drag_active: bool = False
        self._drag_last_pos: Tuple[int, int] = (0, 0)
        self._drag_moved: float = 0.0
        self._last_footstep_at: float = 0.0
        self._hud_rects: List[pygame.Rect] = []
        self._hotspot_rects: List[Tuple[pygame.Rect, str]] = []

        pygame.mixer.pre_init(44100, -16, 2, 1024)
        pygame.init()
        self.audio = AudioManager()
        pygame.display.set_caption("ArUco Escape — The Meridian Archive")
        self.screen = pygame.display.set_mode((self.WIDTH, self.HEIGHT))
        self.clock = pygame.time.Clock()
        self.audio.set_room_ambience("haunted_mansion")
        self.audio.speak("Welcome to The Meridian Archive. Enter the archive to begin your escape.")

        self.artwork = RoomArtworkCache(project_root / "assets" / "rooms")
        self.motes = DustMoteField(count=42, width=self.WIDTH, height=self.HEIGHT)

        self.font_serif_title = pygame.font.SysFont("georgia", 34, bold=True)
        self.font_serif_h2 = pygame.font.SysFont("georgia", 21, bold=True)
        self.font_h2 = pygame.font.SysFont("segoeui", 20, bold=True)
        self.font_h3 = pygame.font.SysFont("segoeui", 16, bold=True)
        self.font_body = pygame.font.SysFont("segoeui", 14)
        self.font_small = pygame.font.SysFont("segoeui", 13)

        self._buttons: List[Tuple[pygame.Rect, callable]] = []

    def run(self) -> None:
        running = True
        prev_time = time.monotonic()

        while running:
            now = time.monotonic()
            dt = min(0.1, now - prev_time)
            prev_time = now

            if self.start_timestamp is not None and not self.gsm.game_completed:
                self.total_elapsed_sec += dt

            self.story.update(dt)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        if self.show_journal:
                            self.show_journal = False
                        elif self.screen_mode == "gameplay":
                            self.screen_mode = "room_select"
                    elif event.key == pygame.K_h and self.screen_mode == "gameplay":
                        self.minimal_hud = not self.minimal_hud
                    elif event.key == pygame.K_SPACE and self.screen_mode == "story":
                        if not self.story.is_finished():
                            self.story.skip_animation()
                        else:
                            self._advance_from_story()
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if not self._handle_click(event.pos):
                        if self.screen_mode == "gameplay" and not self.show_journal and not self._is_pos_over_hud(event.pos):
                            self._drag_active = True
                            self._drag_last_pos = event.pos
                            self._drag_moved = 0.0
                elif event.type == pygame.MOUSEMOTION:
                    if self._drag_active and self.screen_mode == "gameplay":
                        dx = event.pos[0] - self._drag_last_pos[0]
                        dy = event.pos[1] - self._drag_last_pos[1]
                        self._drag_last_pos = event.pos
                        self._drag_moved += abs(dx) + abs(dy)
                        self._pan_camera(-dx, -dy, play_step=False, now=now)
                        self.cam_target = None
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    if self._drag_active:
                        was_click = self._drag_moved < 8.0
                        self._drag_active = False
                        if was_click and self.screen_mode == "gameplay" and not self.show_journal:
                            self._handle_room_click(event.pos)

            if self.screen_mode == "gameplay" and not self.show_journal:
                self._process_keyboard_movement(dt, now)
                self._update_camera_glide(dt)

            self._buttons.clear()
            self._hud_rects.clear()
            self._hotspot_rects.clear()
            self.screen.fill(BG_DARK)

            if self.screen_mode == "menu":
                pygame.mouse.set_visible(True)
                self._render_menu(dt, now)
            elif self.screen_mode == "story":
                pygame.mouse.set_visible(True)
                self._render_story_modal(dt, now)
            elif self.screen_mode == "room_select":
                pygame.mouse.set_visible(True)
                self._render_room_select(dt, now)
            elif self.screen_mode == "gameplay":
                self._update_and_render_gameplay(dt, now)
            elif self.screen_mode == "victory":
                pygame.mouse.set_visible(True)
                self._render_victory(dt, now)

            if self.show_journal:
                pygame.mouse.set_visible(True)
                self._render_journal_overlay()

            pygame.display.flip()
            self.clock.tick(30)

        pygame.mouse.set_visible(True)
        self.webcam.stop()
        self.audio.shutdown()
        pygame.quit()

    def _register_button(
        self,
        rect: pygame.Rect,
        label: str,
        callback,
        bg_color=(26, 32, 46),
        border_color=BORDER_SUBTLE,
        text_color=TEXT_PRIMARY,
        font: Optional[pygame.font.Font] = None,
        enabled: bool = True,
        alpha: int = 220,
    ) -> None:
        hovered = enabled and rect.collidepoint(pygame.mouse.get_pos())
        fill = tuple(min(255, c + 22) for c in bg_color) if hovered else bg_color
        if not enabled:
            fill = (20, 22, 28)
            text_color = (96, 104, 118)
            border_color = (50, 54, 66)

        draw_glass_panel(self.screen, rect, border_color=border_color, alpha=alpha, radius=8, border_width=2 if hovered else 1, fill_color=fill)
        f = font or self.font_h3
        txt = f.render(label, True, text_color)
        self.screen.blit(txt, txt.get_rect(center=rect.center))
        if enabled:
            self._buttons.append((rect, callback))

    def _handle_click(self, pos: Tuple[int, int]) -> bool:
        for rect, cb in reversed(self._buttons):
            if rect.collidepoint(pos):
                self.audio.play("click")
                cb()
                return True
        return False

    def _is_pos_over_hud(self, pos: Tuple[int, int]) -> bool:
        return any(r.collidepoint(pos) for r in self._hud_rects)

    def _clamp_camera(self, cx: float, cy: float) -> Tuple[float, float]:
        max_x = float(max(0, self.SCENE_W - self.WIDTH))
        max_y = float(max(0, self.SCENE_H - self.HEIGHT))
        return max(0.0, min(max_x, cx)), max(0.0, min(max_y, cy))

    def _pan_camera(self, dx: float, dy: float, play_step: bool = False, now: float = 0.0) -> None:
        nx, ny = self._clamp_camera(self.cam_x + dx, self.cam_y + dy)
        moved = abs(nx - self.cam_x) > 0.1 or abs(ny - self.cam_y) > 0.1
        self.cam_x, self.cam_y = nx, ny
        if play_step and moved and (now - self._last_footstep_at) >= 0.40:
            self._last_footstep_at = now
            self.audio.play("footstep")

    def _process_keyboard_movement(self, dt: float, now: float) -> None:
        keys = pygame.key.get_pressed()
        vx = 0.0
        vy = 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            vx -= 1.0
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            vx += 1.0
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            vy -= 1.0
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            vy += 1.0
        if vx != 0.0 or vy != 0.0:
            speed = 460.0
            self.cam_target = None
            self._pan_camera(vx * speed * dt, vy * speed * dt, play_step=True, now=now)

    def _update_camera_glide(self, dt: float) -> None:
        if self.cam_target is None:
            return
        tx, ty = self._clamp_camera(*self.cam_target)
        alpha = min(1.0, dt * 6.5)
        self.cam_x += (tx - self.cam_x) * alpha
        self.cam_y += (ty - self.cam_y) * alpha
        if abs(tx - self.cam_x) < 1.5 and abs(ty - self.cam_y) < 1.5:
            self.cam_x, self.cam_y = tx, ty
            self.cam_target = None

    def _handle_room_click(self, pos: Tuple[int, int]) -> None:
        if self._is_pos_over_hud(pos):
            return
        for rect, pid in reversed(self._hotspot_rects):
            if rect.collidepoint(pos):
                self._activate_puzzle_ui(pid, narrate=True)
                # Gently frame the discovered object above the bottom clue drawer
                for p in self.gsm.get_current_puzzles():
                    if p["puzzle_id"] == pid:
                        hx, hy, hw, hh = p["hotspot"]
                        cx, cy = p.get("hotspot_center", [hx + hw / 2, hy + hh / 2])
                        self.cam_target = (cx * self.SCENE_W - self.WIDTH * 0.5, cy * self.SCENE_H - self.HEIGHT * 0.36)
                        break
                return
        self.audio.play("search_miss")
        if self.gsm.active_session is None:
            self.story.set_feedback("Nothing unusual there—keep moving (WASD / Drag) and clicking to search.", "info")

    # ------------------------------------------------------------------
    # Story & Navigation Actions
    # ------------------------------------------------------------------

    def _start_new_adventure(self) -> None:
        self.start_timestamp = time.monotonic()
        self.total_elapsed_sec = 0.0
        self.gsm.select_room_and_difficulty("haunted_mansion", "basic")
        self._show_story(
            title=self.config.story["title"],
            paragraphs=self.config.story["main_intro"],
            next_action="room_intro_haunted_mansion",
        )

    def _show_story(self, title: str, paragraphs: List[str], next_action: str) -> None:
        self.story.set_passage(title, paragraphs)
        self.story_next_action = next_action
        self.screen_mode = "story"
        self.audio.speak(" ".join(paragraphs))

    def _advance_from_story(self) -> None:
        self.audio.stop_speaking()
        act = self.story_next_action
        if act.startswith("room_intro_"):
            rid = act.replace("room_intro_", "")
            room_story = self.config.story["rooms"][rid]
            self.gsm.select_room_and_difficulty(rid, "basic")
            self._enter_room_gameplay(rid, "basic", show_intro_banner=False)
            self.story.set_feedback(room_story["intro"][1], "info")
        elif act == "enter_current_gameplay":
            self.audio.set_room_ambience(self.gsm.current_room_id)
            self.screen_mode = "gameplay"
        elif act.startswith("unlock_next_diff_"):
            diff = act.replace("unlock_next_diff_", "")
            self._enter_room_gameplay(self.gsm.current_room_id, diff, show_intro_banner=False)
        elif act.startswith("unlock_next_room_"):
            rid = act.replace("unlock_next_room_", "")
            room_story = self.config.story["rooms"][rid]
            self.audio.set_room_ambience(rid)
            self._show_story(
                title=self.config.rooms[rid]["act_title"],
                paragraphs=room_story["intro"],
                next_action=f"room_intro_{rid}",
            )
        elif act == "show_victory":
            self.audio.play("victory")
            epilogue = " ".join(self.config.story["final_reveal"]["epilogue"])
            self.audio.speak(f"{self.config.story['final_reveal']['headline']}. {epilogue}")
            self.screen_mode = "victory"
        else:
            self.screen_mode = "gameplay"

    def _enter_room_gameplay(self, room_id: str, difficulty: str, show_intro_banner: bool = True) -> None:
        if not self.gsm.select_room_and_difficulty(room_id, difficulty):
            return
        self.audio.set_room_ambience(room_id)
        self.marker_processor.reset()
        self.last_eval_progress = 0.0
        self.last_angle_info = None
        self.last_sequence_progress = []
        self.last_sequence_total = 0
        self.last_stage_label = ""
        self.pending_transition = None

        # Start centered in the panoramic room with NO pre-selected puzzle so player searches & clicks
        self.cam_x = (self.SCENE_W - self.WIDTH) / 2.0
        self.cam_y = (self.SCENE_H - self.HEIGHT) / 2.0
        self.cam_target = None
        self.gsm.active_session = None
        self.story.set_feedback(
            "Move around (WASD / Arrows / Click-Drag) and click objects in the room to uncover clues.",
            "info",
        )

        if show_intro_banner:
            room_story = self.config.story["rooms"][room_id]
            self._show_story(
                title=self.config.rooms[room_id]["act_title"],
                paragraphs=room_story["intro"],
                next_action="enter_current_gameplay",
            )
        else:
            self.screen_mode = "gameplay"

    def _activate_puzzle_ui(self, puzzle_id: str, narrate: bool = True) -> None:
        session = self.gsm.activate_puzzle(puzzle_id)
        self.marker_processor.reset()
        self.sim_selected_ids.clear()
        self.last_eval_progress = 0.0
        self.last_angle_info = None
        self.last_sequence_progress = []
        step = self.gsm.puzzle_engine.get_current_step(session)
        self.last_sequence_total = len(step["required_markers"]) if step["interaction_type"] == "sequence" else 0
        self.last_stage_label = step.get("label", "")
        self.last_tick_second = -1
        if session.solved:
            self.story.set_feedback(session.puzzle_def["success_message"], "success")
        else:
            p = session.puzzle_def
            self.story.set_feedback(f"Inspecting {p['object_name']}. Present relic card(s) to the scanner.", "info")
            if narrate:
                self.audio.play("inspect")
                self.audio.speak(f"{p['name']}. {p['clue']}")

    def _get_room_accent(self, room_id: str) -> Tuple[int, int, int]:
        if room_id == "ancient_tomb":
            return CYAN
        if room_id == "secret_lab":
            return (100, 200, 255)
        return GOLD

    # ------------------------------------------------------------------
    # Menu, Story, Room Select, Victory, Journal
    # ------------------------------------------------------------------

    def _render_menu(self, dt: float, now: float) -> None:
        self._render_ambient_scene("haunted_mansion", "haunted_mansion_basic.jpg", dt, now)
        card = pygame.Rect(210, 125, 860, 515)
        draw_glass_panel(self.screen, card, border_color=GOLD, alpha=215, radius=16, border_width=2)

        t = self.font_serif_title.render("THE MERIDIAN ARCHIVE", True, GOLD)
        self.screen.blit(t, t.get_rect(center=(self.WIDTH // 2, 188)))
        sub = self.font_h2.render("ArUco Escape  •  A Story-Driven Computer Vision Escape Room", True, TEXT_PRIMARY)
        self.screen.blit(sub, sub.get_rect(center=(self.WIDTH // 2, 236)))

        pygame.draw.line(self.screen, BORDER_SUBTLE, (290, 268), (990, 268), 1)

        info = (
            "Step inside Blackwood Manor, descend into the Sunken Sanctuary, and stabilize the Secret Laboratory.\n"
            "Click real objects inside each chamber and present, combine, rotate, or sequence physical RELIC #0–#7 cards.\n"
            "Card meanings stay hidden until you deduce and prove them—every discovery unlocks inside your Journal."
        )
        draw_wrapped_text(self.screen, info, self.font_body, TEXT_MUTED, pygame.Rect(275, 290, 730, 110), line_spacing=7)

        cam_status = (
            "Scanner Mode: SIMULATOR FALLBACK (No webcam detected or --simulate active)"
            if self.simulate_mode
            else "Scanner Mode: LIVE WEBCAM READY (DICT_4X4_50)"
        )
        cam_col = AMBER if self.simulate_mode else EMERALD
        cs = self.font_h3.render(cam_status, True, cam_col)
        self.screen.blit(cs, cs.get_rect(center=(self.WIDTH // 2, 422)))

        self._register_button(
            pygame.Rect(405, 468, 225, 50),
            "ENTER THE ARCHIVE",
            self._start_new_adventure,
            bg_color=(36, 86, 62),
            border_color=EMERALD,
        )
        self._register_button(
            pygame.Rect(650, 468, 225, 50),
            "CHAMBER SELECT",
            lambda: setattr(self, "screen_mode", "room_select"),
            bg_color=(32, 52, 86),
            border_color=CYAN,
        )

        sim_label = "SWITCH TO LIVE WEBCAM" if self.simulate_mode else "SWITCH TO VIRTUAL SIMULATOR"
        self._register_button(
            pygame.Rect(485, 542, 310, 38),
            sim_label,
            self._toggle_simulator_mode,
            font=self.font_small,
        )

    def _toggle_simulator_mode(self) -> None:
        if self.simulate_mode:
            if self.webcam.start():
                self.simulate_mode = False
        else:
            self.webcam.stop()
            self.simulate_mode = True

    def _render_story_modal(self, dt: float, now: float) -> None:
        rid = self.gsm.current_room_id
        self._render_ambient_scene(rid, f"{rid}_basic.jpg", dt, now)
        box = pygame.Rect(150, 95, 980, 575)
        draw_glass_panel(self.screen, box, border_color=self._get_room_accent(rid), alpha=222, radius=16, border_width=2)

        title = self.font_serif_title.render(self.story.passage_title, True, GOLD)
        self.screen.blit(title, (box.x + 42, box.y + 34))
        pygame.draw.line(self.screen, BORDER_SUBTLE, (box.x + 42, box.y + 86), (box.right - 42, box.y + 86), 1)

        draw_wrapped_text(
            self.screen,
            self.story.get_visible_text(),
            self.font_h2,
            TEXT_PRIMARY,
            pygame.Rect(box.x + 44, box.y + 110, box.width - 88, 370),
            line_spacing=10,
        )

        if not self.story.is_finished():
            self._register_button(
                pygame.Rect(box.right - 235, box.bottom - 74, 192, 44),
                "SKIP TEXT [SPACE]",
                self.story.skip_animation,
            )
        else:
            self._register_button(
                pygame.Rect(box.right - 245, box.bottom - 74, 202, 44),
                "CONTINUE ->",
                self._advance_from_story,
                bg_color=(36, 86, 62),
                border_color=EMERALD,
            )

    def _render_room_select(self, dt: float, now: float) -> None:
        self._render_ambient_scene(self.gsm.current_room_id, f"{self.gsm.current_room_id}_basic.jpg", dt, now)
        self._render_top_hud(title_override="CHAMBER & DIFFICULTY SELECTION", show_diff_pills=False)

        y_start = 84
        card_w = 388
        gap = 26
        start_x = 32

        for idx, rid in enumerate(self.config.room_order):
            room = self.config.rooms[rid]
            unlocked = self.gsm.is_room_unlocked(rid)
            solved_n, total_n = self.gsm.get_room_solved_count(rid)
            x = start_x + idx * (card_w + gap)
            panel = pygame.Rect(x, y_start, card_w, 660)
            draw_glass_panel(
                self.screen,
                panel,
                border_color=self._get_room_accent(rid) if unlocked else BORDER_SUBTLE,
                alpha=215,
                radius=14,
                border_width=2,
            )

            thumb_rect = pygame.Rect(x + 14, y_start + 14, card_w - 28, 195)
            draw_room_backdrop(self.screen, thumb_rect, rid, now, artwork=self.artwork, scene_image=f"{rid}_basic.jpg")
            pygame.draw.rect(self.screen, BORDER_SUBTLE, thumb_rect, width=1, border_radius=8)

            self.screen.blit(self.font_serif_h2.render(room["name"], True, GOLD if unlocked else TEXT_MUTED), (x + 18, y_start + 224))
            self.screen.blit(
                self.font_body.render(f"{room['act_title']}  •  {solved_n}/{total_n} Solved", True, TEXT_PRIMARY if unlocked else TEXT_MUTED),
                (x + 18, y_start + 256),
            )

            status_lbl = "CHAMBER UNLOCKED" if unlocked else "LOCKED — Complete previous chamber"
            self.screen.blit(self.font_small.render(status_lbl, True, EMERALD if unlocked else CRIMSON), (x + 18, y_start + 284))

            for d_idx, diff in enumerate(self.config.difficulty_order):
                d_unlocked = self.gsm.is_difficulty_unlocked(rid, diff)
                d_done = self.gsm.is_difficulty_completed(rid, diff)
                puzzles = room["difficulties"][diff]
                d_solved = sum(1 for p in puzzles if p["puzzle_id"] in self.gsm.inventory.solved_puzzles)
                btn_y = y_start + 326 + d_idx * 102
                btn_rect = pygame.Rect(x + 20, btn_y, card_w - 40, 82)

                lbl = f"{diff.upper()}  ({d_solved}/2)"
                if d_done:
                    lbl += "  ✓"
                elif not d_unlocked:
                    lbl += "  [LOCKED]"

                self._register_button(
                    btn_rect,
                    lbl,
                    lambda r=rid, d=diff: self._enter_room_gameplay(r, d, show_intro_banner=(d == "basic" and d_solved == 0)),
                    bg_color=(32, 68, 52) if d_done else (26, 36, 54),
                    border_color=EMERALD if d_done else (CYAN if d_unlocked else BORDER_SUBTLE),
                    enabled=d_unlocked,
                )

    def _render_victory(self, dt: float, now: float) -> None:
        self._render_ambient_scene("secret_lab", "secret_lab_hard.jpg", dt, now)
        box = pygame.Rect(160, 75, 960, 630)
        draw_glass_panel(self.screen, box, border_color=EMERALD, alpha=224, radius=16, border_width=2)

        h = self.font_serif_title.render(self.config.story["final_reveal"]["headline"], True, EMERALD)
        self.screen.blit(h, h.get_rect(center=(self.WIDTH // 2, 134)))

        epilogue = "\n\n".join(self.config.story["final_reveal"]["epilogue"])
        draw_wrapped_text(self.screen, epilogue, self.font_body, TEXT_PRIMARY, pygame.Rect(210, 182, 860, 195), line_spacing=7)

        stats_rect = pygame.Rect(240, 392, 800, 190)
        draw_glass_panel(self.screen, stats_rect, border_color=GOLD, alpha=210, radius=12, border_width=2)

        mins = int(self.total_elapsed_sec) // 60
        secs = int(self.total_elapsed_sec) % 60
        lines = [
            f"Final Score: {self.gsm.inventory.score} PTS",
            f"Rank Earned: {self.gsm.inventory.get_rank()}",
            f"Puzzles Solved: {len(self.gsm.inventory.solved_puzzles)} / 18   |   Relics Discovered: {len(self.gsm.inventory.get_discovered_name_map())} / 8",
            f"Wrong Attempts: {self.gsm.inventory.wrong_attempts}   |   Hints Used: {self.gsm.inventory.hints_used}   |   Time: {mins:02d}:{secs:02d}",
        ]
        for i, line in enumerate(lines):
            col = GOLD if i < 2 else TEXT_PRIMARY
            surf = (self.font_h2 if i < 2 else self.font_body).render(line, True, col)
            self.screen.blit(surf, surf.get_rect(center=(self.WIDTH // 2, 428 + i * 38)))

        self._register_button(pygame.Rect(420, 616, 200, 46), "CHAMBER SELECT", lambda: setattr(self, "screen_mode", "room_select"))
        self._register_button(
            pygame.Rect(660, 616, 200, 46),
            "MAIN MENU",
            lambda: setattr(self, "screen_mode", "menu"),
            bg_color=(36, 86, 62),
            border_color=EMERALD,
        )

    def _render_journal_overlay(self) -> None:
        dim = pygame.Surface((self.WIDTH, self.HEIGHT), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 185))
        self.screen.blit(dim, (0, 0))

        modal = pygame.Rect(140, 72, 1000, 636)
        draw_glass_panel(self.screen, modal, border_color=GOLD, alpha=238, radius=16, border_width=2)

        self.screen.blit(self.font_serif_h2.render("DISCOVERY JOURNAL — RELIC CODEX", True, GOLD), (modal.x + 28, modal.y + 22))
        self.screen.blit(
            self.font_small.render(
                "Relic identities stay hidden until you solve puzzles using them. Match RELIC #0–#7 to your physical cards.",
                True,
                TEXT_MUTED,
            ),
            (modal.x + 28, modal.y + 52),
        )
        self._register_button(pygame.Rect(modal.right - 130, modal.y + 20, 104, 34), "CLOSE", lambda: setattr(self, "show_journal", False))

        cols = 2
        cw, ch = 460, 114
        for idx in range(8):
            entry = self.gsm.inventory.relics[idx]
            r = idx // cols
            c = idx % cols
            x = modal.x + 28 + c * (cw + 24)
            y = modal.y + 92 + r * (ch + 14)
            card = pygame.Rect(x, y, cw, ch)
            draw_glass_panel(self.screen, card, border_color=EMERALD if entry.discovered else BORDER_SUBTLE, alpha=220, radius=10, border_width=1)

            if entry.discovered:
                self.screen.blit(self.font_h3.render(f"{entry.card_label}  ->  {entry.true_name.upper()}", True, EMERALD), (x + 16, y + 12))
                self.screen.blit(
                    self.font_small.render(f"Archetype: {entry.archetype}  •  {entry.discovered_in}", True, GOLD),
                    (x + 16, y + 38),
                )
                draw_wrapped_text(self.screen, entry.description, self.font_small, TEXT_PRIMARY, pygame.Rect(x + 16, y + 60, cw - 32, 46))
            else:
                self.screen.blit(self.font_h3.render(f"{entry.card_label}  ->  ??? (UNDISCOVERED)", True, TEXT_MUTED), (x + 16, y + 18))
                draw_wrapped_text(
                    self.screen,
                    "Meaning hidden. Deduce from clues and test before the scanner.",
                    self.font_small,
                    (132, 140, 156),
                    pygame.Rect(x + 16, y + 50, cw - 32, 48),
                )

    # ------------------------------------------------------------------
    # Full-Bleed Gameplay Screen & Diegetic Hotspots
    # ------------------------------------------------------------------

    def _render_top_hud(self, title_override: Optional[str] = None, show_diff_pills: bool = True) -> None:
        hud = pygame.Rect(14, 10, self.WIDTH - 28, 46)
        self._hud_rects.append(hud)
        draw_glass_panel(self.screen, hud, border_color=BORDER_SUBTLE, alpha=205, radius=10, border_width=1)

        if title_override:
            self.screen.blit(self.font_serif_h2.render(title_override, True, GOLD), (28, 20))
        else:
            room = self.config.rooms[self.gsm.current_room_id]
            self.screen.blit(self.font_serif_h2.render(room["name"], True, GOLD), (28, 20))

        if show_diff_pills:
            px = 216
            for diff in self.config.difficulty_order:
                unlocked = self.gsm.is_difficulty_unlocked(self.gsm.current_room_id, diff)
                active = diff == self.gsm.current_difficulty
                done = self.gsm.is_difficulty_completed(self.gsm.current_room_id, diff)
                lbl = diff[:5].upper() + (" ✓" if done else "")
                self._register_button(
                    pygame.Rect(px, 16, 82, 32),
                    lbl,
                    lambda d=diff: self._enter_room_gameplay(self.gsm.current_room_id, d, show_intro_banner=False),
                    bg_color=(42, 76, 62) if active else PANEL_ALT,
                    border_color=GOLD if active else (EMERALD if done else BORDER_SUBTLE),
                    font=self.font_small,
                    enabled=unlocked,
                )
                px += 88

        stats = f"{self.gsm.inventory.score} PTS  |  {len(self.gsm.inventory.solved_puzzles)}/18  |  Err: {self.gsm.inventory.wrong_attempts}"
        st = self.font_small.render(stats, True, TEXT_PRIMARY)
        self.screen.blit(st, (496, 24))

        self._register_button(
            pygame.Rect(718, 16, 108, 32),
            f"JOURNAL ({len(self.gsm.inventory.get_discovered_name_map())}/8)",
            lambda: setattr(self, "show_journal", not self.show_journal),
            border_color=GOLD,
            font=self.font_small,
        )
        self._register_button(
            pygame.Rect(832, 16, 84, 32),
            "CHAMBERS",
            lambda: setattr(self, "screen_mode", "room_select"),
            font=self.font_small,
        )
        self._register_button(
            pygame.Rect(922, 16, 72, 32),
            "SHOW UI" if self.minimal_hud else "HIDE UI",
            lambda: setattr(self, "minimal_hud", not self.minimal_hud),
            font=self.font_small,
        )
        self._register_button(
            pygame.Rect(1000, 16, 74, 32),
            "SFX: ON" if self.audio.sfx_enabled else "SFX: OFF",
            self._toggle_sfx,
            border_color=EMERALD if self.audio.sfx_enabled else BORDER_SUBTLE,
            font=self.font_small,
        )
        self._register_button(
            pygame.Rect(1080, 16, 84, 32),
            "VOICE: ON" if self.audio.tts_enabled else "VOICE: OFF",
            self.audio.toggle_tts,
            border_color=CYAN if self.audio.tts_enabled else BORDER_SUBTLE,
            font=self.font_small,
        )
        self._register_button(
            pygame.Rect(1170, 16, 80, 32),
            "MENU",
            lambda: setattr(self, "screen_mode", "menu"),
            font=self.font_small,
        )

    def _toggle_sfx(self) -> None:
        enabled = self.audio.toggle_sfx()
        if enabled:
            self.audio.set_room_ambience(self.gsm.current_room_id)

    def _poll_cv_snapshot(self, now: float) -> Tuple[MarkerFrameSnapshot, Optional[np.ndarray]]:
        discovered = self.gsm.inventory.get_discovered_name_map()
        if not self.simulate_mode:
            ok, frame = self.webcam.read()
            if ok and frame is not None:
                detections = self.detector.detect(frame)
                snap = self.marker_processor.update(detections, now=now)
                annotated = self.detector.draw_detections(
                    frame,
                    detections,
                    angles_deg=snap.angles_deg,
                    discovered_names=discovered,
                )
                return snap, annotated
            return self.marker_processor.update([], now=now), None

        rad = math.radians(self.sim_angle_deg)
        c, s = math.cos(rad), math.sin(rad)
        base = np.array([[-40, -40], [40, -40], [40, 40], [-40, 40]], dtype=np.float32)
        rot = np.array([[c, -s], [s, c]], dtype=np.float32)
        dets: List[DetectedMarker] = []
        for idx, mid in enumerate(sorted(self.sim_selected_ids)):
            cx = 120.0 + idx * 140.0
            cy = 130.0
            pts = (base @ rot.T) + np.array([cx, cy], dtype=np.float32)
            dets.append(DetectedMarker(marker_id=mid, corners=pts, center=(cx, cy)))

        snap = self.marker_processor.update(dets, now=now)
        if self.sim_pulse_newly:
            snap.newly_appeared_ids = list(self.sim_pulse_newly)
            self.sim_pulse_newly.clear()
        return snap, None

    def _update_and_render_gameplay(self, dt: float, now: float) -> None:
        self._hud_rects.clear()
        self._hotspot_rects.clear()
        puzzles = self.gsm.get_current_puzzles()
        scene_img = puzzles[0].get("scene_image", f"{self.gsm.current_room_id}_{self.gsm.current_difficulty}.jpg")
        self._render_ambient_scene(self.gsm.current_room_id, scene_img, dt, now, panoramic=True)

        snap, annotated_bgr = self._poll_cv_snapshot(now)
        session = self.gsm.active_session
        if session is not None and not self.show_journal:
            res = self.gsm.puzzle_engine.evaluate(session, snap, dt=dt)
            self.last_eval_progress = res.progress_ratio
            self.last_angle_info = res.angle_info
            if res.sequence_total > 0:
                self.last_sequence_progress = res.sequence_progress
                self.last_sequence_total = res.sequence_total
            if res.stage_label:
                self.last_stage_label = res.stage_label

            # Urgent countdown pulse & tick in Puzzle 3.6
            if session.remaining_sec is not None and not session.solved and not session.timed_out:
                if session.remaining_sec <= 15.0:
                    alarm_alpha = int(35 + 25 * abs(math.sin(now * 6.0)))
                    alarm = pygame.Surface((self.WIDTH, self.HEIGHT), pygame.SRCALPHA)
                    pygame.draw.rect(alarm, (210, 30, 40, alarm_alpha), (0, 0, self.WIDTH, self.HEIGHT), 14)
                    self.screen.blit(alarm, (0, 0))
                sec_int = int(math.ceil(session.remaining_sec))
                if sec_int <= 10 and sec_int != self.last_tick_second and sec_int > 0:
                    self.last_tick_second = sec_int
                    self.audio.play("tick")

            if res.status == "progress" and res.message:
                self.story.set_feedback(res.message, "progress")
            elif res.status == "stage_complete":
                self.marker_processor.reset()
                self.sim_selected_ids.clear()
                unlocked = self.gsm.inventory.reveal_markers(res.newly_discovered_ids, session.puzzle_def["name"])
                extra = ""
                if unlocked:
                    names = ", ".join(f"{u.card_label}={u.true_name}" for u in unlocked)
                    extra = f" | Journal Unlocked: {names}"
                self.story.set_feedback(res.message + extra, "success")
                self.audio.play("stage")
                self.audio.speak("Stage cleared. Proceed to the next stage.")
            elif res.status == "solved":
                pid = session.puzzle_def["puzzle_id"]
                was_already = pid in self.gsm.inventory.solved_puzzles
                if not was_already:
                    self.marker_processor.reset()
                    self.sim_selected_ids.clear()
                    time_bonus = int(session.remaining_sec * 3) if session.remaining_sec else 0
                    earned = self.gsm.inventory.record_puzzle_solved(pid, session.puzzle_def["points"], time_bonus=time_bonus)
                    unlocked = self.gsm.inventory.reveal_markers(res.newly_discovered_ids, session.puzzle_def["name"])
                    sfx_key = session.puzzle_def.get("solve_sfx", "solve")
                    self.audio.play(sfx_key)
                    msg = f"+{earned} PTS! {res.message}"
                    if unlocked:
                        names = ", ".join(f"{u.card_label}={u.true_name}" for u in unlocked)
                        msg += f"  [Journal: {names}]"
                    self.story.set_feedback(msg, "success")
                    self.audio.speak(res.message)
                    self.pending_transition = self.gsm.check_transitions_after_solve()
            elif res.status == "wrong":
                self.gsm.inventory.record_wrong_attempt()
                self.audio.play("wrong")
                self.story.set_feedback(f"{res.message} (-10 PTS)", "error")
                self.audio.speak(res.message)
                if self.simulate_mode:
                    self.sim_selected_ids.clear()
                    self.marker_processor.reset()
            elif res.status == "timeout":
                self.audio.play("timeout")
                self.story.set_feedback(res.message, "error")
                self.audio.speak("Core overload! Time expired. Click retry to try again.")

        # Pure spoiler-free exploration & HUD panels
        self._render_top_hud()
        if not self.minimal_hud:
            self._render_clue_drawer(16, 540, 795, 224)
            self._render_scanner_dock(828, 470, 436, 294, annotated_bgr, snap)
        self._render_exploration_layer(puzzles, now)

    def _render_ambient_scene(self, room_id: str, scene_image: str, dt: float, now: float, panoramic: bool = False) -> None:
        if panoramic:
            pano_rect = pygame.Rect(-int(self.cam_x), -int(self.cam_y), self.SCENE_W, self.SCENE_H)
            draw_room_backdrop(self.screen, pano_rect, room_id, now, artwork=self.artwork, scene_image=scene_image)
        else:
            full_rect = pygame.Rect(0, 0, self.WIDTH, self.HEIGHT)
            draw_room_backdrop(self.screen, full_rect, room_id, now, artwork=self.artwork, scene_image=scene_image)
        self.motes.update_and_draw(self.screen, dt, self._get_room_accent(room_id))
        self.screen.blit(self.artwork.get_vignette(self.WIDTH, self.HEIGHT), (0, 0))

    def _render_exploration_layer(self, puzzles: List[dict], now: float) -> None:
        """Build invisible panoramic object hitboxes, edge pan arrows, and exploration cursor."""
        accent = self._get_room_accent(self.gsm.current_room_id)
        for p in puzzles:
            hx, hy, hw, hh = p["hotspot"]
            hit_rect = pygame.Rect(
                int(hx * self.SCENE_W - self.cam_x),
                int(hy * self.SCENE_H - self.cam_y),
                int(hw * self.SCENE_W),
                int(hh * self.SCENE_H),
            )
            self._hotspot_rects.append((hit_rect, p["puzzle_id"]))

        # Subtle left/right look-around arrows so mouse-only players can pan effortlessly
        if self.cam_x > 6:
            l_rect = pygame.Rect(14, 290, 40, 64)
            self._hud_rects.append(l_rect)
            self._register_button(
                l_rect,
                "<",
                lambda: setattr(self, "cam_target", (max(0.0, self.cam_x - 240.0), self.cam_y)),
                alpha=165,
                border_color=accent,
            )
        if self.cam_x < (self.SCENE_W - self.WIDTH - 6):
            r_rect = pygame.Rect(self.WIDTH - 54, 290, 40, 64)
            self._hud_rects.append(r_rect)
            self._register_button(
                r_rect,
                ">",
                lambda: setattr(self, "cam_target", (min(float(self.SCENE_W - self.WIDTH), self.cam_x + 240.0), self.cam_y)),
                alpha=165,
                border_color=accent,
            )

        mouse_pos = pygame.mouse.get_pos()
        over_hud = self._is_pos_over_hud(mouse_pos)
        if not self.show_journal and not over_hud:
            draw_flashlight_glow(self.screen, mouse_pos, self.gsm.current_room_id)
            hovered_obj = any(r.collidepoint(mouse_pos) for r, _ in self._hotspot_rects)
            pygame.mouse.set_visible(False)
            draw_explore_cursor(self.screen, mouse_pos, is_inspectable=hovered_obj, accent=accent)
        else:
            pygame.mouse.set_visible(True)

    def _render_clue_drawer(self, x: int, y: int, w: int, h: int) -> None:
        accent = self._get_room_accent(self.gsm.current_room_id)
        drawer = pygame.Rect(x, y, w, h)
        self._hud_rects.append(drawer)
        draw_glass_panel(self.screen, drawer, border_color=accent, alpha=214, radius=14, border_width=1)

        session = self.gsm.active_session
        if session is None:
            room = self.config.rooms[self.gsm.current_room_id]
            solved_n = sum(
                1 for p in self.gsm.get_current_puzzles() if p["puzzle_id"] in self.gsm.inventory.solved_puzzles
            )
            self.screen.blit(
                self.font_serif_h2.render(
                    f"Exploring: {room['name']} ({self.gsm.current_difficulty.title()})  •  {solved_n}/2 Solved",
                    True,
                    GOLD,
                ),
                (x + 18, y + 18),
            )
            draw_wrapped_text(
                self.screen,
                "Look around using WASD, Arrow Keys, Click-and-Drag, or the < > edge arrows.\n"
                "Click objects in the chamber to examine them—your cursor shifts to an inspect lens over interactive items.",
                self.font_body,
                TEXT_PRIMARY,
                pygame.Rect(x + 18, y + 58, w - 36, 75),
            )
            draw_wrapped_text(
                self.screen,
                self.story.feedback_message,
                self.font_small,
                CYAN,
                pygame.Rect(x + 18, y + 150, w - 36, 46),
            )
            return

        p = session.puzzle_def
        itype = p["interaction_type"].upper()
        title = self.font_serif_h2.render(f"{p['puzzle_id']}: {p['name']}", True, GOLD)
        self.screen.blit(title, (x + 18, y + 12))

        badge_text = f"{p['object_name']}  •  TYPE: {itype}"
        if self.last_stage_label:
            badge_text += f"  •  {self.last_stage_label}"
        self.screen.blit(self.font_small.render(badge_text, True, accent), (x + 18, y + 40))

        if session.remaining_sec is not None:
            t_col = CRIMSON if session.remaining_sec <= 15 else AMBER
            t_surf = self.font_h2.render(f"{session.remaining_sec:04.1f}s", True, t_col)
            self.screen.blit(t_surf, (x + w - 82, y + 12))

        draw_wrapped_text(
            self.screen,
            f"{p['story_context']}  CLUE: \"{p['clue']}\"",
            self.font_body,
            TEXT_PRIMARY,
            pygame.Rect(x + 18, y + 64, w - 36, 62),
        )

        # Sequence / Hint line
        info_y = y + 128
        revealed = self.gsm.inventory.get_revealed_hints(p["puzzle_id"], p.get("hints", []))
        if self.last_sequence_total > 0:
            seq_str = "Sequence: " + " -> ".join(
                f"RELIC #{self.last_sequence_progress[i]}" if i < len(self.last_sequence_progress) else "[ ? ]"
                for i in range(self.last_sequence_total)
            )
            self.screen.blit(self.font_small.render(seq_str, True, EMERALD), (x + 18, info_y))
            info_y += 18
        if revealed:
            self.screen.blit(self.font_small.render(f"Hint {len(revealed)}/3: {revealed[-1]}", True, AMBER), (x + 18, info_y))

        # Feedback line
        fb_colors = {
            "info": TEXT_MUTED,
            "progress": CYAN,
            "success": EMERALD,
            "warning": AMBER,
            "error": CRIMSON,
        }
        fb_col = fb_colors.get(self.story.feedback_kind, TEXT_MUTED)
        fb_rect = pygame.Rect(x + 18, y + 150, w - 36, 30)
        draw_wrapped_text(self.screen, self.story.feedback_message, self.font_small, fb_col, fb_rect)

        btn_y = y + 180
        if not session.solved:
            self._register_button(
                pygame.Rect(x + 18, btn_y, 156, 32),
                f"HINT ({len(revealed)}/3  -15p)",
                lambda: self._reveal_hint_ui(p),
                font=self.font_small,
                enabled=len(revealed) < len(p.get("hints", [])),
            )
        if session.timed_out or (not session.solved and p["interaction_type"] in ("sequence", "multi_step")):
            self._register_button(
                pygame.Rect(x + 184, btn_y, 100, 32),
                "RETRY",
                self._retry_ui,
                border_color=AMBER,
                font=self.font_small,
            )

        if self.pending_transition and self.pending_transition.get("game_completed"):
            self._register_button(
                pygame.Rect(x + w - 210, btn_y, 192, 32),
                "FINAL REVEAL ->",
                self._trigger_final_reveal,
                bg_color=(36, 86, 62),
                border_color=EMERALD,
                font=self.font_small,
            )
        elif self.pending_transition and self.pending_transition.get("next_room"):
            nxt_r = self.pending_transition["next_room"]
            self._register_button(
                pygame.Rect(x + w - 242, btn_y, 224, 32),
                f"DESCEND TO {self.config.rooms[nxt_r]['name'].upper()} ->",
                lambda r=nxt_r: self._trigger_room_complete_story(self.gsm.current_room_id, r),
                bg_color=(36, 86, 62),
                border_color=EMERALD,
                font=self.font_small,
            )
        elif self.pending_transition and self.pending_transition.get("next_difficulty"):
            nxt_d = self.pending_transition["next_difficulty"]
            self._register_button(
                pygame.Rect(x + w - 215, btn_y, 197, 32),
                f"ADVANCE: {nxt_d.upper()} ->",
                lambda d=nxt_d: self._trigger_diff_transition(self.gsm.current_room_id, self.gsm.current_difficulty, d),
                bg_color=(36, 86, 62),
                border_color=EMERALD,
                font=self.font_small,
            )

    def _render_scanner_dock(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        annotated_bgr: Optional[np.ndarray],
        snap: MarkerFrameSnapshot,
    ) -> None:
        accent = self._get_room_accent(self.gsm.current_room_id)
        dock = pygame.Rect(x, y, w, h)
        self._hud_rects.append(dock)
        draw_glass_panel(self.screen, dock, border_color=accent, alpha=218, radius=14, border_width=1)

        hdr = "RELIC SCANNER (SIMULATOR)" if self.simulate_mode else "LIVE WEBCAM SCANNER"
        self.screen.blit(self.font_small.render(hdr, True, accent), (x + 14, y + 10))

        feed_rect = pygame.Rect(x + 14, y + 32, w - 28, 206)
        if annotated_bgr is not None:
            resized = cv2.resize(annotated_bgr, (feed_rect.width, feed_rect.height))
            rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            cam_surf = pygame.image.frombuffer(rgb.tobytes(), (feed_rect.width, feed_rect.height), "RGB")
            self.screen.blit(cam_surf, feed_rect.topleft)
            pygame.draw.rect(self.screen, accent, feed_rect, width=1)
        else:
            pygame.draw.rect(self.screen, (10, 14, 22), feed_rect, border_radius=8)
            pygame.draw.rect(self.screen, BORDER_SUBTLE, feed_rect, width=1, border_radius=8)
            self._render_simulator_controls(feed_rect)

        if self.last_angle_info is not None:
            self._render_angle_gauge(pygame.Rect(feed_rect.right - 70, feed_rect.y + 8, 62, 62), self.last_angle_info)

        # Lock-in bar
        bar_rect = pygame.Rect(x + 14, y + 246, w - 28, 14)
        pygame.draw.rect(self.screen, (10, 14, 22), bar_rect, border_radius=6)
        fill_w = int(bar_rect.width * max(0.0, min(1.0, self.last_eval_progress)))
        if fill_w > 0:
            pygame.draw.rect(self.screen, EMERALD, (bar_rect.x, bar_rect.y, fill_w, bar_rect.height), border_radius=6)
        pygame.draw.rect(self.screen, BORDER_SUBTLE, bar_rect, width=1, border_radius=6)

        discovered = self.gsm.inventory.get_discovered_name_map()
        if snap.active_ids:
            parts = [
                f"#{mid} ({discovered[mid]})" if mid in discovered else f"RELIC #{mid}"
                for mid in sorted(snap.active_ids)
            ]
            det_text = "Detected: " + ", ".join(parts)
        else:
            det_text = "Hold printed RELIC card(s) steadily in view"
        self.screen.blit(self.font_small.render(det_text, True, TEXT_MUTED), (x + 14, y + 268))

    def _render_simulator_controls(self, rect: pygame.Rect) -> None:
        self.screen.blit(
            self.font_small.render("Virtual Relic Cards (click to show/remove):", True, TEXT_MUTED),
            (rect.x + 10, rect.y + 8),
        )
        discovered = self.gsm.inventory.get_discovered_name_map()
        bw, bh = 92, 34
        for mid in range(8):
            col = mid % 4
            row = mid // 4
            bx = rect.x + 10 + col * (bw + 6)
            by = rect.y + 32 + row * (bh + 8)
            active = mid in self.sim_selected_ids
            lbl = f"#{mid} {discovered[mid][:5]}" if mid in discovered else f"RELIC #{mid}"
            self._register_button(
                pygame.Rect(bx, by, bw, bh),
                lbl,
                lambda m=mid: self._sim_toggle_marker(m),
                bg_color=(36, 94, 72) if active else PANEL_ALT,
                border_color=EMERALD if active else BORDER_SUBTLE,
                font=self.font_small,
            )

        for idx, ang in enumerate([0, 90, 180, 270]):
            bx = rect.x + 10 + idx * 72
            by = rect.y + 122
            active = abs(self.sim_angle_deg - ang) < 1.0
            self._register_button(
                pygame.Rect(bx, by, 66, 30),
                f"{ang}°",
                lambda a=float(ang): setattr(self, "sim_angle_deg", a),
                bg_color=(38, 72, 98) if active else PANEL_ALT,
                border_color=CYAN if active else BORDER_SUBTLE,
                font=self.font_small,
            )

        self._register_button(
            pygame.Rect(rect.x + 10, rect.y + 162, 180, 30),
            "CLEAR CARDS",
            self._sim_clear,
            font=self.font_small,
        )

    def _sim_toggle_marker(self, mid: int) -> None:
        if mid in self.sim_selected_ids:
            self.sim_selected_ids.remove(mid)
        else:
            self.sim_selected_ids.add(mid)
            self.sim_pulse_newly.append(mid)

    def _sim_clear(self) -> None:
        self.sim_selected_ids.clear()
        self.marker_processor.reset()

    def _render_angle_gauge(self, rect: pygame.Rect, info: dict) -> None:
        pygame.draw.circle(self.screen, (14, 18, 28), rect.center, rect.width // 2)
        col = EMERALD if info["in_range"] else AMBER
        pygame.draw.circle(self.screen, col, rect.center, rect.width // 2, 2)
        t_rad = math.radians(info["target"] - 90.0)
        tx = rect.centerx + int(22 * math.cos(t_rad))
        ty = rect.centery + int(22 * math.sin(t_rad))
        pygame.draw.circle(self.screen, EMERALD, (tx, ty), 4)
        d_rad = math.radians(info["detected"] - 90.0)
        dx = rect.centerx + int(20 * math.cos(d_rad))
        dy = rect.centery + int(20 * math.sin(d_rad))
        pygame.draw.line(self.screen, col, rect.center, (dx, dy), 3)

    def _reveal_hint_ui(self, puzzle_def: dict) -> None:
        hint_text, tier, total = self.gsm.inventory.reveal_next_hint(
            puzzle_def["puzzle_id"],
            puzzle_def.get("hints", []),
        )
        self.audio.play("hint")
        self.story.set_feedback(f"Hint {tier}/{total} (-15 PTS): {hint_text}", "warning")
        self.audio.speak(hint_text)

    def _retry_ui(self) -> None:
        self.gsm.retry_active_puzzle()
        self.marker_processor.reset()
        self.sim_selected_ids.clear()
        self.last_eval_progress = 0.0
        self.last_sequence_progress = []
        self.story.set_feedback("Puzzle reset. Try again!", "info")

    def _trigger_diff_transition(self, room_id: str, completed_diff: str, next_diff: str) -> None:
        msg = self.config.story["rooms"][room_id]["level_transitions"].get(completed_diff, "Difficulty Unlocked!")
        self._show_story(
            title=f"{self.config.rooms[room_id]['name']} — {completed_diff.upper()} COMPLETE",
            paragraphs=[msg],
            next_action=f"unlock_next_diff_{next_diff}",
        )

    def _trigger_room_complete_story(self, completed_room: str, next_room: str) -> None:
        paragraphs = self.config.story["rooms"][completed_room]["completion"]
        self._show_story(
            title=f"{self.config.rooms[completed_room]['name'].upper()} COMPLETED",
            paragraphs=paragraphs,
            next_action=f"unlock_next_room_{next_room}",
        )

    def _trigger_final_reveal(self) -> None:
        paragraphs = self.config.story["rooms"]["secret_lab"]["completion"]
        self._show_story(
            title="SECRET LABORATORY COMPLETED",
            paragraphs=paragraphs,
            next_action="show_victory",
        )
