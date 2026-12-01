import json
import os
import random
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from zombie_survival.highscore import HighScores  # noqa: E402
from zombie_survival.waves import BREAK_DELAY, FIRST_WAVE_DELAY, WaveManager, compose_wave  # noqa: E402


class WaveTests(unittest.TestCase):
    def test_waves_get_bigger_and_harder(self):
        rng = random.Random(1)
        sizes = [len(compose_wave(w, rng)) for w in range(1, 12)]
        self.assertEqual(sizes[0], 6)
        self.assertTrue(all(b >= a for a, b in zip(sizes, sizes[1:])))
        self.assertEqual(set(compose_wave(1, rng)), {"normal"})
        later = compose_wave(10, rng)
        self.assertIn("runner", later)
        self.assertIn("brute", later)

    def test_wave_lifecycle(self):
        manager = WaveManager(random.Random(2))
        self.assertTrue(manager.update(FIRST_WAVE_DELAY + 0.1, 0).started)
        self.assertEqual(manager.wave, 1)
        total = len(manager.queue)
        spawned, alive = 0, 0
        for _ in range(2000):
            result = manager.update(0.1, alive)
            if result.spawn:
                spawned += 1
                alive += 1
            if spawned == total:
                break
        self.assertEqual(spawned, total)
        self.assertFalse(manager.update(0.1, alive).cleared)
        self.assertTrue(manager.update(0.1, 0).cleared)
        self.assertFalse(manager.update(BREAK_DELAY - 1, 0).started)
        self.assertTrue(manager.update(2, 0).started)
        self.assertEqual(manager.wave, 2)

    def test_alive_cap_is_respected(self):
        manager = WaveManager(random.Random(3))
        manager.update(FIRST_WAVE_DELAY + 0.1, 0)
        for _ in range(500):
            result = manager.update(0.1, manager.max_alive)
            self.assertIsNone(result.spawn)


class HighScoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "scores.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_add_sort_and_persist(self):
        scores = HighScores(self.path, limit=3)
        self.assertEqual(scores.best_score, 0)
        self.assertEqual(scores.add(100, 2, 8), 0)
        self.assertEqual(scores.add(300, 4, 20), 0)
        self.assertEqual(scores.add(200, 3, 12), 1)
        self.assertIsNone(scores.add(50, 1, 3))
        self.assertEqual([e["score"] for e in scores.entries], [300, 200, 100])

        reloaded = HighScores(self.path, limit=3)
        self.assertEqual(reloaded.best_score, 300)
        self.assertEqual(reloaded.best_wave, 4)

    def test_zero_score_is_ignored(self):
        scores = HighScores(self.path)
        self.assertIsNone(scores.add(0, 1, 0))
        self.assertFalse(self.path.exists())

    def test_corrupt_file_is_ignored(self):
        self.path.write_text("{ not json", encoding="utf-8")
        self.assertEqual(HighScores(self.path).entries, [])
        self.path.write_text(json.dumps({"entries": [{"score": "x"}]}), encoding="utf-8")
        self.assertEqual(HighScores(self.path).entries, [])


if __name__ == "__main__":
    unittest.main()
