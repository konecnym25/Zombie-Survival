"""Herní objekty: hráč, zombíci, kulky, předměty a efekty."""
from __future__ import annotations

import itertools
import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pygame
from pygame.math import Vector2

from . import settings as S
from . import ui
from .attachments import ATTACHMENTS
from .utils import clamp, draw_shadow, lerp_color
from .weapons import SWITCH_DELAY, WEAPON_ORDER, WEAPONS, Weapon, WeaponSpec

SKIN = (225, 185, 150)
STEER_COMMIT = 0.35  # jak dlouho zombík drží zvolený směr objezdu
DETOUR_MEMORY = 1.5  # jak dlouho si pamatuje stranu objezdu po posledním střetu s překážkou


class Bullet:
    def __init__(self, pos: Vector2, direction: Vector2, spec: WeaponSpec, speed_factor: float = 1.0,
                 damage_mult: float = 1.0, owner: int = 0):
        self.pos = Vector2(pos)
        self.prev = Vector2(pos)
        self.vel = direction * spec.bullet_speed * speed_factor
        self.damage = spec.damage * damage_mult
        self.knockback = spec.knockback
        self.pierce_left = spec.pierce
        self.dist_left = spec.range
        self.owner = owner
        self.hit_ids: set = set()
        self.alive = True

    def update(self, dt: float) -> None:
        self.prev = Vector2(self.pos)
        step = self.vel * dt
        self.pos += step
        self.dist_left -= step.length()
        if self.dist_left <= 0:
            self.alive = False

    def draw(self, surface, cam: Vector2) -> None:
        if self.vel.length_squared() == 0:
            return
        tail = self.pos - self.vel.normalize() * 22
        pygame.draw.line(surface, (255, 215, 110), tail - cam, self.pos - cam, 3)
        pygame.draw.line(surface, (255, 250, 220), self.pos - self.vel.normalize() * 8 - cam, self.pos - cam, 2)


PLAYER_COLORS = ((58, 104, 150), (176, 72, 62), (68, 150, 84), (196, 160, 54))


