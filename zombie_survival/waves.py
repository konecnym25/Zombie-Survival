"""Řízení vln zombíků: složení vlny, tempo spawnu a pauzy mezi vlnami."""
from __future__ import annotations

import random
from typing import List, NamedTuple, Optional

FIRST_WAVE_DELAY = 3.0
BREAK_DELAY = 4.0


def compose_wave(wave: int, rng: random.Random, players: int = 1) -> List[str]:
    """Seznam typů zombíků pro danou vlnu; s vlnou jich přibývá a objevují se silnější druhy."""
    count = int((6 + 3.5 * (wave - 1)) * (1 + 0.6 * (players - 1)))
    runner_chance = 0.0 if wave < 2 else min(0.35, 0.07 * (wave - 1))
    brute_chance = 0.0 if wave < 3 else min(0.18, 0.03 * (wave - 2))
    kinds = []
    for _ in range(count):
        roll = rng.random()
        if roll < brute_chance:
            kinds.append("brute")
        elif roll < brute_chance + runner_chance:
            kinds.append("runner")
        else:
            kinds.append("normal")
    if wave % 5 == 0:
        kinds += ["brute"] * (wave // 5 + 1)
    rng.shuffle(kinds)
    return kinds


class WaveUpdate(NamedTuple):
    spawn: Optional[str] = None
    started: bool = False
    cleared: bool = False


class WaveManager:
    def __init__(self, rng: random.Random, players: int = 1):
        self.rng = rng
        self.players = players
        self.wave = 0
        self.queue: List[str] = []
        self.active = False
        self.break_timer = FIRST_WAVE_DELAY
        self.spawn_timer = 0.0

    @property
    def max_alive(self) -> int:
        extra = self.players - 1
        return min(55 + 15 * extra, 10 + 3 * max(1, self.wave) + 6 * extra)

    @property
    def spawn_interval(self) -> float:
        return max(0.3, 1.3 - 0.07 * self.wave)

    def update(self, dt: float, alive: int) -> WaveUpdate:
        if not self.active:
            self.break_timer -= dt
            if self.break_timer <= 0:
                self.wave += 1
                self.queue = compose_wave(self.wave, self.rng, self.players)
                self.active = True
                self.spawn_timer = 0.5
                return WaveUpdate(started=True)
            return WaveUpdate()

        self.spawn_timer -= dt
        if self.queue and alive < self.max_alive and self.spawn_timer <= 0:
            self.spawn_timer = self.spawn_interval
            return WaveUpdate(spawn=self.queue.pop())
        if not self.queue and alive == 0:
            self.active = False
            self.break_timer = BREAK_DELAY
            return WaveUpdate(cleared=True)
        return WaveUpdate()
