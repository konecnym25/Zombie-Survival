"""Převod stavu hry na zprávu pro klienty (hostitel) a zpět na objekty (klient)."""
from __future__ import annotations

from typing import Dict

from pygame.math import Vector2

from .attachments import ATTACHMENTS
from .entities import Barrel, Bullet, Grenade, Pickup, Zombie
from .weapons import WEAPONS, Weapon


def _r(value: float) -> float:
    return round(value, 1)


def build_snapshot(session) -> dict:
    """Stav hry pro klienty. Zároveň odebere nashromážděné události (zvuky, krev, výbuchy)."""
    players = []
    for p in session.players:
        weapon = p.weapon
        players.append([
            p.pid, _r(p.pos.x), _r(p.pos.y), round(p.angle, 2), _r(p.hp), p.current,
            round(weapon.reload_progress, 2), p.grenades, p.kills, int(p.connected), int(p.muzzle > 0),
            [[key, w.mag, w.reserve, w.attachments] for key, w in p.weapons.items()],
            p.cash, p.backpack,
        ])
    banner = session.banner
    effects = session.effects
    events, session.events = session.events, []
    return {
        "t": "s",
        "sc": session.score, "k": session.kills, "w": session.waves.wave, "rem": session.zombies_remaining,
        "over": int(session.dead), "fin": int(session.finished),
        "ban": [banner[0], banner[1], round(banner[2], 2), banner[3], list(banner[4])] if banner else None,
        "fx": [effects.key or "", round(effects.remaining, 1), round(effects.countdown, 1)],
        "p": players,
        "z": [
            [z.id, z.spec.key, _r(z.pos.x), _r(z.pos.y), round(z.angle, 2), _r(z.hp), _r(z.max_hp),
             int(z.swing > 0), int(z.flash > 0)]
            for z in session.zombies
        ],
        "b": [[_r(b.pos.x), _r(b.pos.y), round(b.vel.x), round(b.vel.y)] for b in session.bullets],
        "pk": [[p.id, p.kind, _r(p.pos.x), _r(p.pos.y), p.weapon_key or "", _r(p.life), int(p.beacon)] for p in session.pickups],
        "br": [[b.id, _r(b.pos.x), _r(b.pos.y), _r(b.hp), int(b.flash > 0)] for b in session.barrels],
        "g": [[_r(g.pos.x), _r(g.pos.y), round(g.fuse, 2), g.owner] for g in session.grenades],
        "ev": events,
    }


def apply_snapshot(session, data: dict) -> None:
    """Přepíše stav klientské relace tím, co poslal hostitel."""
    session.score = data["sc"]
    session.kills = data["k"]
    session.waves.wave = data["w"]
    session.remote_remaining = data["rem"]
    session.dead = bool(data["over"])
    session.remote_finished = bool(data["fin"])
    banner = data.get("ban")
    session.banner = (banner[0], banner[1], banner[2], banner[3], tuple(banner[4])) if banner else None
    key, remaining, countdown = data["fx"]
    session.effects.key = key or None
    session.effects.remaining = remaining
    session.effects.countdown = countdown

    for entry in data["p"]:
        player = session.player_by_id(entry[0])
        if player is None:
            continue
        pid, x, y, angle, hp, current, progress, grenades, kills, connected, muzzle, weapons, cash, backpack = entry
        moved = player.pos.distance_to((x, y))
        player.walk_phase += moved / 16
        player.pos.update(x, y)
        player.angle = angle
        player.hp = hp
        player.grenades = grenades
        player.kills = kills
        player.cash = cash
        player.backpack = {k: int(v) for k, v in backpack.items() if k in ATTACHMENTS}
        player.connected = bool(connected)
        player.muzzle = 0.06 if muzzle else 0.0
        owned: Dict[str, Weapon] = {}
        for weapon_key, mag, reserve, attachments in weapons:
            if weapon_key not in WEAPONS:
                continue
            weapon = player.weapons.get(weapon_key) or Weapon(WEAPONS[weapon_key])
            wanted = {slot: key for slot, key in attachments.items() if key in ATTACHMENTS and ATTACHMENTS[key].slot == slot}
            if wanted != weapon.attachments:
                weapon.attachments = wanted
                weapon.refresh()
            weapon.mag, weapon.reserve = mag, reserve
            weapon.reload_left = weapon.spec.reload_time * (1 - progress) if weapon_key == current and progress > 0 else 0.0
            owned[weapon_key] = weapon
        if current in owned:
            player.weapons = owned
            player.current = current

    zombies = {z.id: z for z in session.zombies}
    session.zombies = []
    for zid, kind, x, y, angle, hp, max_hp, swing, flash in data["z"]:
        zombie = zombies.get(zid)
        if zombie is None:
            zombie = Zombie(kind, Vector2(x, y), 1, session.rng)
            zombie.id = zid
        else:
            zombie.phase += zombie.pos.distance_to((x, y)) / 14
        zombie.pos.update(x, y)
        zombie.angle = angle
        zombie.hp, zombie.max_hp = hp, max_hp
        zombie.swing = 0.25 if swing else 0.0
        zombie.flash = 0.08 if flash else 0.0
        session.zombies.append(zombie)

    bullets = []
    for x, y, vx, vy in data["b"]:
        bullet = Bullet(Vector2(x, y), Vector2(), WEAPONS["pistol"])
        bullet.vel = Vector2(vx, vy)
        bullets.append(bullet)
    session.bullets = bullets

    pickups = {p.id: p for p in session.pickups}
    session.pickups = []
    for pid, kind, x, y, weapon_key, life, beacon in data["pk"]:
        pickup = pickups.get(pid)
        if pickup is None:
            pickup = Pickup(kind, Vector2(x, y), weapon_key or None, life, bool(beacon))
            pickup.id = pid
        pickup.pos.update(x, y)
        pickup.life = life
        session.pickups.append(pickup)

    barrels = {b.id: b for b in session.barrels}
    session.barrels = []
    for bid, x, y, hp, flash in data["br"]:
        barrel = barrels.get(bid)
        if barrel is None:
            barrel = Barrel(Vector2(x, y))
            barrel.id = bid
        barrel.pos.update(x, y)
        barrel.hp = hp
        barrel.flash = 0.08 if flash else 0.0
        session.barrels.append(barrel)

    session.grenades = [Grenade(Vector2(x, y), Vector2(), owner, fuse) for x, y, fuse, owner in data["g"]]

    for event in data.get("ev", []):
        session.apply_event(event)
