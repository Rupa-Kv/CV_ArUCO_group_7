"""Headless Pygame UI smoke test verifying all screens & photorealistic scenes render cleanly."""

import os
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from src.ui.app import ArUcoEscapeApp


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestUISmoke(unittest.TestCase):
    """Verify every UI screen renders with photorealistic room artwork."""

    def test_all_screens_render_in_simulate_mode(self) -> None:
        app = ArUcoEscapeApp(project_root=PROJECT_ROOT, simulate_mode=True)
        try:
            app._render_menu(dt=0.05, now=1.0)
            app._start_new_adventure()
            app._render_story_modal(dt=0.05, now=1.0)
            app.story.skip_animation()
            app._advance_from_story()

            # Gameplay in Haunted Mansion: starts centered with NO pre-selected puzzle
            self.assertIsNone(app.gsm.active_session)
            app._update_and_render_gameplay(dt=0.05, now=1.0)

            # Empty background click does not activate any puzzle
            app._handle_room_click((640, 200))
            self.assertIsNone(app.gsm.active_session)

            # Pan left toward the portrait and click its hotspot to discover Puzzle 1.1
            app._pan_camera(-320.0, 0.0, play_step=True, now=2.0)
            app._update_and_render_gameplay(dt=0.05, now=2.1)
            hit_rect, hit_pid = app._hotspot_rects[0]
            app._handle_room_click(hit_rect.center)
            self.assertIsNotNone(app.gsm.active_session)
            self.assertEqual(app.gsm.active_session.puzzle_def["puzzle_id"], hit_pid)

            app.show_journal = True
            app._render_journal_overlay()
            app.show_journal = False

            # Verify all SFX (including realistic Foley) & room ambience channels
            for sfx_name in (
                "click", "inspect", "hint", "stage", "solve", "wrong", "tick", "timeout", "victory",
                "footstep", "search_miss", "padlock_unlock", "fire_whoosh", "clock_chime",
                "bookcase_slide", "iron_gate", "stone_chest", "guardian_gear",
                "elevator_hatch", "terminal_boot", "core_shutdown",
            ):
                self.assertIn(sfx_name, app.audio._sounds)
                app.audio.play(sfx_name)
            for rid in ("haunted_mansion", "ancient_tomb", "secret_lab"):
                self.assertIn(rid, app.audio._ambience)
                app.audio.set_room_ambience(rid)

            # Room select and Victory screens
            app._render_room_select(dt=0.05, now=1.0)
            app._render_victory(dt=0.05, now=1.0)
        finally:
            app.webcam.stop()
            app.audio.shutdown()
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
