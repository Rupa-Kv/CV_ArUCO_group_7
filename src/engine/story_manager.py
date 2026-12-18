"""Story progression, typewriter animation, and player feedback manager."""

from __future__ import annotations

from typing import List


class StoryManager:
    """Handles animated story passages and live scanner/puzzle feedback messages."""

    def __init__(self, chars_per_sec: float = 55.0) -> None:
        self.chars_per_sec = float(chars_per_sec)
        self.passage_title: str = ""
        self.full_text: str = ""
        self.visible_chars: float = 0.0
        self.feedback_message: str = "Select an interactive object in the room to inspect its clue."
        self.feedback_kind: str = "info"  # info | progress | success | warning | error

    def set_passage(self, title: str, paragraphs: List[str], instant: bool = False) -> None:
        """Load a multi-paragraph story passage for animated typewriter display."""
        self.passage_title = title
        self.full_text = "\n\n".join(paragraphs)
        self.visible_chars = float(len(self.full_text)) if instant else 0.0

    def update(self, dt: float) -> None:
        """Advance typewriter character counter."""
        if self.visible_chars < len(self.full_text):
            self.visible_chars = min(float(len(self.full_text)), self.visible_chars + self.chars_per_sec * dt)

    def skip_animation(self) -> None:
        """Reveal full story passage immediately."""
        self.visible_chars = float(len(self.full_text))

    def is_finished(self) -> bool:
        return self.visible_chars >= len(self.full_text)

    def get_visible_text(self) -> str:
        return self.full_text[: int(self.visible_chars)]

    def set_feedback(self, message: str, kind: str = "info") -> None:
        self.feedback_message = message
        self.feedback_kind = kind