class Player:
    def __init__(self, pos: Vector2, pid: int = 0, name: str = ""):
        self.pos = Vector2(pos)
        self.pid = pid
        self.name = name
        self.color = PLAYER_COLORS[pid % len(PLAYER_COLORS)]
        self.radius = S.PLAYER_RADIUS
        self.max_hp = S.PLAYER_MAX_HP
        self.hp = float(self.max_hp)
        self.angle = 0.0
        self.weapons = {"pistol": Weapon(WEAPONS["pistol"])}
        self.current = "pistol"
        self.grenades = S.GRENADE_START
        self.cash = 0
        self.backpack: Dict[str, int] = {}  # přílepky, které nejsou nasazené (klíč -> počet)
        self.kills = 0
        self.connected = True
        self.fire_buffer = 0.0
        self.throw_cooldown = 0.0
        self.hit_timer = 0.0
        self.flash = 0.0
        self.muzzle = 0.0
        self.walk_phase = 0.0

    @property
    def weapon(self) -> Weapon:
        return self.weapons[self.current]

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def direction(self) -> Vector2:
        return Vector2(math.cos(self.angle), math.sin(self.angle))

    def update(self, dt: float) -> None:
        self.hit_timer = max(0.0, self.hit_timer - dt)
        self.flash = max(0.0, self.flash - dt)
        self.muzzle = max(0.0, self.muzzle - dt)
        self.throw_cooldown = max(0.0, self.throw_cooldown - dt)
        self.weapon.update(dt)

    def move(self, dt: float, direction: Vector2, world, speed_mult: float = 1.0) -> None:
        if direction.length_squared() > 0:
            self.pos += direction.normalize() * S.PLAYER_SPEED * speed_mult * dt
            self.walk_phase += dt * 11 * speed_mult
        world.resolve_circle(self.pos, self.radius)

    def aim_at(self, target: Vector2) -> None:
        delta = target - self.pos
        if delta.length_squared() > 1e-6:
            self.angle = math.atan2(delta.y, delta.x)

    def switch_to(self, key: str) -> bool:
        if key == self.current or key not in self.weapons:
            return False
        self.weapon.cancel_reload()
        self.current = key
        self.weapon.cooldown = max(self.weapon.cooldown, SWITCH_DELAY)
        return True

    def cycle_weapon(self, step: int) -> bool:
        owned = [key for key in WEAPON_ORDER if key in self.weapons]
        index = owned.index(self.current)
        return self.switch_to(owned[(index + step) % len(owned)])

    def shoot(self, rng: random.Random, damage_mult: float = 1.0, free: bool = False, rate: float = 1.0) -> List[Bullet]:
        weapon = self.weapon
        if not weapon.fire(free, rate):
            return []
        spec = weapon.spec
        bullets = []
        for _ in range(spec.pellets):
            angle = self.angle + math.radians(rng.uniform(-spec.spread, spec.spread))
            direction = Vector2(math.cos(angle), math.sin(angle))
            speed = rng.uniform(0.92, 1.08) if spec.pellets > 1 else 1.0
            bullets.append(Bullet(self.pos + direction * self.radius, direction, spec, speed, damage_mult, self.pid))
        self.muzzle = 0.06
        return bullets

    def take_damage(self, amount: float) -> bool:
        if not self.alive or self.hit_timer > 0:
            return False
        self.hp = max(0.0, self.hp - amount)
        self.hit_timer = S.PLAYER_HIT_COOLDOWN
        self.flash = 0.15
        return True

    def heal(self, amount: float) -> float:
        before = self.hp
        self.hp = min(float(self.max_hp), self.hp + amount)
        return self.hp - before

    def give_weapon(self, key: str) -> str:
        """Vrátí 'weapon' při nové zbrani, jinak 'ammo' (zbraň už hráč má)."""
        spec = WEAPONS[key]
        if key in self.weapons:
            self.weapons[key].add_reserve(spec.pack)
            return "ammo"
        self.weapons[key] = Weapon(spec)
        self.switch_to(key)
        return "weapon"

    def add_ammo(self) -> int:
        """Doplní munici všem vlastněným zbraním, vrátí celkový počet nábojů."""
        return sum(w.add_reserve(w.spec.pack) for w in self.weapons.values())

    def needs_ammo(self) -> bool:
        return any(not w.spec.infinite and w.reserve < w.spec.max_reserve for w in self.weapons.values())

    def add_grenades(self, amount: int = S.GRENADE_PACK) -> int:
        added = max(0, min(amount, S.GRENADE_MAX - self.grenades))
        self.grenades += added
        return added

    def add_attachment(self, key: str) -> None:
        self.backpack[key] = self.backpack.get(key, 0) + 1

    def equip(self, attachment_key: str, weapon_key: str) -> bool:
        """Nasadí přílepek z batohu na zbraň; dosavadní přílepek ve stejném slotu se vrátí do batohu."""
        weapon = self.weapons.get(weapon_key)
        if weapon is None or attachment_key not in ATTACHMENTS or self.backpack.get(attachment_key, 0) <= 0:
            return False
        self.backpack[attachment_key] -= 1
        if self.backpack[attachment_key] == 0:
            del self.backpack[attachment_key]
        previous = weapon.attach(attachment_key)
        if previous:
            self.add_attachment(previous)
        return True

    def unequip(self, weapon_key: str, slot: str) -> bool:
        weapon = self.weapons.get(weapon_key)
        if weapon is None or slot not in weapon.attachments:
            return False
        self.add_attachment(weapon.detach(slot))
        return True

    def revive(self, hp: float) -> None:
        self.hp = min(float(self.max_hp), hp)
        self.hit_timer = 1.5

    def draw(self, surface, cam: Vector2) -> None:
        pos = self.pos - cam
        center = (int(pos.x), int(pos.y))
        draw_shadow(surface, center, self.radius)
        d = self.direction
        perp = Vector2(-d.y, d.x)
        spec = self.weapon.spec
        stride = math.sin(self.walk_phase) * 6
        for side in (-1, 1):
            foot = pos + perp * side * 8 + d * stride * side
            pygame.draw.circle(surface, (30, 30, 34), foot, 6)
        body = lerp_color(self.color, (255, 140, 130), self.flash / 0.15) if self.flash > 0 else self.color
        outline = tuple(max(0, c - 28) for c in self.color)
        pygame.draw.circle(surface, body, center, self.radius)
        pygame.draw.circle(surface, outline, center, self.radius, 2)
        muzzle = pos + d * (10 + spec.length)
        for side in (-1, 1):
            hand = pos + d * (12 if side < 0 else spec.length - 4) + perp * (side * 3)
            pygame.draw.line(surface, SKIN, pos + perp * side * 11, hand, 6)
        pygame.draw.line(surface, spec.color, pos + d * 8, muzzle, 7)
        if "optic" in self.weapon.attachments:
            pygame.draw.line(surface, (20, 20, 24), pos + d * (spec.length * 0.35) + perp * 1, pos + d * (spec.length * 0.7) + perp * 1, 3)
        if "barrel" in self.weapon.attachments:
            pygame.draw.line(surface, (200, 200, 205), muzzle - d * 2, muzzle + d * 3, 8)
        pygame.draw.circle(surface, (40, 40, 44), center, 10)
        pygame.draw.circle(surface, SKIN, pos + d * 2, 7)
        if self.muzzle > 0:
            flame = [muzzle + d * 16, muzzle + perp * 7, muzzle - d * 3, muzzle - perp * 7]
            pygame.draw.polygon(surface, (255, 220, 100), flame)
            pygame.draw.circle(surface, (255, 250, 220), muzzle + d * 3, 4)


