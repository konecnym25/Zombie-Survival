import os
import random
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
from pygame.math import Vector2  # noqa: E402

from zombie_survival import settings as S  # noqa: E402
from zombie_survival.entities import Player, Zombie  # noqa: E402
from zombie_survival.world import World  # noqa: E402

DT = 1 / 60


def setUpModule():
    pygame.font.init()


def random_free(world, rng):
    for _ in range(1000):
        point = Vector2(rng.uniform(0, world.width), rng.uniform(0, world.height))
        if world.is_free(point, 30):
            return point
    raise AssertionError("no free point found")


def simulate(world, rng, kind, seconds=75):
    """Vrátí zombíky, kteří se za daný čas nedostali k nehybnému hráči."""
    player = Player(random_free(world, rng))
    zombies = []
    for _ in range(12):
        zombie = Zombie(kind, random_free(world, rng), 1, rng)
        zombies.append(zombie)
    pending = list(zombies)
    for _ in range(int(seconds / DT)):
        for zombie in list(pending):
            zombie.update(DT, player, world, [zombie])
            if zombie.pos.distance_to(player.pos) <= zombie.radius + player.radius + 6:
                pending.remove(zombie)
        if not pending:
            break
    return [(z.pos, player.pos) for z in pending]


class PathingTests(unittest.TestCase):
    def test_map_layout(self):
        for seed in range(5):
            world = World(seed)
            self.assertEqual(len(world.buildings), 6)
            self.assertGreaterEqual(len(world.props), 10)
            self.assertTrue(world.is_free(world.spawn_point, S.PLAYER_RADIUS + 4))
            self.assertEqual(world.ground.get_size(), (S.WORLD_W, S.WORLD_H))

    def test_zombies_always_find_the_player(self):
        for seed in range(8):
            world = World(seed)
            rng = random.Random(seed)
            for kind in ("normal", "runner", "brute"):
                stuck = simulate(world, rng, kind)
                self.assertEqual(stuck, [], f"seed={seed} kind={kind} uvízli: {stuck}")

    def test_spawn_positions_are_hidden_and_free(self):
        world = World(3)
        rng = random.Random(3)
        for _ in range(200):
            player_pos = random_free(world, rng)
            view = pygame.Rect(0, 0, S.SCREEN_W, S.SCREEN_H)
            view.center = (int(player_pos.x), int(player_pos.y))
            spawn = world.spawn_position(player_pos, view)
            self.assertTrue(world.is_free(spawn, 20))


if __name__ == "__main__":
    unittest.main()
