"""Jedna herní relace: hráč, zombíci, vlny, předměty a vykreslení světa."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import pygame
from pygame.math import Vector2

from . import settings as S
from . import ui
from .entities import Bullet, FloatingText, Particle, Pickup, Player, Zombie
from .sound import SoundBank
from .utils import clamp, segment_circle_t, segment_rect_t
from .waves import WaveManager
from .weapons import WEAPON_ORDER, WEAPONS
from .world import World

DEATH_DELAY = 1.8
FIRE_BUFFER = 0.15
BLOOD = (120, 18, 18)
BLOOD_DARK = (70, 10, 10)

# (titulek, podtitulek, zbývající čas, celková délka)
Banner = Tuple[str, str, float, float]


@dataclass
class Input:
    move: Vector2 = field(default_factory=Vector2)
    aim: Vector2 = field(default_factory=Vector2)  # pozice kurzoru na obrazovce
    fire_held: bool = False
    fire_pressed: bool = False
    reload: bool = False
    select: Optional[str] = None
    weapon_step: int = 0


class Session:
    def __init__(self, sound: Optional[SoundBank] = None, seed: Optional[int] = None):
        self.rng = random.Random(seed)
        self.sound = sound if sound is not None else SoundBank(enabled=False)
        self.world = World(seed)
        self.player = Player(self.world.spawn_point)
        self.zombies: List[Zombie] = []
        self.bullets: List[Bullet] = []
        self.pickups: List[Pickup] = []
        self.particles: List[Particle] = []
        self.texts: List[FloatingText] = []
        self.waves = WaveManager(self.rng)
        self.score = 0
        self.kills = 0
        self.time = 0.0
        self.dead = False
        self.death_timer = DEATH_DELAY
        self.fire_buffer = 0.0
        self.shake = 0.0
        self.hurt_flash = 0.0
        self.groan_timer = 3.0
        self.banner: Optional[Banner] = None
        self.camera = Vector2()
        self.aim_screen = Vector2(S.SCREEN_W / 2, S.SCREEN_H / 2)
        self._snap_camera()
        self._shake_offset = Vector2()
        self._hurt_overlay = pygame.Surface((S.SCREEN_W, S.SCREEN_H))
        self._hurt_overlay.fill((170, 0, 0))
        self._vignette = ui.make_vignette((S.SCREEN_W, S.SCREEN_H))
        self._danger = ui.make_vignette((S.SCREEN_W, S.SCREEN_H), color=(160, 0, 0), strength=230)

    # ---------- stav ----------
    @property
    def finished(self) -> bool:
        return self.dead and self.death_timer <= 0

    @property
    def wave_number(self) -> int:
        return self.waves.wave

    @property
    def zombies_remaining(self) -> int:
        return len(self.zombies) + len(self.waves.queue)

    def _set_banner(self, title: str, subtitle: str = "", duration: float = 2.5) -> None:
        self.banner = (title, subtitle, duration, duration)

    # ---------- hlavní update ----------
    def update(self, dt: float, inp: Input) -> None:
        self.time += dt
        self.aim_screen = Vector2(inp.aim)
        if not self.dead:
            self._update_player(dt, inp)
            self._update_waves(dt)
            self._ambient(dt)
        else:
            self.death_timer -= dt
        self._update_zombies(dt)
        self._update_bullets(dt)
        self._update_pickups(dt)
        self._update_effects(dt)
        self._update_camera(dt)

    def _update_player(self, dt: float, inp: Input) -> None:
        player = self.player
        player.update(dt)
        player.move(dt, inp.move, self.world)
        player.aim_at(inp.aim + self.camera)

        if inp.select and player.switch_to(inp.select):
            self.sound.play("reload", 0.5)
        if inp.weapon_step and player.cycle_weapon(1 if inp.weapon_step > 0 else -1):
            self.sound.play("reload", 0.5)

        weapon = player.weapon
        if inp.reload and weapon.start_reload():
            self.sound.play("reload")

        self.fire_buffer = FIRE_BUFFER if inp.fire_pressed else max(0.0, self.fire_buffer - dt)
        wants_fire = inp.fire_held if weapon.spec.auto else self.fire_buffer > 0
        if not wants_fire or weapon.reloading:
            return
        if weapon.mag <= 0:
            if weapon.start_reload():
                self.sound.play("reload")
            elif inp.fire_pressed:
                self.sound.play("empty")
        elif weapon.can_fire():
            self.bullets.extend(player.shoot(self.rng))
            self.fire_buffer = 0.0
            self.shake = max(self.shake, weapon.spec.shake)
            self.sound.play(weapon.spec.key)
            self._spawn_casing()

    def _spawn_casing(self) -> None:
        player = self.player
        d = player.direction
        perp = Vector2(-d.y, d.x)
        vel = perp * self.rng.uniform(60, 140) + d * self.rng.uniform(-20, 20)
        self.particles.append(Particle(player.pos + d * 12, vel, 0.5, (210, 170, 60), 2))

    def _update_waves(self, dt: float) -> None:
        result = self.waves.update(dt, len(self.zombies))
        if result.spawn:
            self._spawn_zombie(result.spawn)
        if result.started:
            wave = self.waves.wave
            self._set_banner(f"VLNA {wave}", f"Zombíků: {len(self.waves.queue)}")
            self.sound.play("wave")
            self._supply_drop(wave)
        if result.cleared:
            wave = self.waves.wave
            bonus = S.WAVE_CLEAR_BONUS * wave
            self.score += bonus
            healed = self.player.heal(S.WAVE_CLEAR_HEAL)
            subtitle = f"Bonus +{bonus}" + (f"   Zdraví +{int(healed)}" if healed >= 1 else "")
            self._set_banner(f"VLNA {wave} PŘEŽITA", subtitle, 3.0)
            self.sound.play("cleared")

    def _spawn_zombie(self, kind: str) -> None:
        view = pygame.Rect(int(self.camera.x), int(self.camera.y), S.SCREEN_W, S.SCREEN_H)
        pos = self.world.spawn_position(self.player.pos, view)
        self.zombies.append(Zombie(kind, pos, self.waves.wave, self.rng))

    def _supply_drop(self, wave: int) -> None:
        """Na začátku každé vlny se objeví zásobovací bedna; v dalších vlnách odemyká zbraně."""
        player = self.player
        pos = self.world.random_free_point(player.pos, 250, 700)
        unlock = next((k for k in WEAPON_ORDER if WEAPONS[k].unlock_wave == wave and k not in player.weapons), None)
        if unlock:
            pickup = Pickup("weapon", pos, unlock, life=45, beacon=True)
        elif player.hp < player.max_hp * 0.6:
            pickup = Pickup("health", pos, life=45, beacon=True)
        elif player.needs_ammo():
            pickup = Pickup("ammo", pos, life=45, beacon=True)
        else:
            pickup = Pickup("health", pos, life=45, beacon=True)
        self.pickups.append(pickup)

    def _ambient(self, dt: float) -> None:
        self.groan_timer -= dt
        if self.groan_timer <= 0:
            self.groan_timer = self.rng.uniform(2.5, 6.0)
            if self.zombies:
                self.sound.play("groan", 0.6)

    # ---------- zombíci a kulky ----------
    def _update_zombies(self, dt: float) -> None:
        for zombie in self.zombies:
            damage = zombie.update(dt, self.player, self.world, self.zombies)
            if damage and self.player.take_damage(damage):
                self._on_player_hurt()

    def _on_player_hurt(self) -> None:
        self.hurt_flash = 0.3
        self.shake = max(self.shake, 7)
        self.sound.play("hurt")
        self._blood(self.player.pos, Vector2(0, 0), 8, spread=True)
        if not self.player.alive and not self.dead:
            self.dead = True
            self.death_timer = DEATH_DELAY
            self.banner = None
            self.sound.play("death")
            self.world.add_decal(self.player.pos, 26, BLOOD)

    def _update_bullets(self, dt: float) -> None:
        for bullet in self.bullets:
            bullet.update(dt)
            self._bullet_collisions(bullet)
        self.bullets = [b for b in self.bullets if b.alive]
        self.zombies = [z for z in self.zombies if not z.dead]

    def _bullet_collisions(self, bullet: Bullet) -> None:
        a, b = bullet.prev, bullet.pos
        if not (0 <= b.x <= self.world.width and 0 <= b.y <= self.world.height):
            bullet.alive = False
            return
        wall_t = 2.0
        box = pygame.Rect(int(min(a.x, b.x)) - 1, int(min(a.y, b.y)) - 1, int(abs(b.x - a.x)) + 3, int(abs(b.y - a.y)) + 3)
        for index in box.collidelistall(self.world.obstacles):
            t = segment_rect_t(a, b, self.world.obstacles[index])
            if t is not None and t < wall_t:
                wall_t = t

        hits = []
        for zombie in self.zombies:
            if zombie.dead or zombie.id in bullet.hit_ids:
                continue
            t = segment_circle_t(a, b, zombie.pos, zombie.radius)
            if t is not None and t <= wall_t:
                hits.append((t, zombie))
        hits.sort(key=lambda item: item[0])

        for t, zombie in hits:
            bullet.hit_ids.add(zombie.id)
            self._hit_zombie(zombie, bullet, a + (b - a) * t)
            if bullet.pierce_left <= 0:
                bullet.alive = False
                return
            bullet.pierce_left -= 1

        if wall_t <= 1.0:
            bullet.alive = False
            self._sparks(a + (b - a) * wall_t)

    def _hit_zombie(self, zombie: Zombie, bullet: Bullet, point: Vector2) -> None:
        direction = bullet.vel.normalize() if bullet.vel.length_squared() else Vector2(1, 0)
        killed = zombie.take_damage(bullet.damage, direction * bullet.knockback)
        self._blood(point, direction, 3)
        self.sound.play("hit")
        if killed:
            self._on_kill(zombie)

    def _on_kill(self, zombie: Zombie) -> None:
        self.score += zombie.spec.score
        self.kills += 1
        self.world.add_decal(zombie.pos, zombie.radius, BLOOD if zombie.spec.key != "brute" else BLOOD_DARK)
        self._blood(zombie.pos, Vector2(0, 0), 10 + zombie.radius // 2, spread=True)
        self.texts.append(FloatingText(zombie.pos + Vector2(0, -zombie.radius), f"+{zombie.spec.score}", (255, 230, 120)))
        self.sound.play("zombie_die")
        if zombie.spec.key == "brute":
            self.shake = max(self.shake, 4)
        self._maybe_drop(zombie)

    def _maybe_drop(self, zombie: Zombie) -> None:
        player = self.player
        boost = 2.0 if zombie.spec.key == "brute" else 1.0
        roll = self.rng.random()
        health_p = (0.05 + 0.08 * (1 - player.hp / player.max_hp)) * boost
        ammo_p = (0.11 if player.needs_ammo() else 0.0) * boost
        weapon_p = 0.04 * boost
        if roll < health_p:
            self.pickups.append(Pickup("health", zombie.pos))
        elif roll < health_p + ammo_p:
            self.pickups.append(Pickup("ammo", zombie.pos))
        elif roll < health_p + ammo_p + weapon_p:
            options = [k for k in WEAPON_ORDER if k not in player.weapons and WEAPONS[k].unlock_wave <= self.waves.wave]
            if options:
                self.pickups.append(Pickup("weapon", zombie.pos, self.rng.choice(options)))

    # ---------- předměty a efekty ----------
    def _update_pickups(self, dt: float) -> None:
        player = self.player
        remaining = []
        for pickup in self.pickups:
            pickup.update(dt)
            if pickup.expired:
                continue
            if not self.dead and player.pos.distance_to(pickup.pos) <= player.radius + pickup.radius and self._collect(pickup):
                continue
            remaining.append(pickup)
        self.pickups = remaining

    def _collect(self, pickup: Pickup) -> bool:
        """Vrátí True, pokud byl předmět sebrán (jinak zůstává ležet)."""
        player = self.player
        label = None
        if pickup.kind == "health":
            healed = player.heal(S.HEALTH_PACK_HEAL)
            if healed < 1:
                return False
            label = f"+{int(healed)} zdraví"
        elif pickup.kind == "ammo":
            if not player.needs_ammo():
                return False
            player.add_ammo()
            label = "+ munice"
        else:
            result = player.give_weapon(pickup.weapon_key)
            name = WEAPONS[pickup.weapon_key].name
            label = f"{name}!" if result == "weapon" else f"+ munice ({name})"
        self.texts.append(FloatingText(player.pos + Vector2(0, -28), label, pickup.color, 1.2))
        self.sound.play("pickup")
        return True

    def _blood(self, pos: Vector2, direction: Vector2, count: int, spread: bool = False) -> None:
        rng = self.rng
        for _ in range(count):
            if spread or direction.length_squared() == 0:
                vel = Vector2(rng.uniform(-1, 1), rng.uniform(-1, 1)) * rng.uniform(40, 220)
            else:
                vel = direction.rotate(rng.uniform(-35, 35)) * rng.uniform(60, 260)
            self.particles.append(Particle(pos, vel, rng.uniform(0.25, 0.6), rng.choice((BLOOD, (150, 25, 25), BLOOD_DARK)), rng.uniform(2, 4)))

    def _sparks(self, pos: Vector2) -> None:
        for _ in range(4):
            vel = Vector2(self.rng.uniform(-1, 1), self.rng.uniform(-1, 1)) * self.rng.uniform(40, 160)
            self.particles.append(Particle(pos, vel, 0.2, (255, 220, 120), 2))

    def _update_effects(self, dt: float) -> None:
        for particle in self.particles:
            particle.update(dt)
        self.particles = [p for p in self.particles if p.life > 0]
        for text in self.texts:
            text.update(dt)
        self.texts = [t for t in self.texts if t.life > 0]
        self.hurt_flash = max(0.0, self.hurt_flash - dt)
        self.shake = max(0.0, self.shake - 28 * dt)
        angle = self.rng.uniform(0, math.tau)
        self._shake_offset = Vector2(math.cos(angle), math.sin(angle)) * self.shake
        if self.banner:
            title, subtitle, remaining, total = self.banner
            remaining -= dt
            self.banner = (title, subtitle, remaining, total) if remaining > 0 else None

    # ---------- kamera ----------
    def _camera_target(self) -> Vector2:
        center = Vector2(S.SCREEN_W / 2, S.SCREEN_H / 2)
        target = self.player.pos - center + (self.aim_screen - center) * 0.12
        return Vector2(
            clamp(target.x, 0, self.world.width - S.SCREEN_W),
            clamp(target.y, 0, self.world.height - S.SCREEN_H),
        )

    def _snap_camera(self) -> None:
        self.camera = self._camera_target()

    def _update_camera(self, dt: float) -> None:
        self.camera += (self._camera_target() - self.camera) * min(1.0, 10 * dt)

    # ---------- vykreslení ----------
    def draw(self, surface: pygame.Surface) -> None:
        cam = self.camera + self._shake_offset
        cam.x = clamp(cam.x, 0, self.world.width - S.SCREEN_W)
        cam.y = clamp(cam.y, 0, self.world.height - S.SCREEN_H)
        cam = Vector2(int(cam.x), int(cam.y))
        view = pygame.Rect(int(cam.x), int(cam.y), S.SCREEN_W, S.SCREEN_H)
        visible = view.inflate(120, 120)

        surface.blit(self.world.ground, (0, 0), view)
        for pickup in self.pickups:
            if visible.collidepoint(pickup.pos):
                pickup.draw(surface, cam)
        for zombie in self.zombies:
            if visible.collidepoint(zombie.pos):
                zombie.draw(surface, cam)
        if not self.dead:
            self.player.draw(surface, cam)
        for bullet in self.bullets:
            bullet.draw(surface, cam)
        for particle in self.particles:
            if visible.collidepoint(particle.pos):
                particle.draw(surface, cam)
        for text in self.texts:
            text.draw(surface, cam)

        surface.blit(self._vignette, (0, 0))
        if self.player.alive and self.player.hp < 35:
            pulse = 0.5 + 0.5 * math.sin(self.time * 6)
            self._danger.set_alpha(int(120 + 135 * pulse))
            surface.blit(self._danger, (0, 0))
        if self.hurt_flash > 0:
            self._hurt_overlay.set_alpha(int(110 * self.hurt_flash / 0.3))
            surface.blit(self._hurt_overlay, (0, 0))
