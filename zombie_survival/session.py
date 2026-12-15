"""Jedna herní relace: hráči, zombíci, vlny, výbušniny, bonusy a vykreslení světa."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from itertools import chain
from typing import Dict, List, Optional, Sequence, Tuple

import pygame
from pygame.math import Vector2

from . import settings as S
from . import shop
from . import ui
from .effects import DAMAGE_MULT, EFFECTS, RATE_MULT, SPEED_MULT, EffectState
from .entities import Barrel, Blast, Bullet, FloatingText, Grenade, Particle, Pickup, Player, Zombie
from .sound import SoundBank
from .utils import clamp, segment_circle_t, segment_rect_t
from .waves import WaveManager
from .weapons import WEAPON_ORDER, WEAPONS
from .world import World

DEATH_DELAY = 1.8
FIRE_BUFFER = 0.15
THROW_COOLDOWN = 0.5
THROW_MAX_DISTANCE = 420.0
GRENADE_FRICTION = 2.4  # musí odpovídat útlumu v Grenade.update (dolet ≈ rychlost / tření)
REVIVE_HP_RATIO = 0.5
BLOOD = (120, 18, 18)
BLOOD_DARK = (70, 10, 10)
RED_BANNER = (220, 50, 40)

# (titulek, podtitulek, zbývající čas, celková délka, barva titulku)
Banner = Tuple[str, str, float, float, Tuple[int, int, int]]


@dataclass
class Input:
    move: Vector2 = field(default_factory=Vector2)
    aim: Vector2 = field(default_factory=Vector2)  # pozice kurzoru na obrazovce
    fire_held: bool = False
    fire_pressed: bool = False
    reload: bool = False
    select: Optional[str] = None
    weapon_step: int = 0
    throw: bool = False
    aim_world: Optional[Vector2] = None  # míření ve světových souřadnicích (vzdálení hráči)
    actions: List[list] = field(default_factory=list)  # nákupy a práce s přílepky (viz shop.parse_action)


class Session:
    def __init__(self, sound: Optional[SoundBank] = None, seed: Optional[int] = None,
                 names: Optional[Sequence[str]] = None, local_id: int = 0, client: bool = False):
        names = list(names) if names else [""]
        self.rng = random.Random(seed)
        self.sound = sound if sound is not None else SoundBank(enabled=False)
        self.world = World(seed)
        self.client = client  # klient jen vykresluje stav, který mu pošle hostitel
        self.record_events = False  # hostitel si zapisuje události (zvuky, krev, výbuchy) pro klienty
        self.events: List[list] = []
        self.players: List[Player] = []
        for index, name in enumerate(names):
            offset = Vector2(0, 0) if len(names) == 1 else Vector2(1, 0).rotate(index * 360 / len(names)) * 44
            self.players.append(Player(self.world.spawn_point + offset, index, name))
        self.player = self.players[local_id]
        self.multi = len(self.players) > 1
        self.zombies: List[Zombie] = []
        self.bullets: List[Bullet] = []
        self.pickups: List[Pickup] = []
        self.grenades: List[Grenade] = []
        self.barrels: List[Barrel] = []
        self.blasts: List[Blast] = []
        self.particles: List[Particle] = []
        self.texts: List[FloatingText] = []
        self.waves = WaveManager(self.rng, len(self.players))
        self.effects = EffectState()
        self.score = 0
        self.kills = 0
        self.time = 0.0
        self.dead = False  # všichni hráči jsou mrtví
        self.death_timer = DEATH_DELAY
        self.shake = 0.0
        self.hurt_flash = 0.0
        self.groan_timer = 3.0
        self.banner: Optional[Banner] = None
        self.camera = Vector2()
        self.aim_screen = Vector2(S.SCREEN_W / 2, S.SCREEN_H / 2)
        self.remote_finished = False
        self.remote_remaining = 0
        self._snap_camera()
        self._shake_offset = Vector2()
        self._hurt_overlay = pygame.Surface((S.SCREEN_W, S.SCREEN_H))
        self._hurt_overlay.fill((170, 0, 0))
        self._vignette = ui.make_vignette((S.SCREEN_W, S.SCREEN_H))
        self._danger = ui.make_vignette((S.SCREEN_W, S.SCREEN_H), color=(160, 0, 0), strength=230)
        if not client:
            self._restock_barrels()

    # ---------- stav ----------
    @property
    def finished(self) -> bool:
        if self.client:
            return self.remote_finished
        return self.dead and self.death_timer <= 0

    @property
    def wave_number(self) -> int:
        return self.waves.wave

    @property
    def zombies_remaining(self) -> int:
        if self.client:
            return self.remote_remaining
        return len(self.zombies) + len(self.waves.queue)

    def player_by_id(self, pid: int) -> Optional[Player]:
        return self.players[pid] if 0 <= pid < len(self.players) else None

    def alive_players(self) -> List[Player]:
        return [p for p in self.players if p.alive]

    def camera_focus(self) -> Player:
        """Koho kamera sleduje: vlastního hráče, a když padl, živého spoluhráče."""
        if self.player.alive:
            return self.player
        alive = self.alive_players()
        return alive[0] if alive else self.player

    def drop_player(self, pid: int) -> None:
        """Odpojený hráč zemře a už se neoživuje."""
        player = self.player_by_id(pid)
        if player is None or not player.connected:
            return
        player.connected = False
        if player.alive:
            player.hp = 0.0
            self._on_player_died(player)

    def _set_banner(self, title: str, subtitle: str = "", duration: float = 2.5, color=RED_BANNER) -> None:
        self.banner = (title, subtitle, duration, duration, color)

    # ---------- události pro síť ----------
    def _emit(self, *event) -> None:
        if self.record_events:
            self.events.append(list(event))

    def _play(self, name: str, volume: float = 1.0) -> None:
        self.sound.play(name, volume)
        self._emit("s", name, volume)

    def _decal(self, pos: Vector2, radius: float, color) -> None:
        self.world.add_decal(pos, radius, color)
        self._emit("d", round(pos.x), round(pos.y), radius, list(color))

    def _text(self, pos: Vector2, text: str, color, life: float = 0.9) -> None:
        self.texts.append(FloatingText(pos, text, color, life))
        self._emit("t", round(pos.x), round(pos.y), text, list(color), life)

    def apply_event(self, event: list) -> None:
        """Přehraje událost od hostitele (klient)."""
        kind = event[0]
        if kind == "s":
            self.sound.play(event[1], event[2])
        elif kind == "b":
            self._blood(Vector2(event[1], event[2]), Vector2(event[3], event[4]), event[5], bool(event[6]))
        elif kind == "sp":
            self._sparks(Vector2(event[1], event[2]))
        elif kind == "d":
            self.world.add_decal(Vector2(event[1], event[2]), event[3], tuple(event[4]))
        elif kind == "t":
            self.texts.append(FloatingText(Vector2(event[1], event[2]), event[3], tuple(event[4]), event[5]))
        elif kind == "ex":
            self._explosion_fx(Vector2(event[1], event[2]), event[3])
        elif kind == "hurt":
            player = self.player_by_id(event[1])
            if player is not None:
                player.flash = 0.15
            if player is self.player:
                self.hurt_flash = 0.3
                self.shake = max(self.shake, 7)

    # ---------- hlavní update ----------
    def update(self, dt: float, inp: Input, remote: Optional[Dict[int, Input]] = None) -> None:
        self.time += dt
        self.aim_screen = Vector2(inp.aim)
        if self.client:
            self.player.aim_at(inp.aim + self.camera)
            for player in self.players:
                player.flash = max(0.0, player.flash - dt)
            for pickup in self.pickups:
                pickup.update(dt)
            self._update_effects(dt)
            self._update_camera(dt)
            return
        inputs = {self.player.pid: inp}
        inputs.update(remote or {})
        if not self.dead:
            for player in self.players:
                if player.alive:
                    self._update_player(player, dt, inputs.get(player.pid) or Input())
            self._update_waves(dt)
            self._update_bonus(dt)
            self._ambient(dt)
        else:
            self.death_timer -= dt
        self._update_zombies(dt)
        self._update_grenades(dt)
        self._update_barrels(dt)
        self._update_bullets(dt)
        self._update_pickups(dt)
        self._update_effects(dt)
        self._update_camera(dt)

    def _update_player(self, player: Player, dt: float, inp: Input) -> None:
        effects = self.effects
        player.update(dt)
        player.move(dt, inp.move, self.world, SPEED_MULT if effects.active("speed") else 1.0)
        target = inp.aim_world if inp.aim_world is not None else inp.aim + self.camera
        player.aim_at(target)

        if inp.select and player.switch_to(inp.select):
            self._play("reload", 0.5)
        if inp.weapon_step and player.cycle_weapon(1 if inp.weapon_step > 0 else -1):
            self._play("reload", 0.5)
        if inp.throw:
            self._throw_grenade(player, target)
        for action in inp.actions[:8]:
            self.apply_action(player, action)

        weapon = player.weapon
        free = effects.active("ammo")
        if inp.reload and weapon.start_reload():
            self._play("reload")

        player.fire_buffer = FIRE_BUFFER if inp.fire_pressed else max(0.0, player.fire_buffer - dt)
        wants_fire = inp.fire_held if weapon.spec.auto else player.fire_buffer > 0
        if not wants_fire or weapon.reloading:
            return
        if weapon.mag <= 0 and not free:
            if weapon.start_reload():
                self._play("reload")
            elif inp.fire_pressed:
                self._play("empty")
        elif weapon.can_fire(free):
            damage = DAMAGE_MULT if effects.active("damage") else 1.0
            rate = RATE_MULT if effects.active("rapid") else 1.0
            self.bullets.extend(player.shoot(self.rng, damage, free, rate))
            player.fire_buffer = 0.0
            if player is self.player:
                self.shake = max(self.shake, weapon.spec.shake)
            self._play(weapon.spec.key)
            self._spawn_casing(player)

    def _spawn_casing(self, player: Player) -> None:
        d = player.direction
        perp = Vector2(-d.y, d.x)
        vel = perp * self.rng.uniform(60, 140) + d * self.rng.uniform(-20, 20)
        self.particles.append(Particle(player.pos + d * 12, vel, 0.5, (210, 170, 60), 2))

    def _update_bonus(self, dt: float) -> None:
        key = self.effects.update(dt, self.rng)
        if key:
            spec = EFFECTS[key]
            self._set_banner("BONUS: " + spec.name, spec.hint, 3.0, spec.color)
            self._play("bonus")

    def _update_waves(self, dt: float) -> None:
        result = self.waves.update(dt, len(self.zombies))
        if result.spawn:
            self._spawn_zombie(result.spawn)
        if result.started:
            wave = self.waves.wave
            self._set_banner(f"VLNA {wave}", f"Zombíků: {len(self.waves.queue)}")
            self._play("wave")
            self._restock_barrels()
            self._supply_drop(wave)
        if result.cleared:
            wave = self.waves.wave
            bonus = S.WAVE_CLEAR_BONUS * wave
            self.score += bonus
            local_healed = 0.0
            for player in self.alive_players():
                player.cash += S.CLEAR_CASH * wave
                healed = player.heal(S.WAVE_CLEAR_HEAL)
                if player is self.player:
                    local_healed = healed
            revived = self._revive_fallen()
            subtitle = f"Bonus +{bonus}" + (f"   Zdraví +{int(local_healed)}" if local_healed >= 1 else "")
            if revived:
                subtitle += "   Oživeni: " + ", ".join(revived)
            self._set_banner(f"VLNA {wave} PŘEŽITA", subtitle, 3.0)
            self._play("cleared")

    def _revive_fallen(self) -> List[str]:
        alive = self.alive_players()
        names = []
        for player in self.players:
            if player.alive or not player.connected or not alive:
                continue
            mate = alive[len(names) % len(alive)]
            player.pos = Vector2(mate.pos)
            player.revive(player.max_hp * REVIVE_HP_RATIO)
            names.append(player.name or f"Hráč {player.pid + 1}")
        return names

    def _view_rect(self, player: Player) -> pygame.Rect:
        if player is self.player and player.alive:
            return pygame.Rect(int(self.camera.x), int(self.camera.y), S.SCREEN_W, S.SCREEN_H)
        rect = pygame.Rect(0, 0, S.SCREEN_W, S.SCREEN_H)
        rect.center = (int(player.pos.x), int(player.pos.y))
        return rect

    def _spawn_zombie(self, kind: str) -> None:
        alive = self.alive_players() or self.players
        anchor = alive[0] if len(alive) == 1 else self.rng.choice(alive)
        others = [p.pos for p in alive if p is not anchor]
        pos = self.world.spawn_position(anchor.pos, self._view_rect(anchor), others)
        self.zombies.append(Zombie(kind, pos, self.waves.wave, self.rng))

    def _supply_drop(self, wave: int) -> None:
        """Na začátku každé vlny dostane každý hráč zásobovací bednu; v dalších vlnách odemyká zbraně."""
        for player in self.alive_players():
            pos = self.world.random_free_point(player.pos, 250, 700)
            unlock = next((k for k in WEAPON_ORDER if WEAPONS[k].unlock_wave == wave and k not in player.weapons), None)
            if unlock:
                pickup = Pickup("weapon", pos, unlock, life=45, beacon=True)
            elif player.hp < player.max_hp * 0.6:
                pickup = Pickup("health", pos, life=45, beacon=True)
            elif player.needs_ammo():
                pickup = Pickup("ammo", pos, life=45, beacon=True)
            elif player.grenades < 2:
                pickup = Pickup("grenade", pos, life=45, beacon=True)
            else:
                pickup = Pickup("health", pos, life=45, beacon=True)
            self.pickups.append(pickup)

    def _ambient(self, dt: float) -> None:
        self.groan_timer -= dt
        if self.groan_timer <= 0:
            self.groan_timer = self.rng.uniform(2.5, 6.0)
            if self.zombies:
                self._play("groan", 0.6)

    # ---------- zombíci, hráči a kulky ----------
    def _update_zombies(self, dt: float) -> None:
        candidates = self.alive_players() or self.players
        for zombie in self.zombies:
            target = candidates[0] if len(candidates) == 1 else min(candidates, key=lambda p: p.pos.distance_squared_to(zombie.pos))
            damage = zombie.update(dt, target, self.world, self.zombies)
            if damage:
                self._hurt_player(target, damage)

    def _hurt_player(self, player: Player, damage: float) -> bool:
        if self.effects.active("shield") or not player.take_damage(damage):
            return False
        self._on_player_hurt(player)
        return True

    def _on_player_hurt(self, player: Player) -> None:
        self._emit("hurt", player.pid)
        if player is self.player:
            self.hurt_flash = 0.3
            self.shake = max(self.shake, 7)
        self._play("hurt")
        self._blood(player.pos, Vector2(0, 0), 8, spread=True)
        if not player.alive:
            self._on_player_died(player)

    def _on_player_died(self, player: Player) -> None:
        self._decal(player.pos, 26, BLOOD)
        if self.alive_players():
            self._text(player.pos + Vector2(0, -30), f"{player.name or 'Hráč'} padl!", (255, 120, 100), 2.0)
            self._play("death", 0.6)
        elif not self.dead:
            self.dead = True
            self.death_timer = DEATH_DELAY
            self.banner = None
            self._play("death")

    def _update_bullets(self, dt: float) -> None:
        for bullet in self.bullets:
            bullet.update(dt)
            self._bullet_collisions(bullet)
        self.bullets = [b for b in self.bullets if b.alive]
        self.zombies = [z for z in self.zombies if not z.dead]
        self.barrels = [b for b in self.barrels if not b.dead]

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
        for target in chain(self.zombies, self.barrels):
            if target.dead or target.id in bullet.hit_ids:
                continue
            t = segment_circle_t(a, b, target.pos, target.radius)
            if t is not None and t <= wall_t:
                hits.append((t, target))
        hits.sort(key=lambda item: item[0])

        for t, target in hits:
            bullet.hit_ids.add(target.id)
            point = a + (b - a) * t
            if isinstance(target, Barrel):
                self._hit_barrel(target, bullet, point)
            else:
                self._hit_zombie(target, bullet, point)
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
        self._play("hit")
        if killed:
            self._on_kill(zombie, bullet.owner)

    def _hit_barrel(self, barrel: Barrel, bullet: Bullet, point: Vector2) -> None:
        self._sparks(point)
        if barrel.take_damage(bullet.damage):
            self._explode(barrel.pos, S.BARREL_RADIUS, S.BARREL_DAMAGE * self._damage_mult(), bullet.owner)

    def _on_kill(self, zombie: Zombie, owner: int = 0) -> None:
        self.score += zombie.spec.score
        self.kills += 1
        killer = self.player_by_id(owner)
        if killer is not None:
            killer.kills += 1
            killer.cash += zombie.spec.score
        self._decal(zombie.pos, zombie.radius, BLOOD if zombie.spec.key != "brute" else BLOOD_DARK)
        self._blood(zombie.pos, Vector2(0, 0), 10 + zombie.radius // 2, spread=True)
        self._text(zombie.pos + Vector2(0, -zombie.radius), f"+{zombie.spec.score}", (255, 230, 120))
        self._play("zombie_die")
        if zombie.spec.key == "brute":
            self.shake = max(self.shake, 4)
        self._maybe_drop(zombie)

    def _maybe_drop(self, zombie: Zombie) -> None:
        players = self.alive_players() or self.players
        neediest = min(players, key=lambda p: p.hp / p.max_hp)
        boost = 2.0 if zombie.spec.key == "brute" else 1.0
        roll = self.rng.random()
        health_p = (0.05 + 0.08 * (1 - neediest.hp / neediest.max_hp)) * boost
        ammo_p = (0.11 if any(p.needs_ammo() for p in players) else 0.0) * boost
        weapon_p = 0.04 * boost
        grenade_p = (0.05 if any(p.grenades < S.GRENADE_MAX for p in players) else 0.0) * boost
        if roll < health_p:
            self.pickups.append(Pickup("health", zombie.pos))
        elif roll < health_p + ammo_p:
            self.pickups.append(Pickup("ammo", zombie.pos))
        elif roll < health_p + ammo_p + weapon_p:
            options = [
                k for k in WEAPON_ORDER
                if WEAPONS[k].unlock_wave <= self.waves.wave and any(k not in p.weapons for p in players)
            ]
            if options:
                self.pickups.append(Pickup("weapon", zombie.pos, self.rng.choice(options)))
        elif roll < health_p + ammo_p + weapon_p + grenade_p:
            self.pickups.append(Pickup("grenade", zombie.pos))

    # ---------- obchod a inventář ----------
    def near_shop(self, player: Player) -> bool:
        return player.pos.distance_to(self.world.shop_pos) <= S.SHOP_RANGE

    def apply_action(self, player: Player, action) -> Optional[str]:
        """Nákup nebo práce s přílepky. Vrátí chybovou hlášku, nebo None. Neplatné akce se tiše ignorují."""
        parsed = shop.parse_action(action)
        if parsed is None:
            return "Neplatná akce"
        kind = parsed[0]
        if kind == "buy":
            error = shop.buy(player, parsed[1], self.near_shop(player))
            if error is None:
                self._play("pickup")
            return error
        if kind == "equip":
            return None if player.equip(parsed[1], parsed[2]) else "Přílepek nejde nasadit"
        return None if player.unequip(parsed[1], parsed[2]) else "Slot je prázdný"

    # ---------- výbušniny ----------
    def _damage_mult(self) -> float:
        return DAMAGE_MULT if self.effects.active("damage") else 1.0

    def _throw_grenade(self, player: Player, target: Vector2) -> bool:
        if player.grenades <= 0 or player.throw_cooldown > 0:
            return False
        player.grenades -= 1
        player.throw_cooldown = THROW_COOLDOWN
        distance = clamp(player.pos.distance_to(target), 60.0, THROW_MAX_DISTANCE)
        vel = player.direction * distance * GRENADE_FRICTION
        self.grenades.append(Grenade(player.pos + player.direction * player.radius, vel, player.pid))
        self._play("reload", 0.7)
        return True

    def _update_grenades(self, dt: float) -> None:
        for grenade in self.grenades:
            grenade.update(dt, self.world)
            if grenade.exploded:
                self._explode(grenade.pos, S.GRENADE_RADIUS, S.GRENADE_DAMAGE * self._damage_mult(), grenade.owner)
        self.grenades = [g for g in self.grenades if not g.exploded]
        self.zombies = [z for z in self.zombies if not z.dead]
        self.barrels = [b for b in self.barrels if not b.dead]

    def _update_barrels(self, dt: float) -> None:
        for barrel in self.barrels:
            barrel.update(dt)

    def _restock_barrels(self) -> None:
        players = self.alive_players() or self.players
        for _ in range(60):
            if len(self.barrels) >= S.BARREL_COUNT:
                break
            anchor = self.rng.choice(players)
            pos = self.world.random_free_point(anchor.pos, 200, 900)
            if not self.world.is_free(pos, 40):
                continue
            if any(pos.distance_to(b.pos) < 160 for b in self.barrels) or any(pos.distance_to(p.pos) < 160 for p in self.players):
                continue
            self.barrels.append(Barrel(pos))

    def _explode(self, pos: Vector2, radius: float, damage: float, owner: int = 0) -> None:
        """Výbuch s plošným poškozením; poškození klesá se vzdáleností. Sudy v dosahu vybuchují řetězově."""
        self._explosion_fx(pos, radius)
        self._emit("ex", round(pos.x), round(pos.y), radius)
        self._play("explosion")

        def falloff(target_pos: Vector2, target_radius: float) -> float:
            distance = max(0.0, target_pos.distance_to(pos) - target_radius)
            return 0.0 if distance >= radius else 1.0 - 0.65 * distance / radius

        for zombie in self.zombies:
            factor = falloff(zombie.pos, zombie.radius)
            if factor <= 0 or zombie.dead:
                continue
            away = zombie.pos - pos
            direction = away.normalize() if away.length_squared() > 1e-6 else Vector2(1, 0)
            if zombie.take_damage(damage * factor, direction * 520 * factor):
                self._on_kill(zombie, owner)
        for player in self.alive_players():
            factor = falloff(player.pos, player.radius)
            if factor > 0:
                self._hurt_player(player, S.EXPLOSION_PLAYER_DAMAGE * factor)
        for barrel in list(self.barrels):
            factor = falloff(barrel.pos, barrel.radius)
            if factor > 0 and barrel.take_damage(damage * factor):
                self._explode(barrel.pos, S.BARREL_RADIUS, S.BARREL_DAMAGE * self._damage_mult(), owner)

    def _explosion_fx(self, pos: Vector2, radius: float) -> None:
        rng = self.rng
        self.blasts.append(Blast(pos, radius))
        for _ in range(26):
            vel = Vector2(1, 0).rotate(rng.uniform(0, 360)) * rng.uniform(80, 380)
            color = rng.choice(((255, 190, 70), (255, 120, 40), (90, 80, 76), (60, 56, 54)))
            self.particles.append(Particle(pos, vel, rng.uniform(0.35, 0.9), color, rng.uniform(3, 7)))
        self.world.add_decal(pos, radius * 0.35, (24, 20, 18))
        distance = self.camera_focus().pos.distance_to(pos)
        self.shake = max(self.shake, 15 * clamp(1.0 - distance / 900, 0.0, 1.0))

    # ---------- předměty a efekty ----------
    def _update_pickups(self, dt: float) -> None:
        alive = self.alive_players()
        remaining = []
        for pickup in self.pickups:
            pickup.update(dt)
            if pickup.expired:
                continue
            collected = False
            for player in alive:
                if player.pos.distance_to(pickup.pos) <= player.radius + pickup.radius and self._collect(pickup, player):
                    collected = True
                    break
            if not collected:
                remaining.append(pickup)
        self.pickups = remaining

    def _collect(self, pickup: Pickup, player: Player) -> bool:
        """Vrátí True, pokud byl předmět sebrán (jinak zůstává ležet)."""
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
        elif pickup.kind == "grenade":
            added = player.add_grenades()
            if not added:
                return False
            label = f"+{added} granát" + ("y" if added > 1 else "")
        else:
            result = player.give_weapon(pickup.weapon_key)
            name = WEAPONS[pickup.weapon_key].name
            label = f"{name}!" if result == "weapon" else f"+ munice ({name})"
        self._text(player.pos + Vector2(0, -28), label, pickup.color, 1.2)
        self._play("pickup")
        return True

    def _blood(self, pos: Vector2, direction: Vector2, count: int, spread: bool = False) -> None:
        self._emit("b", round(pos.x), round(pos.y), round(direction.x, 2), round(direction.y, 2), count, int(spread))
        rng = self.rng
        for _ in range(count):
            if spread or direction.length_squared() == 0:
                vel = Vector2(rng.uniform(-1, 1), rng.uniform(-1, 1)) * rng.uniform(40, 220)
            else:
                vel = direction.rotate(rng.uniform(-35, 35)) * rng.uniform(60, 260)
            self.particles.append(Particle(pos, vel, rng.uniform(0.25, 0.6), rng.choice((BLOOD, (150, 25, 25), BLOOD_DARK)), rng.uniform(2, 4)))

    def _sparks(self, pos: Vector2) -> None:
        self._emit("sp", round(pos.x), round(pos.y))
        for _ in range(4):
            vel = Vector2(self.rng.uniform(-1, 1), self.rng.uniform(-1, 1)) * self.rng.uniform(40, 160)
            self.particles.append(Particle(pos, vel, 0.2, (255, 220, 120), 2))

    def _update_effects(self, dt: float) -> None:
        for particle in self.particles:
            particle.update(dt)
        self.particles = [p for p in self.particles if p.life > 0]
        for blast in self.blasts:
            blast.update(dt)
        self.blasts = [b for b in self.blasts if b.life > 0]
        for text in self.texts:
            text.update(dt)
        self.texts = [t for t in self.texts if t.life > 0]
        self.hurt_flash = max(0.0, self.hurt_flash - dt)
        self.shake = max(0.0, self.shake - 28 * dt)
        angle = self.rng.uniform(0, math.tau)
        self._shake_offset = Vector2(math.cos(angle), math.sin(angle)) * self.shake
        if self.banner:
            title, subtitle, remaining, total, color = self.banner
            remaining -= dt
            self.banner = (title, subtitle, remaining, total, color) if remaining > 0 else None

    # ---------- kamera ----------
    def _camera_target(self) -> Vector2:
        center = Vector2(S.SCREEN_W / 2, S.SCREEN_H / 2)
        target = self.camera_focus().pos - center + (self.aim_screen - center) * 0.12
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
        if visible.collidepoint(self.world.shop_pos):
            self._draw_merchant(surface, cam)
        for pickup in self.pickups:
            if visible.collidepoint(pickup.pos):
                pickup.draw(surface, cam)
        for barrel in self.barrels:
            if visible.collidepoint(barrel.pos):
                barrel.draw(surface, cam)
        for grenade in self.grenades:
            grenade.draw(surface, cam)
        for zombie in self.zombies:
            if visible.collidepoint(zombie.pos):
                zombie.draw(surface, cam)
        for player in self.players:
            if player.alive:
                self._draw_player(surface, player, cam)
        for bullet in self.bullets:
            bullet.draw(surface, cam)
        for particle in self.particles:
            if visible.collidepoint(particle.pos):
                particle.draw(surface, cam)
        for blast in self.blasts:
            blast.draw(surface, cam)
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

    def _draw_merchant(self, surface: pygame.Surface, cam: Vector2) -> None:
        pos = self.world.shop_pos - cam
        center = (int(pos.x), int(pos.y))
        bob = int(math.sin(self.time * 2) * 2)
        pygame.draw.circle(surface, (96, 66, 40), (center[0], center[1] + bob), 14)
        pygame.draw.circle(surface, (225, 185, 150), (center[0], center[1] + bob), 8)
        pygame.draw.ellipse(surface, (52, 36, 24), pygame.Rect(center[0] - 15, center[1] - 8 + bob, 30, 16))
        pygame.draw.circle(surface, (80, 56, 34), (center[0], center[1] + bob), 6)
        ui.draw_text(surface, "OBCHODNÍK", 24, ui.GOLD, (center[0], center[1] - 46), "center")
        if self.player.alive and self.near_shop(self.player):
            ui.draw_text(surface, "[E] Obchod", 26, ui.WHITE, (center[0], center[1] - 68), "center")

    def _draw_player(self, surface: pygame.Surface, player: Player, cam: Vector2) -> None:
        spec = self.effects.spec
        if spec:
            pulse = 0.5 + 0.5 * math.sin(self.time * 8)
            center = (int(player.pos.x - cam.x), int(player.pos.y - cam.y))
            pygame.draw.circle(surface, spec.color, center, int(player.radius + 7 + 2 * pulse), 2)
        player.draw(surface, cam)
        if self.multi:
            label = player.name or f"Hráč {player.pid + 1}"
            pos = player.pos - cam + Vector2(0, -player.radius - 18)
            ui.draw_text(surface, label, 22, ui.WHITE if player is self.player else player.color, pos, "center")