@dataclass(frozen=True)
class ZombieSpec:
    key: str
    hp: float
    speed: float
    radius: int
    damage: float
    score: int
    attack_cooldown: float
    body: Tuple[int, int, int]
    head: Tuple[int, int, int]


ZOMBIE_TYPES = {
    "normal": ZombieSpec("normal", 50, 95, 15, 10, 10, 0.9, (84, 128, 78), (118, 168, 104)),
    "runner": ZombieSpec("runner", 30, 165, 13, 8, 15, 0.7, (138, 160, 84), (176, 196, 120)),
    "brute": ZombieSpec("brute", 200, 62, 22, 22, 40, 1.2, (108, 70, 96), (146, 104, 126)),
}

_zombie_ids = itertools.count(1)


class Zombie:
    def __init__(self, kind: str, pos: Vector2, wave: int, rng: Optional[random.Random] = None):
        rng = rng or random
        spec = ZOMBIE_TYPES[kind]
        self.spec = spec
        self.id = next(_zombie_ids)
        self.pos = Vector2(pos)
        self.radius = spec.radius
        steps = max(0, wave - 1)
        self.max_hp = spec.hp * (1 + 0.07 * steps)
        self.hp = self.max_hp
        self.speed = spec.speed * min(1.35, 1 + 0.02 * steps) * rng.uniform(0.9, 1.1)
        self.damage = spec.damage * (1 + 0.03 * steps)
        self.side = rng.choice((-1, 1))
        self.phase = rng.uniform(0, math.tau)
        self.angle = 0.0
        self.attack_timer = 0.0
        self.swing = 0.0
        self.flash = 0.0
        self.knock = Vector2()
        self.steer_dir = Vector2()
        self.steer_time = 0.0
        self.detour_time = 0.0
        self.dead = False

    def take_damage(self, amount: float, impulse: Vector2) -> bool:
        """Vrátí True, pokud zombík právě zemřel."""
        if self.dead:
            return False
        self.hp -= amount
        self.flash = 0.08
        self.knock += impulse / max(1.0, self.radius / 15)
        if self.knock.length() > 320:
            self.knock.scale_to_length(320)
        if self.hp <= 0:
            self.dead = True
            return True
        return False

    def _walk_direction(self, direction: Vector2, world) -> Vector2:
        """Přímo k hráči; když překážka stojí v cestě, zvolí stranu objezdu a drží se jí."""
        probe = self.radius + 22
        if self.steer_time > 0:
            if not world.blocked_point(self.pos + self.steer_dir * probe):
                return self.steer_dir
            self.steer_time = 0.0
        if not world.blocked_point(self.pos + direction * probe):
            return direction
        if self.detour_time <= 0:  # nový objezd: vybrat kratší stranu, jinak zůstat u staré
            self.side = world.shorter_side(self.pos, direction, self.radius, self.side)
        self.detour_time = DETOUR_MEMORY
        self.steer_dir, self.side = world.steer(self.pos, direction, self.radius, self.side)
        self.steer_time = STEER_COMMIT
        return self.steer_dir

    def update(self, dt: float, player: Player, world, zombies: List["Zombie"]) -> float:
        """Posune zombíka k hráči. Vrátí poškození, které právě způsobil (0 = žádné)."""
        self.flash = max(0.0, self.flash - dt)
        self.attack_timer = max(0.0, self.attack_timer - dt)
        self.swing = max(0.0, self.swing - dt)
        self.steer_time = max(0.0, self.steer_time - dt)
        self.detour_time = max(0.0, self.detour_time - dt)

        to_player = player.pos - self.pos
        dist = to_player.length()
        direction = to_player / dist if dist > 1e-6 else Vector2(1, 0)
        self.angle = math.atan2(direction.y, direction.x)
        reach = self.radius + player.radius

        vel = Vector2()
        if dist > reach + 2:
            vel = self._walk_direction(direction, world) * self.speed
            self.phase += dt * self.speed / 14

        sep = Vector2()
        for other in zombies:
            if other is self:
                continue
            dx = self.pos.x - other.pos.x
            dy = self.pos.y - other.pos.y
            min_dist = self.radius + other.radius
            if dx > min_dist or dx < -min_dist or dy > min_dist or dy < -min_dist:
                continue
            d2 = dx * dx + dy * dy
            if 0 < d2 < min_dist * min_dist:
                d = math.sqrt(d2)
                push = (min_dist - d) / min_dist
                sep.x += dx / d * push
                sep.y += dy / d * push
            elif d2 == 0:
                sep.x += 0.5 if self.id % 2 else -0.5
        vel += sep * 170
        vel += self.knock
        self.knock *= max(0.0, 1.0 - 9.0 * dt)

        self.pos += vel * dt
        world.resolve_circle(self.pos, self.radius)
        away = self.pos - player.pos
        gap = away.length()
        if 0 < gap < reach:
            self.pos = player.pos + away / gap * reach

        if player.alive and dist <= reach + 6 and self.attack_timer <= 0:
            self.attack_timer = self.spec.attack_cooldown
            self.swing = 0.25
            return self.damage
        return 0.0

    def idle_walk(self, dt: float, velocity: Vector2) -> None:
        """Pomalá chůze bez AI (používá se na pozadí menu)."""
        self.pos += velocity * dt
        self.phase += dt * velocity.length() / 14
        self.angle = math.atan2(velocity.y, velocity.x)

    def draw(self, surface, cam: Vector2) -> None:
        pos = self.pos - cam
        center = (int(pos.x), int(pos.y))
        r = self.radius
        draw_shadow(surface, center, r)
        d = Vector2(math.cos(self.angle), math.sin(self.angle))
        perp = Vector2(-d.y, d.x)
        body, head = self.spec.body, self.spec.head
        if self.flash > 0:
            body, head = lerp_color(body, (255, 255, 255), 0.7), lerp_color(head, (255, 255, 255), 0.7)
        lunge = 8 if self.swing > 0 else 0
        for side in (-1, 1):
            reach = r * 0.95 + 4 + math.sin(self.phase + side * 1.4) * 3 + lunge
            hand = pos + d * reach + perp * side * r * 0.62
            pygame.draw.line(surface, body, pos + perp * side * r * 0.5, hand, 5)
            pygame.draw.circle(surface, head, hand, 4)
        pygame.draw.circle(surface, body, center, r)
        pygame.draw.circle(surface, tuple(max(0, c - 40) for c in body), center, r, 2)
        pygame.draw.circle(surface, head, pos + d * 2, int(r * 0.58))
        for side in (-1, 1):
            pygame.draw.circle(surface, (200, 30, 30), pos + d * r * 0.45 + perp * side * r * 0.2, 2)
        if self.hp < self.max_hp:
            width = int(r * 2)
            bar = pygame.Rect(center[0] - r, center[1] - r - 10, width, 4)
            pygame.draw.rect(surface, (40, 0, 0), bar)
            pygame.draw.rect(surface, (200, 50, 40), (bar.x, bar.y, int(width * max(0.0, self.hp) / self.max_hp), 4))


