import os
import random
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
from pygame.math import Vector2  # noqa: E402

from zombie_survival import settings as S  # noqa: E402
from zombie_survival.effects import EFFECT_INTERVAL, EFFECTS, EffectState  # noqa: E402
from zombie_survival.entities import Barrel, Pickup, Zombie  # noqa: E402
from zombie_survival.session import Input, Session  # noqa: E402

DT = 1 / 60


def setUpModule():
    pygame.font.init()


def run(session, seconds, make_input=Input, remote=None):
    for _ in range(int(seconds / DT)):
        session.update(DT, make_input(), remote() if remote else None)


def quiet_session(**kwargs):
    session = Session(seed=42, **kwargs)
    session.waves.break_timer = 999  # žádné vlny
    session.barrels.clear()
    return session


def free_spot(session, origin, offset):
    spot = Vector2(origin) + Vector2(offset)
    assert session.world.is_free(spot, 20), spot
    return spot


def still_zombie(session, pos, kind="normal"):
    zombie = Zombie(kind, pos, 1)
    zombie.speed = 0
    session.zombies.append(zombie)
    return zombie


class EffectTests(unittest.TestCase):
    def test_bonus_every_minute_without_repeating(self):
        state, rng = EffectState(), random.Random(5)
        started = []
        for _ in range(int((5 * EFFECT_INTERVAL + 1) / DT)):
            key = state.update(DT, rng)
            if key:
                started.append(key)
        self.assertEqual(len(started), 5)
        self.assertTrue(all(a != b for a, b in zip(started, started[1:])))
        self.assertTrue(all(key in EFFECTS for key in started))

    def test_effect_expires(self):
        state, rng = EffectState(), random.Random(1)
        state.start("speed")
        state.update(EFFECTS["speed"].duration + 0.1, rng)
        self.assertIsNone(state.key)

    def test_session_announces_bonus(self):
        session = quiet_session()
        run(session, EFFECT_INTERVAL + 0.5)
        self.assertIsNotNone(session.effects.key)
        self.assertTrue(session.banner[0].startswith("BONUS"))

    def test_speed_effect_makes_player_faster(self):
        distances = []
        for effect in (None, "speed"):
            session = quiet_session()
            if effect:
                session.effects.start(effect)
            start = Vector2(session.player.pos)
            run(session, 0.5, lambda: Input(move=Vector2(0, 1)))
            distances.append(session.player.pos.distance_to(start))
        self.assertAlmostEqual(distances[1] / distances[0], 1.5, places=1)

    def test_unlimited_ammo_keeps_magazine_full(self):
        session = quiet_session()
        session.effects.start("ammo")
        weapon = session.player.weapon
        weapon.mag = 0
        for _ in range(30):
            session.update(DT, Input(aim=Vector2(900, 300), fire_pressed=True, fire_held=True))
        self.assertGreater(len(session.bullets) + len(session.particles), 0)
        self.assertEqual(weapon.mag, 0)
        self.assertFalse(weapon.reloading)

    def test_double_damage_and_rapid_fire(self):
        base = quiet_session()
        base.update(DT, Input(aim=Vector2(900, 300), fire_pressed=True))
        boosted = quiet_session()
        boosted.effects.start("damage")
        boosted.update(DT, Input(aim=Vector2(900, 300), fire_pressed=True))
        self.assertEqual(boosted.bullets[0].damage, 2 * base.bullets[0].damage)

        fast = quiet_session()
        fast.effects.start("rapid")
        fast.update(DT, Input(aim=Vector2(900, 300), fire_pressed=True))
        slow = quiet_session()
        slow.update(DT, Input(aim=Vector2(900, 300), fire_pressed=True))
        self.assertAlmostEqual(slow.player.weapon.cooldown / fast.player.weapon.cooldown, 2.0, places=1)

    def test_shield_blocks_damage(self):
        session = quiet_session()
        session.effects.start("shield")
        still_zombie(session, session.player.pos + Vector2(20, 0))
        run(session, 2)
        self.assertEqual(session.player.hp, session.player.max_hp)


