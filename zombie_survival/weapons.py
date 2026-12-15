"""Definice zbraní a jejich stav (zásobník, zásoba munice, přebíjení)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from .attachments import ATTACHMENTS, apply_attachments


@dataclass(frozen=True)
class WeaponSpec:
    key: str
    name: str
    damage: float
    fire_rate: float  # výstřelů za sekundu
    mag_size: int
    reload_time: float
    bullet_speed: float
    spread: float  # maximální odchylka v stupních
    pellets: int
    pierce: int  # kolik dalších zombíků kulka prostřelí
    range: float
    knockback: float
    shake: float
    auto: bool
    max_reserve: Optional[int]  # None = nekonečná zásoba
    pack: int  # kolik munice dá jedna bedna
    unlock_wave: int
    color: Tuple[int, int, int]
    length: int  # délka hlavně při kreslení
    price: int = 0  # cena v obchodě

    @property
    def infinite(self) -> bool:
        return self.max_reserve is None


WEAPON_ORDER = ("pistol", "shotgun", "smg", "rifle", "revolver", "combat", "lmg", "sniper")

WEAPONS: Dict[str, WeaponSpec] = {
    "pistol": WeaponSpec(
        key="pistol", name="Pistole", damage=25, fire_rate=4.5, mag_size=12, reload_time=1.0,
        bullet_speed=1100, spread=1.2, pellets=1, pierce=0, range=800, knockback=120, shake=1.5,
        auto=False, max_reserve=None, pack=0, unlock_wave=1, color=(70, 70, 75), length=18,
    ),
    "shotgun": WeaponSpec(
        key="shotgun", name="Brokovnice", damage=16, fire_rate=1.3, mag_size=6, reload_time=1.9,
        bullet_speed=1000, spread=9, pellets=8, pierce=0, range=520, knockback=90, shake=6,
        auto=False, max_reserve=48, pack=12, unlock_wave=2, color=(110, 75, 45), length=28, price=350,
    ),
    "smg": WeaponSpec(
        key="smg", name="Samopal", damage=15, fire_rate=12, mag_size=32, reload_time=1.7,
        bullet_speed=1200, spread=4, pellets=1, pierce=0, range=800, knockback=60, shake=1.2,
        auto=True, max_reserve=256, pack=64, unlock_wave=3, color=(50, 55, 60), length=24, price=600,
    ),
    "rifle": WeaponSpec(
        key="rifle", name="Útočná puška", damage=38, fire_rate=8, mag_size=30, reload_time=1.8,
        bullet_speed=1400, spread=2, pellets=1, pierce=1, range=1300, knockback=150, shake=2.5,
        auto=True, max_reserve=210, pack=60, unlock_wave=4, color=(40, 45, 40), length=32, price=800,
    ),
    "revolver": WeaponSpec(
        key="revolver", name="Revolver", damage=70, fire_rate=2.2, mag_size=6, reload_time=1.8,
        bullet_speed=1300, spread=0.8, pellets=1, pierce=0, range=1000, knockback=220, shake=3.5,
        auto=False, max_reserve=60, pack=18, unlock_wave=5, color=(150, 150, 156), length=20, price=400,
    ),
    "combat": WeaponSpec(
        key="combat", name="Bojová brokovnice", damage=12, fire_rate=3.2, mag_size=8, reload_time=2.2,
        bullet_speed=1000, spread=8, pellets=6, pierce=0, range=480, knockback=70, shake=4,
        auto=True, max_reserve=64, pack=16, unlock_wave=6, color=(92, 62, 42), length=30, price=750,
    ),
    "lmg": WeaponSpec(
        key="lmg", name="Kulomet", damage=20, fire_rate=11, mag_size=100, reload_time=4.0,
        bullet_speed=1250, spread=5, pellets=1, pierce=0, range=850, knockback=70, shake=1.6,
        auto=True, max_reserve=400, pack=100, unlock_wave=7, color=(46, 62, 52), length=34, price=1100,
    ),
    "sniper": WeaponSpec(
        key="sniper", name="Odstřelovačka", damage=150, fire_rate=1.0, mag_size=5, reload_time=2.4,
        bullet_speed=2200, spread=0.2, pellets=1, pierce=3, range=2400, knockback=300, shake=5,
        auto=False, max_reserve=40, pack=10, unlock_wave=8, color=(34, 40, 44), length=38, price=950,
    ),
}

SWITCH_DELAY = 0.2


class Weapon:
    """Stav jedné zbraně v rukou hráče."""

    def __init__(self, spec: WeaponSpec, reserve: Optional[int] = None):
        self.base = spec
        self.spec = spec  # skutečné parametry včetně přílepků
        self.attachments: Dict[str, str] = {}  # slot -> klíč přílepku
        self.mag = spec.mag_size
        if spec.infinite:
            self.reserve = 0
        else:
            self.reserve = min(spec.max_reserve, spec.pack * 2 if reserve is None else reserve)
        self.cooldown = 0.0
        self.reload_left = 0.0

    def refresh(self) -> None:
        """Přepočítá parametry podle nasazených přílepků; přebytečné náboje ze zásobníku jdou do zásoby."""
        self.spec = apply_attachments(self.base, self.attachments.values())
        if self.mag > self.spec.mag_size:
            extra = self.mag - self.spec.mag_size
            self.mag = self.spec.mag_size
            if not self.spec.infinite:
                self.reserve = min(self.spec.max_reserve, self.reserve + extra)
        self.reload_left = min(self.reload_left, self.spec.reload_time)

    def attach(self, attachment_key: str) -> Optional[str]:
        """Nasadí přílepek; vrátí klíč přílepku, který z daného slotu vypadl (nebo None)."""
        slot = ATTACHMENTS[attachment_key].slot
        previous = self.attachments.get(slot)
        self.attachments[slot] = attachment_key
        self.refresh()
        return previous

    def detach(self, slot: str) -> Optional[str]:
        key = self.attachments.pop(slot, None)
        if key:
            self.refresh()
        return key

    @property
    def reloading(self) -> bool:
        return self.reload_left > 0

    @property
    def reload_progress(self) -> float:
        if not self.reloading:
            return 0.0
        return 1.0 - self.reload_left / self.spec.reload_time

    def can_fire(self, free: bool = False) -> bool:
        return self.cooldown <= 0 and not self.reloading and (free or self.mag > 0)

    def fire(self, free: bool = False, rate: float = 1.0) -> bool:
        """free = výstřel nespotřebuje náboj, rate = násobič rychlosti střelby."""
        if not self.can_fire(free):
            return False
        if not free:
            self.mag -= 1
        self.cooldown = 1.0 / (self.spec.fire_rate * rate)
        return True

    def has_ammo(self) -> bool:
        return self.mag > 0 or self.spec.infinite or self.reserve > 0

    def start_reload(self) -> bool:
        if self.reloading or self.mag >= self.spec.mag_size:
            return False
        if not self.spec.infinite and self.reserve <= 0:
            return False
        self.reload_left = self.spec.reload_time
        return True

    def cancel_reload(self) -> None:
        self.reload_left = 0.0

    def update(self, dt: float) -> None:
        self.cooldown = max(0.0, self.cooldown - dt)
        if self.reload_left > 0:
            self.reload_left -= dt
            if self.reload_left <= 0:
                self.reload_left = 0.0
                needed = self.spec.mag_size - self.mag
                taken = needed if self.spec.infinite else min(needed, self.reserve)
                self.mag += taken
                if not self.spec.infinite:
                    self.reserve -= taken

    def add_reserve(self, amount: int) -> int:
        """Přidá munici do zásoby a vrátí, kolik se opravdu vešlo."""
        if self.spec.infinite:
            return 0
        added = max(0, min(amount, self.spec.max_reserve - self.reserve))
        self.reserve += added
        return added