class Grenade:
    radius = 7

    def __init__(self, pos: Vector2, vel: Vector2, owner: int = 0, fuse: float = S.GRENADE_FUSE):
        self.pos = Vector2(pos)
        self.vel = Vector2(vel)
        self.owner = owner
        self.fuse = fuse

    @property
    def exploded(self) -> bool:
        return self.fuse <= 0

    def update(self, dt: float, world) -> None:
        self.fuse -= dt
        step = self.vel * dt
        for axis in (0, 1):
            trial = Vector2(self.pos)
            trial[axis] += step[axis]
            if world.blocked_point(trial):
                self.vel[axis] *= -0.45
            else:
                self.pos = trial
        self.vel *= max(0.0, 1.0 - 2.4 * dt)

    def draw(self, surface, cam: Vector2) -> None:
        pos = self.pos - cam
        center = (int(pos.x), int(pos.y))
        draw_shadow(surface, center, self.radius)
        pygame.draw.circle(surface, (62, 84, 52), center, self.radius)
        pygame.draw.circle(surface, (30, 42, 28), center, self.radius, 2)
        blink = self.fuse < 0.8 and int(self.fuse * 14) % 2 == 0
        pygame.draw.circle(surface, (255, 70, 50) if blink else (150, 150, 150), (center[0], center[1] - 7), 3)


