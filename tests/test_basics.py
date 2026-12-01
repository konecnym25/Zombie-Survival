import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
from pygame.math import Vector2  # noqa: E402

from zombie_survival.utils import push_out_of_rect, segment_circle_t, segment_rect_t  # noqa: E402
from zombie_survival.weapons import WEAPONS, Weapon  # noqa: E402


class WeaponTests(unittest.TestCase):
    def test_pistol_has_infinite_reserve(self):
        weapon = Weapon(WEAPONS["pistol"])
        for _ in range(12):
            weapon.cooldown = 0
            self.assertTrue(weapon.fire())
        self.assertEqual(weapon.mag, 0)
        self.assertFalse(weapon.can_fire())
        self.assertTrue(weapon.start_reload())
        weapon.update(5)
        self.assertEqual(weapon.mag, 12)

    def test_fire_rate_cooldown(self):
        weapon = Weapon(WEAPONS["smg"])
        self.assertTrue(weapon.fire())
        self.assertFalse(weapon.fire())
        weapon.update(1.0 / WEAPONS["smg"].fire_rate + 0.001)
        self.assertTrue(weapon.fire())

    def test_reload_uses_reserve(self):
        weapon = Weapon(WEAPONS["shotgun"], reserve=4)
        weapon.mag = 1
        self.assertTrue(weapon.start_reload())
        weapon.update(10)
        self.assertEqual(weapon.mag, 5)
        self.assertEqual(weapon.reserve, 0)
        weapon.mag = 0
        self.assertFalse(weapon.start_reload())

    def test_cannot_fire_while_reloading_and_cancel(self):
        weapon = Weapon(WEAPONS["smg"])
        weapon.mag = 5
        weapon.start_reload()
        self.assertFalse(weapon.can_fire())
        weapon.cancel_reload()
        self.assertTrue(weapon.can_fire())

    def test_reserve_is_capped(self):
        weapon = Weapon(WEAPONS["rifle"], reserve=0)
        spec = WEAPONS["rifle"]
        self.assertEqual(weapon.add_reserve(10_000), spec.max_reserve)
        self.assertEqual(weapon.add_reserve(10), 0)


class GeometryTests(unittest.TestCase):
    def test_push_out_of_rect(self):
        rect = pygame.Rect(100, 100, 100, 100)
        pos = Vector2(95, 150)
        self.assertTrue(push_out_of_rect(pos, 10, rect))
        self.assertAlmostEqual(pos.x, 90)
        far = Vector2(0, 0)
        self.assertFalse(push_out_of_rect(far, 10, rect))

    def test_push_out_when_center_inside(self):
        rect = pygame.Rect(100, 100, 100, 100)
        pos = Vector2(105, 150)
        push_out_of_rect(pos, 10, rect)
        self.assertFalse(rect.inflate(-1, -1).collidepoint(pos))

    def test_segment_circle(self):
        a, b = Vector2(0, 0), Vector2(100, 0)
        self.assertAlmostEqual(segment_circle_t(a, b, Vector2(50, 5), 10), 0.5)
        self.assertIsNone(segment_circle_t(a, b, Vector2(50, 30), 10))
        self.assertIsNone(segment_circle_t(a, b, Vector2(150, 0), 10))

    def test_segment_rect(self):
        rect = pygame.Rect(40, -10, 20, 20)
        self.assertAlmostEqual(segment_rect_t(Vector2(0, 0), Vector2(100, 0), rect), 0.4)
        self.assertIsNone(segment_rect_t(Vector2(0, 50), Vector2(100, 50), rect))
        self.assertIsNone(segment_rect_t(Vector2(0, 0), Vector2(30, 0), rect))


if __name__ == "__main__":
    unittest.main()
