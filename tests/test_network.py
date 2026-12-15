import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
from pygame.math import Vector2  # noqa: E402

from zombie_survival import game as game_module  # noqa: E402
from zombie_survival.config import Config  # noqa: E402
from zombie_survival.entities import Barrel, Pickup, Zombie  # noqa: E402
from zombie_survival.highscore import HighScores  # noqa: E402
from zombie_survival.net import Client, Connection, Host, RemoteInput  # noqa: E402
from zombie_survival.netstate import apply_snapshot, build_snapshot  # noqa: E402
from zombie_survival.session import Input, Session  # noqa: E402

DT = 1 / 60


def setUpModule():
    pygame.font.init()


def wait_for(condition, *pumps, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for pump in pumps:
            pump()
        if condition():
            return True
        time.sleep(0.005)
    return False


class LobbyTests(unittest.TestCase):
    def setUp(self):
        self.host = Host("Hostitel", port=0)
        self.clients = []

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.host.close()

    def connect(self, name="Klient"):
        client = Client(name, "127.0.0.1", self.host.port)
        self.clients.append(client)
        return client

    def test_players_join_lobby_and_game_starts(self):
        a, b = self.connect("Anna"), self.connect("Boris")
        ok = wait_for(lambda: a.names == b.names == ["Hostitel", "Anna", "Boris"] or len(a.names) == 3 and len(b.names) == 3,
                      self.host.poll_lobby, a.poll, b.poll)
        self.assertTrue(ok, (a.names, b.names, a.error, b.error))
        names = self.host.start(1234)
        self.assertEqual(len(names), 3)
        self.assertTrue(wait_for(lambda: a.start_info and b.start_info, a.poll, b.poll))
        self.assertEqual(a.start_info["seed"], 1234)
        self.assertEqual({a.start_info["id"], b.start_info["id"]}, {1, 2})
        self.assertEqual(a.start_info["names"], names)

    def test_full_lobby_rejects_extra_players(self):
        clients = [self.connect(f"P{i}") for i in range(3)]
        self.assertTrue(wait_for(lambda: len(self.host.names) == 4, self.host.poll_lobby, *[c.poll for c in clients]))
        extra = self.connect("Navíc")
        self.assertTrue(wait_for(lambda: extra.error == "Hra je plná", self.host.poll_lobby, extra.poll))
        self.assertEqual(len(self.host.names), 4)

    def test_connection_failure_is_reported(self):
        port = self.host.port
        self.host.close()
        client = Client("X", "127.0.0.1", port)
        self.clients.append(client)
        self.assertTrue(wait_for(lambda: bool(client.error), client.poll))
        self.host = Host("Hostitel", port=0)  # aby tearDown neměl co zavírat dvakrát

    def test_leaving_the_lobby_updates_everyone(self):
        a, b = self.connect("Anna"), self.connect("Boris")
        self.assertTrue(wait_for(lambda: len(a.names) == 3, self.host.poll_lobby, a.poll, b.poll))
        b.close()
        self.assertTrue(wait_for(lambda: a.names == ["Hostitel", "Anna"], self.host.poll_lobby, a.poll))


class GameLoopTests(unittest.TestCase):
    def setUp(self):
        self.host = Host("Hostitel", port=0)
        self.client = Client("Klient", "127.0.0.1", self.host.port)
        self.assertTrue(wait_for(lambda: self.client.names, self.host.poll_lobby, self.client.poll))
        names = self.host.start(77)
        self.assertTrue(wait_for(lambda: self.client.start_info, self.client.poll))
        self.hs = Session(seed=77, names=names, local_id=0)
        self.hs.record_events = True
        self.cs = Session(seed=77, names=names, local_id=1, client=True)

    def tearDown(self):
        self.client.close()
        self.host.close()

    def step(self, dt=DT, client_input=None):
        """Jeden snímek: klient pošle vstup, hostitel simuluje a rozešle stav, klient ho použije."""
        client_input = client_input or Input()
        world_aim = client_input.aim + self.cs.camera
        self.client.send_input({
            "t": "in", "mv": [client_input.move.x, client_input.move.y], "aw": [world_aim.x, world_aim.y],
            "fh": int(client_input.fire_held), "fp": int(client_input.fire_pressed), "rl": 0, "gr": int(client_input.throw),
            "sel": None, "ws": 0,
        })
        time.sleep(0.002)
        remote = self.host.poll_game()
        self.hs.update(dt, Input(), remote)
        self.host.broadcast(build_snapshot(self.hs), droppable=True)
        time.sleep(0.002)
        for message in self.client.poll():
            if message.get("t") == "s":
                apply_snapshot(self.cs, message)
        self.cs.update(dt, client_input)

    def test_client_input_moves_its_player_on_host_and_state_comes_back(self):
        self.hs.waves.break_timer = 999
        start = Vector2(self.hs.players[1].pos)
        for _ in range(60):
            self.step(client_input=Input(move=Vector2(0, 1)))
        host_pos = self.hs.players[1].pos
        self.assertGreater(host_pos.y, start.y + 20)
        for _ in range(5):
            self.step()
        client_pos = self.cs.players[1].pos
        self.assertLess(client_pos.distance_to(self.hs.players[1].pos), 2.0)
        self.assertLess(self.cs.players[0].pos.distance_to(self.hs.players[0].pos), 2.0)

    def test_world_state_is_mirrored_on_client(self):
        hs = self.hs
        hs.waves.break_timer = 999
        zombie = Zombie("brute", hs.player.pos + Vector2(300, 0), 3)
        zombie.speed = 0
        hs.zombies.append(zombie)
        hs.pickups.append(Pickup("weapon", hs.player.pos + Vector2(0, -150), "smg"))
        hs.score = 321
        hs.player.grenades = 5
        hs.effects.start("damage")
        hs.update(DT, Input(throw=True))
        for _ in range(20):
            self.step()
        cs = self.cs
        self.assertEqual(cs.score, 321)
        self.assertEqual([z.spec.key for z in cs.zombies], ["brute"])
        self.assertAlmostEqual(cs.zombies[0].hp, zombie.hp, places=0)
        self.assertEqual(cs.pickups[0].weapon_key, "smg")
        self.assertEqual(len(cs.grenades), 1)
        self.assertEqual(len(cs.barrels), len(hs.barrels))
        self.assertEqual(cs.effects.key, "damage")
        self.assertEqual(cs.players[0].grenades, 4)
        self.assertEqual(cs.zombies_remaining, hs.zombies_remaining)

    def test_client_shots_are_simulated_on_host(self):
        hs = self.hs
        hs.waves.break_timer = 999
        hs.barrels.clear()
        target = hs.players[1].pos + Vector2(250, 0)
        zombie = Zombie("normal", target, 1)
        zombie.speed = 0
        hs.zombies.append(zombie)
        for _ in range(90):
            self.cs._snap_camera()
            self.step(client_input=Input(aim=target - self.cs.camera, fire_held=True, fire_pressed=True))
            if zombie.dead:
                break
        self.assertTrue(zombie.dead)
        self.assertEqual(hs.players[1].kills, 1)
        for _ in range(5):
            self.step()
        self.assertEqual(self.cs.players[1].kills, 1)
        self.assertEqual(self.cs.zombies, [])

    def test_events_reach_client(self):
        hs = self.hs
        hs.waves.break_timer = 999
        hs._explode(hs.player.pos + Vector2(400, 0), 150, 100)
        self.step()
        self.assertGreater(len(self.cs.blasts), 0)

    def test_finished_flag_is_sent(self):
        hs = self.hs
        hs.waves.break_timer = 999
        for player in hs.players:
            player.hp = 0
        hs._on_player_died(hs.players[0])
        hs.death_timer = 0
        self.step()
        self.assertTrue(self.cs.finished)
        self.assertTrue(self.cs.dead)

    def test_host_detects_disconnected_client(self):
        self.client.close()
        self.assertTrue(wait_for(lambda: self.host.newly_dropped() or self.host.peers[0].dropped, self.host.poll_game))
        self.hs.drop_player(1)
        self.assertFalse(self.hs.players[1].alive)
        self.assertFalse(self.hs.dead)


class RemoteInputTests(unittest.TestCase):
    def test_one_shot_actions_accumulate_until_taken(self):
        remote = RemoteInput()
        base = {"mv": [1, 0], "aw": [10, 20], "fh": 1, "fp": 0, "rl": 0, "gr": 0, "ws": 1}
        remote.merge(dict(base, fp=1))
        remote.merge(dict(base, rl=1, sel="smg", ws=1))
        taken = remote.take()
        self.assertTrue(taken.fire_pressed and taken.reload and taken.fire_held)
        self.assertEqual((taken.select, taken.weapon_step), ("smg", 2))
        self.assertEqual(taken.aim_world, Vector2(10, 20))
        again = remote.take()
        self.assertFalse(again.fire_pressed or again.reload)
        self.assertTrue(again.fire_held)

    def test_invalid_values_are_ignored(self):
        remote = RemoteInput()
        remote.merge({"mv": [float("nan"), 0], "aw": [0, 0]})
        remote.merge({"mv": [float("inf"), 0], "aw": [0, 0]})
        remote.merge({"mv": "bad", "aw": None})
        remote.merge({"mv": [50, -50], "aw": [1, 1], "sel": "bazooka", "ws": "x"})
        taken = remote.take()
        self.assertEqual(taken.move, Vector2(1, -1))
        self.assertIsNone(taken.select)
        self.assertEqual(taken.weapon_step, 0)

    def test_garbage_lines_do_not_break_connection(self):
        import socket
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        raw = socket.create_connection(server.getsockname())
        accepted, _ = server.accept()
        conn = Connection(accepted)
        received = []
        raw.sendall(b'not json\n[1,2]\n{"t":"in"}\n{"t":')
        self.assertTrue(wait_for(lambda: received, lambda: received.extend(conn.poll())))
        self.assertEqual(received, [{"t": "in"}])
        raw.sendall(b'"x"}\n')
        self.assertTrue(wait_for(lambda: len(received) == 2, lambda: received.extend(conn.poll())))
        self.assertEqual(received[1], {"t": "x"})
        for sock in (raw, server):
            sock.close()
        conn.close()


class SnapshotTests(unittest.TestCase):
    def test_snapshot_survives_json_and_restores_objects(self):
        host = Session(seed=5, names=["A", "B"])
        client = Session(seed=5, names=["A", "B"], local_id=1, client=True)
        host.waves.break_timer = 999
        host.zombies.append(Zombie("runner", Vector2(500, 500), 1))
        host.barrels.append(Barrel(Vector2(700, 700)))
        host.players[1].give_weapon("shotgun")
        host.players[1].weapon.mag = 3
        snapshot = json.loads(json.dumps(build_snapshot(host)))
        apply_snapshot(client, snapshot)
        self.assertEqual(client.players[1].current, "shotgun")
        self.assertEqual(client.players[1].weapon.mag, 3)
        self.assertEqual(len(client.zombies), 1)
        # druhý snímek znovu použije stejné objekty (kvůli plynulé animaci)
        zombie = client.zombies[0]
        apply_snapshot(client, json.loads(json.dumps(build_snapshot(host))))
        self.assertIs(client.zombies[0], zombie)
        surface = pygame.Surface((1280, 720))
        client.draw(surface)

    def test_events_are_drained_once(self):
        host = Session(seed=5, names=["A", "B"])
        host.record_events = True
        host._blood(Vector2(10, 10), Vector2(1, 0), 3)
        self.assertGreater(len(build_snapshot(host)["ev"]), 0)
        self.assertEqual(build_snapshot(host)["ev"], [])


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "scores.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_three_boards_rank_independently(self):
        scores = HighScores(self.path, limit=3)
        scores.add(1000, 3, 10, "A")
        scores.add(500, 9, 20, "B", "coop")
        scores.add(200, 5, 90, "C")
        self.assertEqual([e["name"] for e in scores.top("score")], ["A", "B", "C"])
        self.assertEqual([e["name"] for e in scores.top("wave")], ["B", "C", "A"])
        self.assertEqual([e["name"] for e in scores.top("kills")], ["C", "B", "A"])
        self.assertEqual(scores.best_wave, 9)
        self.assertEqual(scores.top("wave")[0]["mode"], "coop")

    def test_result_can_enter_only_some_boards(self):
        scores = HighScores(self.path, limit=2)
        scores.add(1000, 5, 5, "A")
        scores.add(900, 4, 4, "B")
        rank = scores.add(100, 10, 50, "C")
        self.assertIsNone(rank)
        self.assertEqual(scores.last_ranks, {"score": None, "wave": 0, "kills": 0})
        reloaded = HighScores(self.path, limit=2)
        self.assertEqual(reloaded.top("wave")[0]["name"], "C")
        self.assertEqual(reloaded.top("kills")[0]["name"], "C")

    def test_old_file_format_is_upgraded(self):
        self.path.write_text(json.dumps({"entries": [
            {"score": 100, "wave": 2, "kills": 30, "date": "1.1.2025"},
            {"score": 300, "wave": 1, "kills": 5, "date": "2.1.2025"},
        ]}), encoding="utf-8")
        scores = HighScores(self.path)
        self.assertEqual([e["score"] for e in scores.top("score")], [300, 100])
        self.assertEqual([e["kills"] for e in scores.top("kills")], [30, 5])
        self.assertEqual(scores.top("score")[0]["name"], "")
        self.assertEqual(scores.top("score")[0]["mode"], "solo")

    def test_config_keeps_name_and_address(self):
        config = Config(self.path.with_name("config.json"))
        self.assertEqual(config.name, "Hráč")
        config.name, config.host_ip = "Franta", "192.168.0.5"
        config.save()
        reloaded = Config(config.path)
        self.assertEqual((reloaded.name, reloaded.host_ip), ("Franta", "192.168.0.5"))
        config.path.write_text('{"fullscreen": false, "name": "   ", "host_ip": 5}', encoding="utf-8")
        reloaded = Config(config.path)
        self.assertEqual((reloaded.name, reloaded.host_ip), ("Hráč", ""))

    def test_parse_address(self):
        self.assertEqual(game_module.parse_address("10.0.0.2"), ("10.0.0.2", 5555))
        self.assertEqual(game_module.parse_address(" host.local:6000 "), ("host.local", 6000))
        for bad in ("10.0.0.2:abc", "10.0.0.2:0", "10.0.0.2:70000", ":5555"):
            with self.assertRaises(ValueError):
                game_module.parse_address(bad)


class GameSmokeTests(unittest.TestCase):
    """Projde všechny obrazovky a ověří, že se nevyhodí výjimka."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        base = Path(self.dir.name)
        patches = [
            mock.patch.object(game_module, "Config", lambda: Config(base / "config.json")),
            mock.patch.object(game_module, "HighScores", lambda: HighScores(base / "scores.json")),
            # režim SCALED potřebuje renderer, který ovladač "dummy" nenabízí
            mock.patch.object(game_module.Game, "_create_window", lambda self: pygame.display.set_mode((1280, 720))),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.game = game_module.Game()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.game._leave_network)

    def key(self, key, char=""):
        return pygame.event.Event(pygame.KEYDOWN, key=key, unicode=char, mod=0)

    def run_state(self, state, events=(), frames=2):
        self.game._set_state(state)
        for _ in range(frames):
            getattr(self.game, f"_state_{self.game.state}")(DT, list(events))
            events = ()

    def test_menu_screens_render(self):
        for state in ("menu", "help", "leaderboard", "name", "mp_menu"):
            self.run_state(state)
        self.game.net_message = "chyba"
        self.run_state("mp_error")
        self.game.scores.add(100, 2, 3, "Test")
        for tab in range(3):
            self.game.board_index = tab
            self.run_state("leaderboard")

    def test_name_can_be_changed(self):
        self.game.text_input = game_module.ui.TextInput("", 12)
        events = [self.key(pygame.K_a + i, c) for i, c in enumerate("Mim")]
        events.append(self.key(pygame.K_RETURN))
        self.run_state("name", events, frames=1)
        self.assertEqual(self.game.config.name, "Mim")
        self.assertEqual(self.game.state, "menu")
        self.assertIn("Mim", self.game.menu_buttons.buttons[game_module.M_NAME].label)

    def test_solo_game_over_flow_records_score(self):
        game = self.game
        game._start_game()
        game.session.score, game.session.kills = 150, 7
        game.session.dead, game.session.death_timer = True, 0
        game.session.players[0].hp = 0
        game._state_playing(DT, [])
        self.assertEqual(game.state, "gameover")
        self.assertEqual(game.result.score, 150)
        self.assertEqual(game.scores.top("score")[0]["mode"], "solo")
        self.run_state("gameover")

    def test_two_game_instances_connect_through_the_menus(self):
        host_game = self.game
        client_game = game_module.Game()
        self.addCleanup(client_game._leave_network)
        client_game.config.name = "Kamarád"
        host_game._host_lobby()
        client_game.text_input = game_module.ui.TextInput(f"127.0.0.1:{host_game.host.port}", 40)
        client_game._state_mp_join(DT, [self.key(pygame.K_RETURN)])
        self.assertEqual(client_game.state, "mp_connecting")

        def frame():
            getattr(host_game, f"_state_{host_game.state}")(DT, [])
            getattr(client_game, f"_state_{client_game.state}")(DT, [])

        self.assertTrue(wait_for(lambda: client_game.state == "mp_client_lobby" and len(host_game.host.names) == 2, frame))
        host_game.host_lobby_buttons.selected = 0
        host_game._state_mp_host_lobby(DT, [self.key(pygame.K_RETURN)])
        self.assertEqual(host_game.state, "playing")
        self.assertTrue(wait_for(lambda: client_game.state == "playing", frame))
        for _ in range(60):
            frame()
            time.sleep(0.002)
        self.assertEqual(client_game.session.player.name, "Kamarád")
        self.assertGreater(client_game.session.time, 0.5)
        self.assertLess(client_game.session.players[0].pos.distance_to(host_game.session.players[0].pos), 5)
        client_game._to_menu()
        self.assertTrue(wait_for(lambda: host_game.session.players[1].alive is False, frame, timeout=3))
        host_game._to_menu()

    def test_client_is_told_when_host_leaves(self):
        host_game = self.game
        client_game = game_module.Game()
        self.addCleanup(client_game._leave_network)
        host_game._host_lobby()
        client_game.text_input = game_module.ui.TextInput(f"127.0.0.1:{host_game.host.port}", 40)
        client_game._state_mp_join(DT, [self.key(pygame.K_RETURN)])

        def frame():
            getattr(host_game, f"_state_{host_game.state}")(DT, [])
            getattr(client_game, f"_state_{client_game.state}")(DT, [])

        wait_for(lambda: client_game.state == "mp_client_lobby" and len(host_game.host.names) == 2, frame)
        host_game._state_mp_host_lobby(DT, [self.key(pygame.K_RETURN)])
        wait_for(lambda: client_game.state == "playing", frame)
        host_game._to_menu()
        self.assertTrue(wait_for(lambda: client_game.state == "mp_error", frame, timeout=3))

    def test_host_and_client_games_play_through_ui(self):
        host_game = self.game
        host_game._host_lobby()
        self.assertEqual(host_game.state, "mp_host_lobby")
        client = Client("Kamarád", "127.0.0.1", host_game.host.port)
        self.addCleanup(client.close)
        self.assertTrue(wait_for(lambda: len(host_game.host.names) == 2, host_game.host.poll_lobby, client.poll))
        host_game._start_hosted_game()
        self.assertEqual(host_game.mode, "host")
        self.assertTrue(wait_for(lambda: client.start_info, client.poll))
        for _ in range(30):
            host_game._state_playing(DT, [])
        self.assertGreater(host_game.session.time, 0.4)
        host_game._state_paused(DT, [])  # v multiplayeru hra běží i v pauze
        host_game._set_state("paused")
        host_game._state_paused(DT, [])
        host_game._to_menu()
        self.assertEqual(host_game.mode, "solo")
        self.assertTrue(wait_for(lambda: client.host_left or client.error, client.poll))


if __name__ == "__main__":
    unittest.main()
