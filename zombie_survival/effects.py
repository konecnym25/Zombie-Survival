"""Časově omezené bonusy, které se spouštějí každou minutu a platí pro celý tým."""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional, Tuple

EFFECT_INTERVAL = 60.0


@dataclass(frozen=True)
class EffectSpec:
    key: str
    name: str
    hint: str
    duration: float
    color: Tuple[int, int, int]


EFFECTS = {
    "speed": EffectSpec("speed", "RYCHLOST", "Běháš o polovinu rychleji", 20.0, (90, 200, 255)),
    "ammo": EffectSpec("ammo", "NEOMEZENÉ NÁBOJE", "Střílíš bez přebíjení a bez úbytku munice", 15.0, (240, 210, 80)),
    "damage": EffectSpec("damage", "DVOJNÁSOBNÝ DAMAGE", "Tvé zbraně i granáty zraňují dvakrát víc", 20.0, (240, 90, 70)),
    "rapid": EffectSpec("rapid", "RYCHLÁ PALBA", "Zbraně střílí dvakrát rychleji", 20.0, (255, 150, 60)),
    "shield": EffectSpec("shield", "NEZRANITELNOST", "Nic ti nemůže ublížit", 8.0, (150, 255, 170)),
}

EFFECT_KEYS = tuple(EFFECTS)

SPEED_MULT = 1.5
DAMAGE_MULT = 2.0
RATE_MULT = 2.0


def pick_effect(rng: random.Random, previous: Optional[str] = None) -> str:
    """Náhodný bonus, který se neopakuje dvakrát po sobě."""
    return rng.choice([key for key in EFFECT_KEYS if key != previous])


class EffectState:
    """Odpočet do dalšího bonusu a právě aktivní bonus."""

    def __init__(self, interval: float = EFFECT_INTERVAL):
        self.interval = interval
        self.countdown = interval
        self.key: Optional[str] = None
        self.remaining = 0.0
        self.last: Optional[str] = None

    @property
    def spec(self) -> Optional[EffectSpec]:
        return EFFECTS[self.key] if self.key else None

    def active(self, key: str) -> bool:
        return self.key == key

    def start(self, key: str) -> None:
        self.key = key
        self.last = key
        self.remaining = EFFECTS[key].duration

    def update(self, dt: float, rng: random.Random) -> Optional[str]:
        """Posune čas. Vrátí klíč bonusu, pokud se právě spustil nový."""
        if self.key:
            self.remaining -= dt
            if self.remaining <= 0:
                self.key = None
                self.remaining = 0.0
        self.countdown -= dt
        if self.countdown <= 0:
            self.countdown += self.interval
            key = pick_effect(rng, self.last)
            self.start(key)
            return key
        return None
