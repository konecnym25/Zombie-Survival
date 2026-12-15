import os
import time
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402
from pygame.math import Vector2  # noqa: E402

from zombie_survival import settings as S  # noqa: E402
from zombie_survival import shop, ui  # noqa: E402
from zombie_survival.attachments import ATTACHMENTS, SLOTS  # noqa: E402
from zombie_survival.entities import Player, Zombie  # noqa: E402
from zombie_survival.net import Client, Host, RemoteInput  # noqa: E402
from zombie_survival.netstate import apply_snapshot, build_snapshot  # noqa: E402
from zombie_survival.panel import Panel  # noqa: E402
from zombie_survival.session import Input, Session  # noqa: E402
from zombie_survival.weapons import WEAPON_ORDER, WEAPONS, Weapon  # noqa: E402

DT = 1 / 60
FRONT = {"s": Vector2(0, 1), "n": Vector2(0, -1), "e": Vector2(1, 0), "w": Vector2(-1, 0)}


def setUpModule():
    pygame.font.init()


def shop_spot(session):
    """Místo těsně před stánkem, kde hráč stojí a nakupuje."""
    world = session.world
    return world.shop_pos + FRONT[world.stall_side] * 60


class WeaponAndAttachmentTests(unittest.TestCase):
    def test_weapon_lineup(self):
        self.assertEqual(len(WEAPON_ORDER), 8)
        self.assertEqual(set(WEAPON_ORDER), set(WEAPONS))
        for key in WEAPON_ORDER[1:]:
            spec = WEAPONS[key]
            self.assertGreater(spec.price, 0, key)
            self.assertGreater(spec.damage * spec.pellets, 0)
        self.assertEqual(WEAPONS["pistol"].price, 0)

    def test_attachments_change_stats_and_stack_across_slots(self):
        weapon = Weapon(WEAPONS["rifle"])
        base = weapon.spec
        weapon.attach("scope")
        weapon.attach("heavy")
        self.assertAlmostEqual(weapon.spec.spread, base.spread * 0.5)
        self.assertAlmostEqual(weapon.spec.damage, base.damage * 1.25)
        self.assertAlmostEqual(weapon.spec.range, base.range * 1.3 * 1.15)
        self.assertEqual(weapon.base, base)

    def test_slot_conflict_returns_previous_attachment(self):
        weapon = Weapon(WEAPONS["smg"])
        self.assertIsNone(weapon.attach("collimator"))
        self.assertEqual(weapon.attach("scope"), "collimator")
        self.assertEqual(weapon.attachments, {"optic": "scope"})

    def test_removing_extended_magazine_keeps_ammo(self):
        weapon = Weapon(WEAPONS["smg"], reserve=10)
        weapon.attach("extmag")
        weapon.mag = weapon.spec.mag_size
        self.assertEqual(weapon.mag, 48)
        weapon.detach("mag")
        self.assertEqual((weapon.mag, weapon.reserve), (32, 26))

    def test_every_attachment_has_valid_slot_and_stats(self):
        weapon = Weapon(WEAPONS["pistol"])
        for key, spec in ATTACHMENTS.items():
            self.assertIn(spec.slot, SLOTS)
            self.assertGreater(spec.price, 0)
            weapon.attach(key)
        self.assertEqual(set(weapon.attachments), set(SLOTS))

    def test_player_equip_and_unequip_through_backpack(self):
        player = Player(Vector2())
        self.assertFalse(player.equip("scope", "pistol"))  # nic v batohu
        player.add_attachment("scope")
        player.add_attachment("collimator")
        self.assertFalse(player.equip("scope", "sniper"))  # zbraň nevlastní
        self.assertTrue(player.equip("collimator", "pistol"))
        self.assertTrue(player.equip("scope", "pistol"))
        self.assertEqual(player.backpack, {"collimator": 1})
        self.assertTrue(player.unequip("pistol", "optic"))
        self.assertEqual(player.backpack, {"collimator": 1, "scope": 1})
        self.assertFalse(player.unequip("pistol", "optic"))


