"""Obchodník: katalog zboží, ceny a nákup. Logiku používá hostitel i rozhraní (to jen předem ověří, co jde koupit)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from . import settings as S
from .attachments import ATTACHMENT_ORDER, ATTACHMENTS, SLOTS
from .weapons import WEAPON_ORDER, WEAPONS

CATEGORIES = ("attachments", "weapons", "supplies")
CATEGORY_TITLES = {"attachments": "Přílepky", "weapons": "Zbraně", "supplies": "Zásoby"}

AMMO_PRICE = 80
GRENADE_PRICE = 60
MEDKIT_PRICE = 70
MEDKIT_HEAL = 50


@dataclass(frozen=True)
class Item:
    id: str
    category: str
    name: str
    desc: str
    price: int


def _build() -> Dict[str, Item]:
    items: Dict[str, Item] = {}
    for key in ATTACHMENT_ORDER:
        spec = ATTACHMENTS[key]
        items[f"att:{key}"] = Item(f"att:{key}", "attachments", spec.name, spec.desc, spec.price)
    for key in WEAPON_ORDER:
        spec = WEAPONS[key]
        if spec.price:
            desc = f"Damage {spec.damage:g} x {spec.pellets}, zásobník {spec.mag_size}"
            items[f"wpn:{key}"] = Item(f"wpn:{key}", "weapons", spec.name, desc, spec.price)
    items["sup:ammo"] = Item("sup:ammo", "supplies", "Munice", "Doplní munici všem zbraním", AMMO_PRICE)
    items["sup:grenades"] = Item("sup:grenades", "supplies", f"{S.GRENADE_PACK} granáty", "Výbušné, hází se klávesou G", GRENADE_PRICE)
    items["sup:medkit"] = Item("sup:medkit", "supplies", "Lékárnička", f"Vyléčí {MEDKIT_HEAL} zdraví", MEDKIT_PRICE)
    return items


ITEMS: Dict[str, Item] = _build()


def items_in(category: str) -> List[Item]:
    return [item for item in ITEMS.values() if item.category == category]


def check_buy(player, item_id: str, near_shop: bool) -> Optional[str]:
    """Vrátí důvod, proč nákup nejde (česky), nebo None, pokud jde provést."""
    item = ITEMS.get(item_id)
    if item is None:
        return "Neznámé zboží"
    if not near_shop:
        return "Jsi příliš daleko od obchodníka"
    if item_id.startswith("wpn:") and item_id[4:] in player.weapons:
        return "Tuto zbraň už máš"
    if item_id == "sup:ammo" and not player.needs_ammo():
        return "Munici máš plnou"
    if item_id == "sup:grenades" and player.grenades >= S.GRENADE_MAX:
        return "Neuneseš víc granátů"
    if item_id == "sup:medkit" and player.hp >= player.max_hp:
        return "Máš plné zdraví"
    if player.cash < item.price:
        return "Nemáš dost peněz"
    return None


def buy(player, item_id: str, near_shop: bool) -> Optional[str]:
    """Provede nákup. Vrátí chybovou hlášku, nebo None při úspěchu."""
    reason = check_buy(player, item_id, near_shop)
    if reason:
        return reason
    item = ITEMS[item_id]
    kind, _, key = item_id.partition(":")
    player.cash -= item.price
    if kind == "att":
        player.add_attachment(key)
    elif kind == "wpn":
        player.give_weapon(key)
    elif key == "ammo":
        player.add_ammo()
    elif key == "grenades":
        player.add_grenades()
    else:
        player.heal(MEDKIT_HEAL)
    return None


def parse_action(action) -> Optional[Tuple]:
    """Ověří akci poslanou po síti (['buy', id], ['equip', přílepek, zbraň], ['unequip', zbraň, slot])."""
    if not isinstance(action, (list, tuple)) or not action or not all(isinstance(a, str) for a in action):
        return None
    kind = action[0]
    if kind == "buy" and len(action) == 2 and action[1] in ITEMS:
        return tuple(action)
    if kind == "equip" and len(action) == 3 and action[1] in ATTACHMENTS and action[2] in WEAPONS:
        return tuple(action)
    if kind == "unequip" and len(action) == 3 and action[1] in WEAPONS and action[2] in SLOTS:
        return tuple(action)
    return None