class Barrel:
    """Výbušný sud: po zničení vybuchne."""
    radius = 16

    def __init__(self, pos: Vector2):
        self.id = next(_zombie_ids)
        self.pos = Vector2(pos)
        self.hp = 30.0
        self.flash = 0.0
        self.dead = False

    def take_damage(self, amount: float, impulse: Optional[Vector2] = None) -> bool:
        """Vrátí True, pokud sud právě vybuchl."""
        if self.dead:
            return False
        self.hp -= amount
        self.flash = 0.08
        if self.hp <= 0:
            self.dead = True
            return True
        return False

    def update(self, dt: float) -> None:
        self.flash = max(0.0, self.flash - dt)

    def draw(self, surface, cam: Vector2) -> None:
        pos = self.pos - cam
        center = (int(pos.x), int(pos.y))
        r = self.radius
        draw_shadow(surface, center, r)
        body = (205, 70, 50) if self.flash <= 0 else (255, 200, 180)
        pygame.draw.circle(surface, body, center, r)
        pygame.draw.circle(surface, (110, 30, 24), center, r, 3)
        pygame.draw.circle(surface, (150, 45, 34), center, r - 6, 2)
        pygame.draw.polygon(surface, (250, 220, 60), [(center[0], center[1] - 7), (center[0] + 7, center[1] + 5), (center[0] - 7, center[1] + 5)])
        pygame.draw.polygon(surface, (30, 30, 30), [(center[0], center[1] - 7), (center[0] + 7, center[1] + 5), (center[0] - 7, center[1] + 5)], 2)