class ShopTests(unittest.TestCase):
    def setUp(self):
        self.player = Player(Vector2())
        self.player.cash = 5000

    def test_cannot_buy_far_away_or_without_cash(self):
        self.assertEqual(shop.buy(self.player, "att:scope", near_shop=False), "Jsi příliš daleko od obchodníka")
        self.player.cash = 10
        self.assertEqual(shop.buy(self.player, "att:scope", near_shop=True), "Nemáš dost peněz")
        self.assertEqual((self.player.cash, self.player.backpack), (10, {}))
        self.assertIsNotNone(shop.buy(self.player, "bogus", True))

    def test_buying_attachment_and_weapon(self):
        self.assertIsNone(shop.buy(self.player, "att:scope", True))
        self.assertEqual(self.player.backpack, {"scope": 1})
        self.assertEqual(self.player.cash, 5000 - ATTACHMENTS["scope"].price)
        self.assertIsNone(shop.buy(self.player, "wpn:sniper", True))
        self.assertEqual(self.player.current, "sniper")
        self.assertEqual(shop.buy(self.player, "wpn:sniper", True), "Tuto zbraň už máš")

    def test_supplies_are_refused_when_pointless(self):
        self.assertEqual(shop.buy(self.player, "sup:medkit", True), "Máš plné zdraví")
        self.assertEqual(shop.buy(self.player, "sup:ammo", True), "Munici máš plnou")
        self.player.grenades = S.GRENADE_MAX
        self.assertEqual(shop.buy(self.player, "sup:grenades", True), "Neuneseš víc granátů")
        self.assertEqual(self.player.cash, 5000)
        self.player.hp = 20
        self.player.grenades = 0
        self.player.give_weapon("smg")
        self.player.weapons["smg"].reserve = 0
        for item in ("sup:medkit", "sup:grenades", "sup:ammo"):
            self.assertIsNone(shop.buy(self.player, item, True))
        self.assertEqual(self.player.hp, 20 + shop.MEDKIT_HEAL)
        self.assertEqual(self.player.grenades, S.GRENADE_PACK)
        self.assertEqual(self.player.weapons["smg"].reserve, 64)

    def test_catalog_matches_weapons_and_attachments(self):
        self.assertEqual(len(shop.items_in("attachments")), len(ATTACHMENTS))
        self.assertEqual({i.id for i in shop.items_in("weapons")}, {f"wpn:{k}" for k in WEAPON_ORDER[1:]})

    def test_parse_action_rejects_garbage(self):
        good = [["buy", "att:scope"], ["equip", "scope", "pistol"], ["unequip", "pistol", "optic"]]
        for action in good:
            self.assertEqual(shop.parse_action(action), tuple(action))
        bad = [None, [], "buy", ["buy"], ["buy", "x"], ["equip", "scope"], ["equip", "scope", "gun"],
               ["unequip", "pistol", "tail"], ["buy", 5], ["drop", "all"], {"a": 1}]
        for action in bad:
            self.assertIsNone(shop.parse_action(action), action)


