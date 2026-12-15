"""Procedurálně generované zvukové efekty (hra nepotřebuje žádné zvukové soubory)."""
from __future__ import annotations

import math
import random
from array import array
from typing import Dict, List

import pygame

RATE = 22050
MIN_GAP_MS = {"hit": 45, "groan": 400, "zombie_die": 60}
DEFAULT_GAP_MS = 25


def _noise(duration: float, decay: float, smooth: float = 0.0, seed: int = 1) -> List[float]:
    rnd = random.Random(seed)
    out, prev = [], 0.0
    for i in range(int(RATE * duration)):
        prev = prev * smooth + rnd.uniform(-1, 1) * (1 - smooth)
        out.append(prev * math.exp(-(i / RATE) * decay))
    return out


def _tone(duration: float, f0: float, f1: float, decay: float, square: bool = False, vibrato: float = 0.0) -> List[float]:
    out, phase = [], 0.0
    n = int(RATE * duration)
    for i in range(n):
        t = i / RATE
        freq = f0 + (f1 - f0) * i / max(1, n)
        freq += math.sin(t * 40) * vibrato
        phase += math.tau * freq / RATE
        value = math.sin(phase)
        if square:
            value = 1.0 if value >= 0 else -1.0
        out.append(value * math.exp(-t * decay))
    return out


def _mix(*layers: List[float]) -> List[float]:
    length = max(len(layer) for layer in layers)
    return [sum(layer[i] for layer in layers if i < len(layer)) for i in range(length)]


def _silence(duration: float) -> List[float]:
    return [0.0] * int(RATE * duration)


def _scale(layer: List[float], gain: float) -> List[float]:
    return [v * gain for v in layer]


class SoundBank:
    """Banka zvuků; pokud zvuková karta není k dispozici, všechny volání jsou no-op."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = False
        self.muted = False
        self.sounds: Dict[str, pygame.mixer.Sound] = {}
        self._last_play: Dict[str, int] = {}
        if not enabled:
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(RATE, -16, 2, 512)
            self._channels = pygame.mixer.get_init()[2]
            pygame.mixer.set_num_channels(20)
            self._build()
            self.enabled = True
        except (pygame.error, NotImplementedError, TypeError):
            self.enabled = False

    def _make(self, samples: List[float], volume: float = 0.5) -> pygame.mixer.Sound:
        data = array("h")
        for s in samples:
            value = int(max(-1.0, min(1.0, s)) * 32767 * volume)
            for _ in range(self._channels):
                data.append(value)
        return pygame.mixer.Sound(buffer=data.tobytes())

    def _build(self) -> None:
        make = self._make
        self.sounds = {
            "pistol": make(_mix(_noise(0.18, 28, 0.35, 1), _tone(0.12, 240, 60, 30)), 0.45),
            "shotgun": make(_mix(_noise(0.4, 12, 0.55, 2), _tone(0.25, 120, 35, 10)), 0.6),
            "smg": make(_mix(_noise(0.1, 40, 0.3, 3), _tone(0.07, 320, 100, 40)), 0.35),
            "rifle": make(_mix(_noise(0.25, 20, 0.45, 4), _tone(0.16, 180, 50, 22)), 0.5),
            "reload": make(_noise(0.04, 60, 0.0, 5) + _silence(0.1) + _noise(0.05, 50, 0.2, 6) + _silence(0.05), 0.5),
            "empty": make(_noise(0.04, 70, 0.0, 7), 0.4),
            "hit": make(_mix(_noise(0.08, 45, 0.8, 8), _tone(0.08, 160, 80, 30)), 0.45),
            "zombie_die": make(_mix(_tone(0.4, 150, 45, 8, vibrato=15), _noise(0.25, 12, 0.85, 9)), 0.5),
            "hurt": make(_mix(_tone(0.25, 210, 90, 10, square=True), _noise(0.2, 15, 0.6, 10)), 0.4),
            "pickup": make(_tone(0.09, 600, 800, 8) + _tone(0.14, 900, 1200, 9), 0.35),
            "wave": make(_mix(_tone(0.9, 90, 70, 2.0, square=True, vibrato=6), _tone(0.9, 135, 105, 2.0, vibrato=4)), 0.35),
            "cleared": make(_tone(0.12, 500, 500, 6) + _tone(0.12, 650, 650, 6) + _tone(0.25, 800, 800, 5), 0.35),
            "groan": make(_tone(0.7, 95, 60, 2.2, square=True, vibrato=9), 0.18),
            "death": make(_mix(_tone(1.2, 280, 35, 2.5), _noise(0.6, 4, 0.9, 11)), 0.5),
            "explosion": make(_mix(_noise(0.9, 4.5, 0.82, 12), _tone(0.7, 90, 25, 5), _noise(0.25, 18, 0.3, 13)), 0.75),
            "bonus": make(_tone(0.1, 440, 440, 7) + _tone(0.1, 554, 554, 7) + _tone(0.1, 659, 659, 7) + _tone(0.3, 880, 880, 5), 0.35),
        }

    def play(self, name: str, volume: float = 1.0) -> None:
        if not self.enabled or self.muted:
            return
        sound = self.sounds.get(name)
        if sound is None:
            return
        now = pygame.time.get_ticks()
        if now - self._last_play.get(name, -10_000) < MIN_GAP_MS.get(name, DEFAULT_GAP_MS):
            return
        self._last_play[name] = now
        sound.set_volume(volume)
        sound.play()

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        if self.muted and self.enabled:
            pygame.mixer.stop()
        return self.muted
