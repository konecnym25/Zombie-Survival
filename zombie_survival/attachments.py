"""Přílepky na zbraně: tři sloty (optika, zásobník, hlaveň), v každém jedna ze dvou variant."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Iterable, Mapping

SLOTS = ("optic", "mag", "barrel")
SLOT_TITLES = {"optic": "Optika", "mag": "Zásobník", "barrel": "Hlaveň"}


@dataclass(frozen=True)
class AttachmentSpec:
    key: str
    name: str
    slot: str
    desc: str
    price: int
    mods: Mapping[str, float]  # násobiče parametrů zbraně (název pole WeaponSpec -> násobič)


ATTACHMENTS: Dict[str, AttachmentSpec] = {
    "collimator": AttachmentSpec("collimator", "Kolimátor", "optic", "Rozptyl -30 %", 150, {"spread": 0.7}),
    "scope": AttachmentSpec("scope", "Optika", "optic", "Rozptyl -50 %, dostřel +30 %", 350, {"spread": 0.5, "range": 1.3}),
    "extmag": AttachmentSpec("extmag", "Zvětšený zásobník", "mag", "Zásobník +50 %", 200, {"mag_size": 1.5}),
    "speedloader": AttachmentSpec("speedloader", "Rychlonabíječ", "mag", "Přebíjení o 40 % rychlejší", 200, {"reload_time": 0.6}),
    "heavy": AttachmentSpec("heavy", "Zesílená hlaveň", "barrel", "Damage +25 %, dostřel +15 %", 300, {"damage": 1.25, "range": 1.15}),
    "compensator": AttachmentSpec("compensator", "Kompenzátor", "barrel", "Rozptyl -30 %, menší otřes", 180, {"spread": 0.7, "shake": 0.5}),
}

ATTACHMENT_ORDER = tuple(ATTACHMENTS)


def apply_attachments(base, keys: Iterable[str]):
    """Vrátí WeaponSpec s upravenými parametry podle nasazených přílepků."""
    changes: Dict[str, float] = {}
    for key in keys:
        spec = ATTACHMENTS.get(key)
        if spec is None:
            continue
        for field_name, factor in spec.mods.items():
            changes[field_name] = changes.get(field_name, getattr(base, field_name)) * factor
    if "mag_size" in changes:
        changes["mag_size"] = max(1, int(round(changes["mag_size"])))
    return replace(base, **changes) if changes else base
