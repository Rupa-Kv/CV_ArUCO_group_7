"""Rich procedural SFX, room ambient loops, and non-blocking Windows SAPI voice narration."""

from __future__ import annotations

import os
import queue
import threading
from typing import Dict, List, Optional

import numpy as np
import pygame


class AudioManager:
    """Synthesizes escape-room sound effects, room ambience, and TTS narration."""

    SAMPLE_RATE = 44100

    def __init__(self) -> None:
        is_dummy = os.environ.get("SDL_AUDIODRIVER") == "dummy"
        self.sfx_enabled: bool = True
        self.tts_enabled: bool = not is_dummy
        self._mixer_ready: bool = False
        self._sounds: Dict[str, pygame.mixer.Sound] = {}
        self._ambience: Dict[str, pygame.mixer.Sound] = {}
        self._ambient_channel: Optional[pygame.mixer.Channel] = None
        self._current_ambience_room: Optional[str] = None

        self._tts_queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._tts_thread: Optional[threading.Thread] = None
        self._last_spoken_text: str = ""
        self._last_spoken_at: float = 0.0

        self._init_mixer()
        if not is_dummy:
            self._start_tts_worker()

    def _init_mixer(self) -> None:
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=self.SAMPLE_RATE, size=-16, channels=2, buffer=1024)
            pygame.mixer.set_num_channels(8)
            self._ambient_channel = pygame.mixer.Channel(0)
            self._mixer_ready = True
            self._build_sfx()
            self._build_ambience()
        except pygame.error:
            self._mixer_ready = False

    def _to_sound(self, mono_sig: np.ndarray) -> pygame.mixer.Sound:
        pcm = np.clip(mono_sig * 32767.0, -32768, 32767).astype(np.int16)
        stereo = np.column_stack((pcm, pcm))
        return pygame.sndarray.make_sound(stereo)

    def _build_sfx(self) -> None:
        sr = self.SAMPLE_RATE

        # Tactile UI click
        t = np.linspace(0.0, 0.045, int(sr * 0.045), endpoint=False)
        click_sig = (np.sin(2 * np.pi * 1100 * t) * 0.6 + np.sin(2 * np.pi * 420 * t) * 0.4) * np.exp(-t * 95) * 0.25
        self._sounds["click"] = self._to_sound(click_sig)

        # Object inspect chime
        t = np.linspace(0.0, 0.28, int(sr * 0.28), endpoint=False)
        insp = (np.sin(2 * np.pi * 587.33 * t) * 0.5 + np.sin(2 * np.pi * 880.0 * t) * 0.5) * np.exp(-t * 10) * 0.22
        self._sounds["inspect"] = self._to_sound(insp)

        # Mysterious hint bell
        t = np.linspace(0.0, 0.42, int(sr * 0.42), endpoint=False)
        hint_sig = (np.sin(2 * np.pi * 784.0 * t) * 0.55 + np.sin(2 * np.pi * 1174.66 * t) * 0.45) * np.exp(-t * 7.5) * 0.22
        self._sounds["hint"] = self._to_sound(hint_sig)

        # Stage latch (double mechanical click + rising tone)
        t = np.linspace(0.0, 0.30, int(sr * 0.30), endpoint=False)
        latch = np.sin(2 * np.pi * 440.0 * t) * np.exp(-t * 12) * 0.18
        latch += np.sin(2 * np.pi * 659.25 * np.maximum(0.0, t - 0.08)) * np.exp(-np.maximum(0.0, t - 0.08) * 10) * (t >= 0.08) * 0.22
        self._sounds["stage"] = self._to_sound(latch)

        # Solve unlock chord (ascending 3-step chime)
        t = np.linspace(0.0, 0.65, int(sr * 0.65), endpoint=False)
        solve_sig = np.zeros_like(t)
        for idx, freq in enumerate([523.25, 659.25, 783.99, 1046.5]):
            dt = t - idx * 0.075
            mask = dt >= 0
            solve_sig += np.where(mask, np.sin(2 * np.pi * freq * np.maximum(0.0, dt)) * np.exp(-np.maximum(0.0, dt) * 6.0), 0.0)
        self._sounds["solve"] = self._to_sound(solve_sig * 0.16)

        # Wrong card dull thud + dissonant buzz
        t = np.linspace(0.0, 0.28, int(sr * 0.28), endpoint=False)
        buzz = (
            np.sin(2 * np.pi * 130.0 * t) * 0.55
            + np.sin(2 * np.pi * 138.0 * t) * 0.45
        ) * np.exp(-t * 8.5) * 0.30
        self._sounds["wrong"] = self._to_sound(buzz)

        # Urgent countdown tick (last 10s)
        t = np.linspace(0.0, 0.07, int(sr * 0.07), endpoint=False)
        tick_sig = np.sin(2 * np.pi * 1240.0 * t) * np.exp(-t * 55) * 0.22
        self._sounds["tick"] = self._to_sound(tick_sig)

        # Timeout alarm sweep
        t = np.linspace(0.0, 0.55, int(sr * 0.55), endpoint=False)
        sweep_freq = np.linspace(520.0, 140.0, len(t))
        timeout_sig = np.sin(2 * np.pi * np.cumsum(sweep_freq) / sr) * np.linspace(1.0, 0.1, len(t)) * 0.26
        self._sounds["timeout"] = self._to_sound(timeout_sig)

        # Final victory fanfare chord
        t = np.linspace(0.0, 1.25, int(sr * 1.25), endpoint=False)
        vic = np.zeros_like(t)
        for idx, freq in enumerate([261.63, 329.63, 392.0, 523.25, 659.25, 783.99, 1046.5]):
            dt = t - idx * 0.07
            mask = dt >= 0
            vic += np.where(mask, np.sin(2 * np.pi * freq * np.maximum(0.0, dt)) * np.exp(-np.maximum(0.0, dt) * 2.5), 0.0)
        self._sounds["victory"] = self._to_sound(vic * 0.12)

        # ---- Realistic Escape-Room Foley SFX ----
        rng = np.random.default_rng(99)

        # Soft footstep when moving around the chamber
        t = np.linspace(0.0, 0.08, int(sr * 0.08), endpoint=False)
        step = (np.sin(2 * np.pi * 88.0 * np.exp(-t * 14) * t) * 0.7 + rng.normal(0, 0.15, len(t))) * np.exp(-t * 48) * 0.14
        self._sounds["footstep"] = self._to_sound(step)

        # Subtle wood/stone tap when clicking empty background
        t = np.linspace(0.0, 0.06, int(sr * 0.06), endpoint=False)
        tap = np.sin(2 * np.pi * 210.0 * t) * np.exp(-t * 65) * 0.14
        self._sounds["search_miss"] = self._to_sound(tap)

        # Key turn + metallic padlock snap + creaking wooden door opening
        dur = 1.05
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        bolt = np.where(t < 0.08, (np.sin(2 * np.pi * 1750 * t) * 0.5 + np.sin(2 * np.pi * 2450 * t) * 0.5) * np.exp(-t * 55), 0.0)
        creak_t = np.maximum(0.0, t - 0.14)
        creak_mask = (t >= 0.14) & (t <= 0.84)
        creak_f = 155.0 + 48.0 * np.sin(2 * np.pi * 2.3 * creak_t) + 12.0 * np.sin(2 * np.pi * 19.0 * creak_t)
        creak = np.where(creak_mask, np.tanh(2.4 * np.sin(2 * np.pi * np.cumsum(creak_f) / sr)) * 0.25 * np.sin(np.pi * np.clip((t - 0.14) / 0.70, 0, 1)), 0.0)
        thud_t = np.maximum(0.0, t - 0.86)
        thud = np.where(t >= 0.86, np.sin(2 * np.pi * 78 * thud_t) * np.exp(-thud_t * 28) * 0.45, 0.0)
        self._sounds["padlock_unlock"] = self._to_sound((bolt * 0.45 + creak + thud) * 0.75)

        # Flame ignition whoosh (torch / altar)
        dur = 0.90
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        noise = rng.normal(0.0, 1.0, len(t))
        flame = np.convolve(noise, np.ones(45) / 45.0, mode="same")
        flame_env = (1.0 - np.exp(-t * 14.0)) * np.exp(-t * 3.4)
        crackle = np.where(rng.random(len(t)) > 0.996, rng.uniform(0.3, 0.8, len(t)), 0.0)
        self._sounds["fire_whoosh"] = self._to_sound((flame * 1.4 + crackle * 0.35) * flame_env * 0.45)

        # Grandfather clock midnight chime + escapement ticks
        dur = 1.65
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        gong = (
            np.sin(2 * np.pi * 130.81 * t) * 0.45
            + np.sin(2 * np.pi * 261.63 * t) * 0.30
            + np.sin(2 * np.pi * 392.00 * t) * 0.18
            + np.sin(2 * np.pi * 523.25 * t) * 0.10
        ) * np.exp(-t * 2.1)
        ticks = sum(
            np.where(t >= k * 0.22, np.sin(2 * np.pi * 1400 * np.maximum(0.0, t - k * 0.22)) * np.exp(-np.maximum(0.0, t - k * 0.22) * 90) * 0.18, 0.0)
            for k in range(3)
        )
        self._sounds["clock_chime"] = self._to_sound((gong * 0.45 + ticks) * 0.8)

        # Heavy stone chest / secret bookcase / iron gate rumble
        for key, pitch, dur_s in [("stone_chest", 72.0, 1.0), ("bookcase_slide", 62.0, 1.15), ("iron_gate", 95.0, 1.10)]:
            t = np.linspace(0.0, dur_s, int(sr * dur_s), endpoint=False)
            raw = rng.normal(0.0, 1.0, len(t))
            rumble = np.convolve(raw, np.ones(120) / 120.0, mode="same")
            rumble /= (np.max(np.abs(rumble)) + 1e-6)
            scrape = np.sin(2 * np.pi * pitch * t + 3.0 * np.sin(2 * np.pi * 7.0 * t)) * 0.25
            env = np.sin(np.pi * t / dur_s) ** 0.7
            latch_end = np.where(t > dur_s - 0.16, np.sin(2 * np.pi * 68 * np.maximum(0.0, t - (dur_s - 0.16))) * np.exp(-np.maximum(0.0, t - (dur_s - 0.16)) * 22) * 0.45, 0.0)
            self._sounds[key] = self._to_sound((rumble * 0.45 + scrape) * env * 0.65 + latch_end * 0.5)

        # Ratcheting mechanical gear + stone drop / turbine spin
        dur = 1.05
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        ratchet = sum(
            np.where(t >= k * 0.11, np.sin(2 * np.pi * 920 * np.maximum(0.0, t - k * 0.11)) * np.exp(-np.maximum(0.0, t - k * 0.11) * 75) * 0.28, 0.0)
            for k in range(5)
        )
        spin_t = np.maximum(0.0, t - 0.52)
        spin = np.where(t >= 0.52, np.sin(2 * np.pi * (85.0 + 140.0 * spin_t) * spin_t) * np.exp(-spin_t * 3.5) * 0.22, 0.0)
        self._sounds["guardian_gear"] = self._to_sound(ratchet + spin)

        # Tomb elevator hatch (stone grind + pneumatic hiss)
        dur = 1.15
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        hiss_t = np.maximum(0.0, t - 0.45)
        hiss = np.where(t >= 0.45, rng.normal(0.0, 0.22, len(t)) * np.exp(-hiss_t * 4.5), 0.0)
        low = np.sin(2 * np.pi * 68.0 * t) * np.exp(-t * 2.5) * 0.30
        self._sounds["elevator_hatch"] = self._to_sound(low + hiss)

        # Sci-fi terminal unlock / laser barrier power-down
        dur = 0.70
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        chirp = (
            np.sin(2 * np.pi * 740 * t) * np.exp(-t * 8) * 0.20
            + np.where(t >= 0.12, np.sin(2 * np.pi * 1108.73 * np.maximum(0.0, t - 0.12)) * np.exp(-np.maximum(0.0, t - 0.12) * 7) * 0.22, 0.0)
            + np.where(t >= 0.24, np.sin(2 * np.pi * 1480.0 * np.maximum(0.0, t - 0.24)) * np.exp(-np.maximum(0.0, t - 0.24) * 5) * 0.20, 0.0)
        )
        self._sounds["terminal_boot"] = self._to_sound(chirp)

        # Core emergency shutdown: turbine power-down glide + airlock release
        dur = 1.40
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        f_down = np.linspace(260.0, 42.0, len(t))
        glide = np.sin(2 * np.pi * np.cumsum(f_down) / sr) * np.exp(-t * 1.4) * 0.32
        airlock = np.where(t >= 0.85, rng.normal(0.0, 0.20, len(t)) * np.exp(-np.maximum(0.0, t - 0.85) * 5.0), 0.0)
        self._sounds["core_shutdown"] = self._to_sound(glide + airlock)

    def _build_ambience(self) -> None:
        sr = self.SAMPLE_RATE
        dur = 4.0
        n = int(sr * dur)
        t = np.linspace(0.0, dur, n, endpoint=False)
        rng = np.random.default_rng(7)
        # Smooth wind/air noise with crossfaded seamless loop
        raw_noise = rng.normal(0.0, 1.0, n)
        kernel = np.ones(180) / 180.0
        wind = np.convolve(raw_noise, kernel, mode="same")
        wind = wind / (np.max(np.abs(wind)) + 1e-6)

        # Haunted Mansion: low eerie chord + gentle wind swell
        mansion = (
            np.sin(2 * np.pi * 55.0 * t) * 0.22
            + np.sin(2 * np.pi * 82.41 * t) * 0.12
            + np.sin(2 * np.pi * 65.41 * t) * 0.08
            + wind * (0.20 + 0.10 * np.sin(2 * np.pi * 0.25 * t))
        ) * 0.16
        self._ambience["haunted_mansion"] = self._to_sound(mansion)

        # Ancient Tomb: cavern air + mystical fifth shimmer
        tomb = (
            np.sin(2 * np.pi * 73.42 * t) * 0.20
            + np.sin(2 * np.pi * 110.0 * t) * 0.15
            + np.sin(2 * np.pi * 220.0 * t) * (0.04 + 0.03 * np.sin(2 * np.pi * 0.5 * t))
            + wind * 0.18
        ) * 0.15
        self._ambience["ancient_tomb"] = self._to_sound(tomb)

        # Secret Lab: deep reactor hum + subtle steady pulse
        pulse = 0.75 + 0.25 * np.sin(2 * np.pi * 1.0 * t)
        lab = (
            np.sin(2 * np.pi * 60.0 * t) * 0.26 * pulse
            + np.sin(2 * np.pi * 120.0 * t) * 0.12
            + np.sin(2 * np.pi * 180.0 * t) * 0.05
            + wind * 0.10
        ) * 0.15
        self._ambience["secret_lab"] = self._to_sound(lab)

    def play(self, name: str) -> None:
        if self.sfx_enabled and self._mixer_ready and name in self._sounds:
            try:
                self._sounds[name].play()
            except pygame.error:
                pass

    def set_room_ambience(self, room_id: str) -> None:
        """Start or switch seamless ambient room soundscape."""
        if not self._mixer_ready or self._ambient_channel is None:
            return
        if not self.sfx_enabled:
            self._ambient_channel.stop()
            self._current_ambience_room = None
            return
        if room_id == self._current_ambience_room and self._ambient_channel.get_busy():
            return
        sound = self._ambience.get(room_id)
        if sound is not None:
            try:
                self._ambient_channel.play(sound, loops=-1, fade_ms=450)
                self._ambient_channel.set_volume(0.55)
                self._current_ambience_room = room_id
            except pygame.error:
                pass

    def toggle_sfx(self) -> bool:
        self.sfx_enabled = not self.sfx_enabled
        if not self.sfx_enabled and self._ambient_channel is not None:
            self._ambient_channel.stop()
            self._current_ambience_room = None
        return self.sfx_enabled

    def toggle_tts(self) -> bool:
        self.tts_enabled = not self.tts_enabled
        if not self.tts_enabled:
            self.stop_speaking()
        else:
            self.speak("Voice narration enabled.")
        return self.tts_enabled

    def _start_tts_worker(self) -> None:
        def _worker() -> None:
            voice = None
            try:
                import pythoncom  # type: ignore
                import win32com.client  # type: ignore

                pythoncom.CoInitialize()
                voice = win32com.client.Dispatch("SAPI.SpVoice")
                voices = voice.GetVoices()
                for i in range(voices.Count):
                    desc = voices.Item(i).GetDescription()
                    if "Hazel" in desc or "Zira" in desc:
                        voice.Voice = voices.Item(i)
                        if "Hazel" in desc:
                            break
                voice.Rate = 0
                voice.Volume = 95
            except Exception:
                voice = None

            while True:
                try:
                    pythoncom.PumpWaitingMessages()
                except Exception:
                    pass
                try:
                    item = self._tts_queue.get(timeout=0.1)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if voice is None:
                    continue
                if item == "__STOP__":
                    try:
                        # SVSFlagsAsync (1) | SVSFPurgeBeforeSpeak (2) = 3
                        voice.Speak("", 3)
                    except Exception:
                        pass
                elif self.tts_enabled and item.strip():
                    try:
                        voice.Speak(item, 3)
                    except Exception:
                        pass

        self._tts_thread = threading.Thread(target=_worker, daemon=True)
        self._tts_thread.start()

    def speak(self, text: str) -> None:
        clean = text.strip()
        if not self.tts_enabled or not clean:
            return
        import time as _time
        now = _time.monotonic()
        if clean == self._last_spoken_text and (now - self._last_spoken_at) < 1.0:
            return
        self._last_spoken_text = clean
        self._last_spoken_at = now
        while not self._tts_queue.empty():
            try:
                self._tts_queue.get_nowait()
            except queue.Empty:
                break
        self._tts_queue.put(clean)

    def stop_speaking(self) -> None:
        self._last_spoken_text = ""
        while not self._tts_queue.empty():
            try:
                self._tts_queue.get_nowait()
            except queue.Empty:
                break
        self._tts_queue.put("__STOP__")

    def shutdown(self) -> None:
        self.stop_speaking()
        if self._ambient_channel is not None:
            try:
                self._ambient_channel.stop()
            except pygame.error:
                pass
        self._tts_queue.put(None)