class StallAndSessionTests(unittest.TestCase):
    def test_stall_is_reachable_in_every_world(self):
        for seed in range(25):
            session = Session(seed=seed)
            world = session.world
            self.assertIn(world.stall, world.obstacles)
            spot = shop_spot(session)
            self.assertTrue(world.is_free(spot, 20), (seed, spot))
            self.assertFalse(any(b.colliderect(world.stall) for b in world.props_rects()))

    def test_cash_comes_from_kills_and_cleared_waves(self):
        session = Session(seed=1)
        session.waves.break_timer = 999
        player = session.player
        zombie = Zombie("brute", player.pos + Vector2(200, 0), 1)
        zombie.hp = 1
        session._on_kill(zombie, 0)
        self.assertEqual(player.cash, zombie.spec.score)
        session.waves.active, session.waves.wave, session.waves.queue = True, 3, []
        session.update(DT, Input())
        self.assertEqual(player.cash, zombie.spec.score + S.CLEAR_CASH * 3)

    def test_actions_only_work_next_to_the_stall(self):
        session = Session(seed=2)
        session.waves.break_timer = 999
        player = session.player
        player.cash = 1000
        self.assertEqual(session.apply_action(player, ["buy", "att:extmag"]), "Jsi příliš daleko od obchodníka")
        player.pos = shop_spot(session)
        self.assertTrue(session.near_shop(player))
        self.assertIsNone(session.apply_action(player, ["buy", "att:extmag"]))
        self.assertIsNone(session.apply_action(player, ["equip", "extmag", "pistol"]))
        self.assertEqual(player.weapons["pistol"].spec.mag_size, 18)
        self.assertIsNotNone(session.apply_action(player, ["buy", "att:nonsense"]))

    def test_actions_in_input_are_applied_for_remote_players(self):
        session = Session(seed=2, names=["A", "B"])
        session.waves.break_timer = 999
        other = session.players[1]
        other.cash = 500
        other.pos = shop_spot(session)
        remote = RemoteInput()
        remote.merge({"mv": [0, 0], "aw": [0, 0], "ac": [["buy", "att:scope"], ["buy", "bad"], ["equip", "scope", "pistol"]]})
        session.update(DT, Input(), {1: remote.take()})
        self.assertEqual(other.weapons["pistol"].attachments, {"optic": "scope"})
        self.assertEqual(other.cash, 500 - ATTACHMENTS["scope"].price)
        self.assertEqual(session.player.cash, 0)

    def test_new_weapons_fire_and_render(self):
        session = Session(seed=3)
        session.waves.break_timer = 999
        player = session.player
        surface = pygame.Surface((S.SCREEN_W, S.SCREEN_H))
        for key in WEAPON_ORDER:
            player.give_weapon(key)
            player.weapon.attach("scope")
            session.update(DT, Input(aim=Vector2(900, 300), fire_pressed=True, fire_held=True))
            session.update(DT, Input(aim=Vector2(900, 300)))
            session.draw(surface)
        ui.draw_hud(surface, session, 0)
        self.assertEqual(set(player.weapons), set(WEAPON_ORDER))


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(seed=4)
        self.session.waves.break_timer = 999
        self.player = self.session.player
        self.player.cash = 2000
        self.surface = pygame.Surface((S.SCREEN_W, S.SCREEN_H))
        self.panel = Panel(lambda action: self.session.apply_action(self.player, action))

    def draw(self):
        self.panel.draw(self.surface, self.session, DT)

    def click(self, zone_kind, arg=None):
        self.draw()
        for rect, zone in self.panel.zones:
            if zone[0] == zone_kind and (arg is None or zone[1] == arg):
                event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=rect.center, button=1)
                self.panel.handle(event, self.session)
                return
        self.fail(f"zóna {zone_kind} {arg} nenalezena")

    def test_buy_and_equip_by_clicking(self):
        self.panel.open("shop", self.player)
        self.click("buy", "att:scope")
        self.assertEqual(self.player.backpack, {})  # daleko od stánku
        self.assertFalse(self.panel.message_ok)
        self.player.pos = shop_spot(self.session)
        self.click("buy", "att:scope")
        self.assertEqual(self.player.backpack, {"scope": 1})
        self.assertTrue(self.panel.message_ok)
        self.click("category", "weapons")
        self.click("buy", "wpn:revolver")
        self.assertIn("revolver", self.player.weapons)

        self.panel.open("inventory", self.player)
        self.click("select", "pistol")
        self.click("equip", "scope")
        self.assertEqual(self.player.weapons["pistol"].attachments, {"optic": "scope"})
        self.click("unequip", "optic")
        self.assertEqual(self.player.backpack, {"scope": 1})

    def test_keyboard_navigation(self):
        self.panel.open("inventory", self.player)
        self.draw()
        key = lambda k: pygame.event.Event(pygame.KEYDOWN, key=k, unicode="", mod=0)  # noqa: E731
        self.assertFalse(self.panel.handle(key(pygame.K_TAB), self.session))
        self.assertEqual(self.panel.tab, "shop")
        self.draw()
        self.assertTrue(self.panel.handle(key(pygame.K_ESCAPE), self.session))
        self.player.give_weapon("smg")
        self.panel.handle(key(pygame.K_3), self.session)
        self.assertEqual(self.panel.selected, "smg")
        self.panel.handle(key(pygame.K_8), self.session)  # nevlastněná zbraň
        self.assertEqual(self.panel.selected, "smg")


class ShopNetworkTests(unittest.TestCase):
    def test_client_purchase_goes_through_host_and_comes_back(self):
        host = Host("H", port=0)
        client = Client("K", "127.0.0.1", host.port)
        self.addCleanup(host.close)
        self.addCleanup(client.close)
        deadline = time.time() + 5
        while not client.names and time.time() < deadline:
            host.poll_lobby()
            client.poll()
            time.sleep(0.005)
        names = host.start(11)
        hs = Session(seed=11, names=names)
        cs = Session(seed=11, names=names, local_id=1, client=True)
        hs.waves.break_timer = 999
        buyer = hs.players[1]
        buyer.cash = 400
        buyer.pos = shop_spot(hs)
        actions = [["buy", "att:heavy"], ["equip", "heavy", "pistol"]]
        for frame in range(40):
            client.send_input({"t": "in", "mv": [0, 0], "aw": [0, 0], "ac": actions if frame == 0 else []})
            time.sleep(0.003)
            hs.update(DT, Input(), host.poll_game())
            host.broadcast(build_snapshot(hs), droppable=True)
            time.sleep(0.003)
            for message in client.poll():
                if message.get("t") == "s":
                    apply_snapshot(cs, message)
        self.assertEqual(buyer.weapons["pistol"].attachments, {"barrel": "heavy"})
        me = cs.players[1]
        self.assertEqual(me.cash, 400 - ATTACHMENTS["heavy"].price)
        self.assertEqual(me.weapons["pistol"].attachments, {"barrel": "heavy"})
        self.assertAlmostEqual(me.weapon.spec.damage, WEAPONS["pistol"].damage * 1.25)


if __name__ == "__main__":
    unittest.main()