class ExplosiveTests(unittest.TestCase):
    def test_grenade_kills_nearby_and_spares_distant_zombies(self):
        session = quiet_session()
        player = session.player
        near = still_zombie(session, free_spot(session, player.pos, (300, 0)))
        far = still_zombie(session, free_spot(session, player.pos, (300, 260)))
        far.hp = far.max_hp = 500
        session.update(DT, Input(aim=near.pos - session.camera, throw=True))
        self.assertEqual(player.grenades, S.GRENADE_START - 1)
        run(session, S.GRENADE_FUSE + 0.5, lambda: Input(aim=near.pos - session.camera))
        self.assertTrue(near.dead)
        self.assertEqual(session.kills, 1)
        self.assertEqual(far.hp, far.max_hp)
        self.assertEqual(session.grenades, [])

    def test_grenade_hurts_player_in_blast_but_respects_fuse(self):
        session = quiet_session()
        session._explode(session.player.pos + Vector2(10, 0), S.GRENADE_RADIUS, S.GRENADE_DAMAGE)
        self.assertLess(session.player.hp, session.player.max_hp)
        other = quiet_session()
        other.update(DT, Input(throw=True))
        self.assertEqual(other.player.hp, other.player.max_hp)  # po hodu ještě nic nevybuchlo
        self.assertEqual(len(other.grenades), 1)

    def test_cannot_throw_without_grenades(self):
        session = quiet_session()
        session.player.grenades = 0
        session.update(DT, Input(throw=True))
        self.assertEqual(session.grenades, [])

    def test_grenade_pickup_respects_cap(self):
        session = quiet_session()
        player = session.player
        session.pickups.append(Pickup("grenade", player.pos))
        run(session, 0.2)
        self.assertEqual(player.grenades, S.GRENADE_START + S.GRENADE_PACK)
        player.grenades = S.GRENADE_MAX
        session.pickups.append(Pickup("grenade", player.pos))
        run(session, 0.2)
        self.assertEqual(len(session.pickups), 1)

    def test_shot_barrel_explodes_and_chains(self):
        session = quiet_session()
        player = session.player
        first = Barrel(free_spot(session, player.pos, (300, 0)))
        second = Barrel(free_spot(session, player.pos, (300, 100)))
        session.barrels += [first, second]
        victim = still_zombie(session, free_spot(session, player.pos, (360, 40)))
        for _ in range(60):
            inp = Input(aim=first.pos - session.camera, fire_pressed=True)
            session.update(DT, inp)
            if first.dead:
                break
        self.assertTrue(first.dead)
        self.assertTrue(second.dead)
        self.assertTrue(victim.dead)
        self.assertEqual(session.barrels, [])

    def test_barrels_are_restocked_each_wave(self):
        session = Session(seed=3)
        self.assertEqual(len(session.barrels), S.BARREL_COUNT)
        session.barrels.clear()
        session._restock_barrels()
        self.assertEqual(len(session.barrels), S.BARREL_COUNT)
        for barrel in session.barrels:
            self.assertTrue(session.world.is_free(barrel.pos, 30))


class CoopSessionTests(unittest.TestCase):
    def setUp(self):
        self.session = quiet_session(names=["A", "B"])
        self.a, self.b = self.session.players

    def test_players_start_apart_and_are_independent(self):
        self.assertTrue(self.session.multi)
        self.assertGreater(self.a.pos.distance_to(self.b.pos), 20)
        self.session.update(DT, Input(throw=True))
        self.assertEqual((self.a.grenades, self.b.grenades), (S.GRENADE_START - 1, S.GRENADE_START))

    def test_remote_player_input_is_applied(self):
        start = Vector2(self.b.pos)
        remote = {1: Input(move=Vector2(0, 1), aim_world=self.b.pos + Vector2(100, 0), fire_pressed=True)}
        self.session.update(DT, Input(), remote)
        self.assertGreater(self.b.pos.y, start.y)
        self.assertEqual(len(self.session.bullets), 1)
        self.assertEqual(self.session.bullets[0].owner, 1)

    def test_zombie_attacks_nearest_player(self):
        session = self.session
        self.b.pos = Vector2(self.a.pos) + Vector2(0, 600)
        zombie = still_zombie(session, self.b.pos + Vector2(20, 0))
        run(session, 1.5)
        self.assertLess(self.b.hp, self.b.max_hp)
        self.assertEqual(self.a.hp, self.a.max_hp)
        self.assertIsNotNone(zombie)

    def test_kills_are_credited_to_shooter(self):
        session = self.session
        zombie = still_zombie(session, free_spot(session, self.b.pos, (200, 0)))
        remote = lambda: {1: Input(aim_world=zombie.pos, fire_pressed=True)}  # noqa: E731
        run(session, 1.5, remote=remote)
        self.assertTrue(zombie.dead)
        self.assertEqual((self.a.kills, self.b.kills), (0, 1))

    def test_game_continues_until_everyone_dies(self):
        session = self.session
        self.b.hp = 0
        session._on_player_died(self.b)
        self.assertFalse(session.dead)
        session.update(DT, Input())
        self.assertIs(session.camera_focus(), self.a)
        self.a.hp = 0
        session._on_player_died(self.a)
        self.assertTrue(session.dead)

    def test_fallen_player_is_revived_after_wave(self):
        session = self.session
        self.b.hp = 0
        session._on_player_died(self.b)
        self.assertEqual(session._revive_fallen(), ["B"])
        self.assertEqual(self.b.hp, self.b.max_hp * 0.5)

    def test_disconnected_player_stays_dead(self):
        session = self.session
        session.drop_player(1)
        self.assertFalse(self.b.alive)
        self.assertEqual(session._revive_fallen(), [])
        self.assertFalse(session.dead)

    def test_zombies_spawn_away_from_every_player(self):
        session = self.session
        self.b.pos = Vector2(200, 200)
        for _ in range(40):
            session._spawn_zombie("normal")
            pos = session.zombies[-1].pos
            for player in session.players:
                self.assertGreaterEqual(pos.distance_to(player.pos), 250)

    def test_each_player_gets_a_supply_drop(self):
        session = self.session
        session._supply_drop(2)
        self.assertEqual(len(session.pickups), 2)
        self.assertTrue(all(p.kind == "weapon" for p in session.pickups))

    def test_waves_scale_with_player_count(self):
        solo, duo = Session(seed=1), Session(seed=1, names=["A", "B"])
        solo.waves.update(10, 0)
        duo.waves.update(10, 0)
        self.assertGreater(len(duo.waves.queue), len(solo.waves.queue))
        self.assertGreater(duo.waves.max_alive, solo.waves.max_alive)


if __name__ == "__main__":
    unittest.main()