class Blast:
    """Vizuální efekt výbuchu (zvětšující se kruhy)."""

    def __init__(self, pos: Vector2, radius: float, life: float = 0.45):
        self.pos = Vector2(pos)
        self.radius = radius
        self.life = self.max_life = life

    def update(self, dt: float) -> None:
        self.life -= dt

    def draw(self, surface, cam: Vector2) -> None:
        progress = 1.0 - clamp(self.life / self.max_life, 0.0, 1.0)
        radius = int(self.radius * (0.25 + 0.75 * math.sqrt(progress)))
        size = radius * 2 + 4
        glow = pygame.Surface((size, size), pygame.SRCALPHA)
        alpha = int(190 * (1.0 - progress))
        pygame.draw.circle(glow, (255, 150, 40, alpha), (size // 2, size // 2), radius)
        pygame.draw.circle(glow, (255, 235, 150, min(255, alpha + 40)), (size // 2, size // 2), int(radius * 0.55))
        pygame.draw.circle(glow, (255, 255, 255, alpha), (size // 2, size // 2), radius, 3)
        surface.blit(glow, (self.pos.x - cam.x - size // 2, self.pos.y - cam.y - size // 2))


PICKUP_COLORS = {"health": (230, 60, 60), "ammo": (230, 200, 70), "weapon": (90, 170, 240), "grenade": (120, 170, 80)}


class Pickup:
    radius = 16

    def __init__(self, kind: str, pos: Vector2, weapon_key: Optional[str] = None, life: float = 18.0, beacon: bool = False):
        self.id = next(_zombie_ids)
        self.kind = kind
        self.pos = Vector2(pos)
        self.weapon_key = weapon_key
        self.life = life
        self.beacon = beacon
        self.age = random.uniform(0, 3)

    @property
    def color(self) -> Tuple[int, int, int]:
        return PICKUP_COLORS[self.kind]

    def update(self, dt: float) -> None:
        self.life -= dt
        self.age += dt

    @property
    def expired(self) -> bool:
        return self.life <= 0

    def draw(self, surface, cam: Vector2) -> None:
        if self.life < 4 and int(self.age * 8) % 2 == 0:
            return
        pos = self.pos - cam
        bob = math.sin(self.age * 4) * 3
        center = (int(pos.x), int(pos.y + bob))
        pulse = 22 + math.sin(self.age * 5) * 3
        glow = pygame.Surface((80, 80), pygame.SRCALPHA)
        pygame.draw.circle(glow, (*self.color, 55), (40, 40), int(pulse + 8))
        surface.blit(glow, (center[0] - 40, center[1] - 40))
        box = pygame.Rect(0, 0, 32, 28)
        box.center = center
        if self.kind == "health":
            pygame.draw.rect(surface, (240, 240, 240), box, border_radius=4)
            pygame.draw.rect(surface, (200, 40, 40), (box.centerx - 3, box.y + 4, 6, box.height - 8))
            pygame.draw.rect(surface, (200, 40, 40), (box.x + 5, box.centery - 3, box.width - 10, 6))
        elif self.kind == "ammo":
            pygame.draw.rect(surface, (84, 96, 56), box, border_radius=4)
            for i in range(3):
                pygame.draw.rect(surface, (235, 200, 80), (box.x + 5 + i * 8, box.y + 5, 5, box.height - 10))
        elif self.kind == "grenade":
            pygame.draw.rect(surface, (40, 52, 36), box, border_radius=4)
            pygame.draw.circle(surface, (96, 124, 78), (box.centerx, box.centery + 2), 8)
            pygame.draw.circle(surface, (30, 42, 28), (box.centerx, box.centery + 2), 8, 2)
            pygame.draw.rect(surface, (190, 190, 190), (box.centerx - 3, box.y + 3, 6, 5))
        else:
            spec = WEAPONS[self.weapon_key]
            pygame.draw.rect(surface, (35, 45, 60), box, border_radius=4)
            pygame.draw.line(surface, (200, 205, 215), (box.x + 5, box.centery + 3), (box.right - 5, box.centery - 3), 5)
            pygame.draw.line(surface, spec.color, (box.x + 5, box.centery + 3), (box.right - 5, box.centery - 3), 3)
        pygame.draw.rect(surface, (0, 0, 0), box, 2, border_radius=4)


class Particle:
    __slots__ = ("pos", "vel", "life", "max_life", "color", "size")

    def __init__(self, pos: Vector2, vel: Vector2, life: float, color, size: float):
        self.pos = Vector2(pos)
        self.vel = Vector2(vel)
        self.life = self.max_life = life
        self.color = color
        self.size = size

    def update(self, dt: float) -> None:
        self.life -= dt
        self.pos += self.vel * dt
        self.vel *= max(0.0, 1.0 - 4.0 * dt)

    def draw(self, surface, cam: Vector2) -> None:
        fade = clamp(self.life / self.max_life, 0.0, 1.0)
        size = max(1, int(self.size * (0.4 + 0.6 * fade)))
        pygame.draw.circle(surface, self.color, self.pos - cam, size)


class FloatingText:
    def __init__(self, pos: Vector2, text: str, color=(255, 255, 255), life: float = 0.9):
        font = ui.get_font(26, True)
        self.image = font.render(text, True, color)
        self.shadow = font.render(text, True, (0, 0, 0))
        self.pos = Vector2(pos)
        self.life = self.max_life = life

    def update(self, dt: float) -> None:
        self.life -= dt
        self.pos.y -= 38 * dt

    def draw(self, surface, cam: Vector2) -> None:
        alpha = int(255 * clamp(self.life / (self.max_life * 0.5), 0.0, 1.0))
        rect = self.image.get_rect(center=self.pos - cam)
        self.image.set_alpha(alpha)
        self.shadow.set_alpha(alpha)
        surface.blit(self.shadow, rect.move(2, 2))
        surface.blit(self.image, rect)
