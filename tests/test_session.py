import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
from pygame.math import Vector2  # noqa: E402

from zombie_survival import settings as S  # noqa: E402
from zombie_survival.entities import Pickup, Zombie  # noqa: E402
from zombie_survival.session import Input, Session  # noqa: E402

DT = 1 / 60


def setUpModule():
    pygame.font.init()


def run(session, seconds, make_input=Input):
    for _ in range(int(seconds / DT)):
        session.update(DT, make_input())


def aim_at(session, target):
    return Input(aim=Vector2(target) - session.camera)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(seed=42)
        self.player = self.session.player

    def free_spot(self, offset):
        spot = self.player.pos + Vector2(offset)
        self.assertTrue(self.session.world.is_free(spot, 20))
        return spot

    def test_first_wave_starts_after_short_delay(self):
        run(self.session, 2)
        self.assertEqual(self.session.wave_number, 0)
        run(self.session, 2)
        self.assertEqual(self.session.wave_number, 1)
        self.assertIsNotNone(self.session.banner)
        run(self.session, 3)
        self.assertGreater(len(self.session.zombies), 0)
        self.assertIsNone(self.session.banner)

    def test_zombies_spawn_offscreen_and_far_from_player(self):
        session = self.session
        view = pygame.Rect(int(session.camera.x), int(session.camera.y), S.SCREEN_W, S.SCREEN_H)
        for _ in range(60):
            session._spawn_zombie("normal")
            zombie = session.zombies[-1]
            self.assertFalse(view.collidepoint(zombie.pos))
            self.assertGreaterEqual(zombie.pos.distance_to(self.player.pos), 400)

    def test_shooting_kills_zombie_and_scores(self):
        session, player = self.session, self.player
        session.waves.break_timer = 999  # žádné vlny, jen náš zombík
        zombie = Zombie("normal", self.free_spot((300, 0)), 1)
        zombie.speed = 0
        session.zombies.append(zombie)
        for _ in range(120):
            inp = aim_at(session, zombie.pos)
            inp.fire_pressed = inp.fire_held = True
            session.update(DT, inp)
            if zombie.dead:
                break
        self.assertTrue(zombie.dead)
        self.assertEqual(session.kills, 1)
        self.assertEqual(session.score, 10)
        self.assertNotIn(zombie, session.zombies)
        self.assertLess(player.weapon.mag, player.weapon.spec.mag_size)

    def test_walls_block_bullets(self):
        session = self.session
        session.waves.break_timer = 999
        building = session.world.buildings[0]
        # zombík stojí za budovou, hráč střílí skrz ni
        player_pos = Vector2(building.left - 60, building.centery)
        zombie_pos = Vector2(building.right + 60, building.centery)
        self.assertTrue(session.world.is_free(player_pos, 20) and session.world.is_free(zombie_pos, 20))
        self.player.pos = player_pos
        zombie = Zombie("normal", zombie_pos, 1)
        zombie.speed = 0
        session.zombies.append(zombie)
        session._snap_camera()
        for _ in range(60):
            inp = aim_at(session, zombie.pos)
            inp.fire_pressed = True
            session.update(DT, inp)
        self.assertEqual(zombie.hp, zombie.max_hp)
        self.assertEqual(session.bullets, [])

    def test_zombies_chase_and_kill_idle_player(self):
        run(self.session, 120)
        self.assertTrue(self.session.dead)
        self.assertTrue(self.session.finished)
        self.assertEqual(self.player.hp, 0)

    def test_player_cannot_leave_map_or_enter_buildings(self):
        session = self.session
        session.waves.break_timer = 999
        run(session, 12, lambda: Input(move=Vector2(1, 1)))
        m = S.WORLD_MARGIN
        self.assertLessEqual(self.player.pos.x, S.WORLD_W - m)
        self.assertLessEqual(self.player.pos.y, S.WORLD_H - m)
        run(session, 12, lambda: Input(move=Vector2(-1, 0)))
        self.assertGreaterEqual(self.player.pos.x, m)
        for building in session.world.buildings:
            self.assertFalse(building.collidepoint(self.player.pos))

    def test_pickups(self):
        session, player = self.session, self.player
        session.waves.break_timer = 999
        player.hp = 40
        session.pickups.append(Pickup("health", player.pos))
        session.pickups.append(Pickup("weapon", player.pos, "shotgun"))
        run(session, 0.2)
        self.assertGreater(player.hp, 40)
        self.assertIn("shotgun", player.weapons)
        self.assertEqual(player.current, "shotgun")

        # plné zdraví -> lékárnička zůstane ležet
        player.hp = player.max_hp
        session.pickups.append(Pickup("health", player.pos))
        run(session, 0.2)
        self.assertEqual(len(session.pickups), 1)

    def test_ammo_pickup_refills_reserve(self):
        session, player = self.session, self.player
        session.waves.break_timer = 999
        player.give_weapon("smg")
        player.weapons["smg"].reserve = 0
        session.pickups.append(Pickup("ammo", player.pos))
        run(session, 0.2)
        self.assertEqual(player.weapons["smg"].reserve, 64)

    def test_weapon_switching(self):
        session, player = self.session, self.player
        session.waves.break_timer = 999
        player.give_weapon("shotgun")
        player.give_weapon("rifle")
        session.update(DT, Input(select="pistol"))
        self.assertEqual(player.current, "pistol")
        session.update(DT, Input(select="smg"))  # nevlastněná zbraň
        self.assertEqual(player.current, "pistol")
        session.update(DT, Input(weapon_step=1))
        self.assertEqual(player.current, "shotgun")
        session.update(DT, Input(weapon_step=-1))
        self.assertEqual(player.current, "pistol")

    def test_supply_drop_unlocks_weapons_by_wave(self):
        session = self.session
        session._supply_drop(2)
        pickup = session.pickups[-1]
        self.assertEqual((pickup.kind, pickup.weapon_key), ("weapon", "shotgun"))
        self.assertTrue(pickup.beacon)

    def test_full_game_runs_and_renders(self):
        """Dlouhá simulace s aktivním hráčem: nesmí spadnout a vlny musí postupovat."""
        surface = pygame.Surface((S.SCREEN_W, S.SCREEN_H))
        session = self.session
        player = self.player
        for frame in range(60 * 90):
            target = min(session.zombies, key=lambda z: z.pos.distance_squared_to(player.pos), default=None)
            inp = Input()
            if target:
                inp = aim_at(session, target.pos)
                inp.fire_held = True
                inp.fire_pressed = frame % 20 == 0
                away = player.pos - target.pos
                if away.length() < 260:
                    inp.move = away
            if player.weapon.mag == 0:
                inp.reload = True
            player.hp = player.max_hp  # nesmrtelný, ať se vystřídá víc vln
            session.update(DT, inp)
            if frame % 30 == 0:
                session.draw(surface)
        self.assertGreaterEqual(session.wave_number, 2)
        self.assertGreater(session.kills, 5)
        self.assertGreater(session.score, 0)


if __name__ == "__main__":
    unittest.main()
