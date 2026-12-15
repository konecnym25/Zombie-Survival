"""Obrazovka inventáře a obchodu: seznam zbraní, sloty pro přílepky, batoh a zboží obchodníka."""
from __future__ import annotations

from typing import Callable, List, Optional, Tuple

import pygame

from . import settings as S
from . import shop
from . import ui
from .attachments import ATTACHMENTS, SLOT_TITLES, SLOTS
from .weapons import WEAPON_ORDER, WEAPONS

PANEL = pygame.Rect(90, 50, 1100, 620)
ROW_H = 50
MESSAGE_TIME = 2.5

Zone = Tuple[pygame.Rect, tuple]


class Panel:
    """Stav a vykreslení panelu. Klik na prvek vyvolá `do_action` (nákup, nasazení, sundání přílepku)."""

    def __init__(self, do_action: Callable[[tuple], Optional[str]]):
        self.do_action = do_action
        self.tab = "inventory"
        self.category = shop.CATEGORIES[0]
        self.selected = "pistol"
        self.message = ""
        self.message_ok = True
        self.message_time = 0.0
        self.zones: List[Zone] = []

    def open(self, tab: str, player) -> None:
        self.tab = tab
        self.message = ""
        self.selected = player.current

    def _say(self, text: str, ok: bool) -> None:
        self.message, self.message_ok, self.message_time = text, ok, MESSAGE_TIME

    # ---------- vstup ----------
    def handle(self, event: pygame.event.Event, session) -> bool:
        """Vrátí True, pokud se má panel zavřít."""
        player = session.player
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_i):
                return True
            if event.key == pygame.K_TAB:
                self.tab = "shop" if self.tab == "inventory" else "inventory"
            elif pygame.K_1 <= event.key < pygame.K_1 + len(WEAPON_ORDER):
                key = WEAPON_ORDER[event.key - pygame.K_1]
                if key in player.weapons:
                    self.selected = key
            elif event.key == pygame.K_e and self.tab == "shop":
                return True
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for rect, zone in self.zones:
                if rect.collidepoint(event.pos):
                    self._click(zone, session)
                    break
        return False

    def _click(self, zone: tuple, session) -> None:
        player = session.player
        kind = zone[0]
        if kind == "tab":
            self.tab = zone[1]
        elif kind == "category":
            self.category = zone[1]
        elif kind == "select":
            self.selected = zone[1]
        elif kind == "buy":
            reason = shop.check_buy(player, zone[1], session.near_shop(player))
            if reason:
                self._say(reason, False)
            else:
                self.do_action(("buy", zone[1]))
                self._say(f"Koupeno: {shop.ITEMS[zone[1]].name}", True)
        elif kind == "equip":
            if self.selected not in player.weapons:
                self._say("Nejdřív vyber zbraň, kterou vlastníš", False)
            elif ATTACHMENTS[zone[1]].slot not in SLOTS:
                self._say("Přílepek nejde nasadit", False)
            else:
                self.do_action(("equip", zone[1], self.selected))
                self._say(f"Nasazeno: {ATTACHMENTS[zone[1]].name}", True)
        elif kind == "unequip":
            self.do_action(("unequip", self.selected, zone[1]))
            self._say("Přílepek sundán do batohu", True)

    # ---------- vykreslení ----------
    def draw(self, surface: pygame.Surface, session, dt: float) -> None:
        player = session.player
        if self.selected not in player.weapons:
            self.selected = player.current
        self.message_time = max(0.0, self.message_time - dt)
        self.zones = []
        pygame.draw.rect(surface, (22, 22, 27), PANEL, border_radius=12)
        pygame.draw.rect(surface, (230, 70, 60), PANEL, 3, border_radius=12)

        near = session.near_shop(player)
        for i, (tab, title) in enumerate((("inventory", "Inventář"), ("shop", "Obchod"))):
            rect = pygame.Rect(PANEL.x + 24 + i * 200, PANEL.y + 16, 190, 44)
            self._button(surface, rect, title, self.tab == tab, ("tab", tab))
        ui.draw_text(surface, f"$ {player.cash}", 44, ui.GOLD, (PANEL.right - 28, PANEL.y + 38), "midright")
        hint = "Tab = přepnout     Esc / I = zavřít"
        ui.draw_text(surface, hint, 22, ui.GREY, (PANEL.centerx + 60, PANEL.y + 38), "center")

        if self.tab == "inventory":
            self._draw_inventory(surface, player)
        else:
            self._draw_shop(surface, player, near)
        if self.message_time > 0:
            color = (120, 220, 120) if self.message_ok else (240, 110, 100)
            ui.draw_text(surface, self.message, 30, color, (PANEL.centerx, PANEL.bottom - 28), "center")

    def _button(self, surface, rect, label, active, zone) -> None:
        pygame.draw.rect(surface, (120, 25, 25) if active else (38, 38, 44), rect, border_radius=8)
        pygame.draw.rect(surface, (230, 70, 60) if active else (90, 90, 96), rect, 2, border_radius=8)
        ui.draw_text(surface, label, 30, ui.WHITE if active else (190, 190, 195), rect.center, "center")
        self.zones.append((rect, zone))

    def _draw_inventory(self, surface, player) -> None:
        top = PANEL.y + 84
        # zbraně
        ui.draw_text(surface, "Zbraně", 28, ui.GREY, (PANEL.x + 24, top), "topleft")
        for i, key in enumerate(WEAPON_ORDER):
            rect = pygame.Rect(PANEL.x + 24, top + 34 + i * 56, 300, 50)
            owned = key in player.weapons
            selected = key == self.selected
            fill = (70, 32, 32) if selected else (32, 32, 38)
            pygame.draw.rect(surface, fill, rect, border_radius=6)
            pygame.draw.rect(surface, (230, 90, 70) if selected else (70, 70, 76), rect, 2, border_radius=6)
            ui.draw_text(surface, str(i + 1), 26, ui.GOLD if owned else (85, 85, 90), (rect.x + 10, rect.centery), "midleft")
            if owned:
                weapon = player.weapons[key]
                active = "  (v ruce)" if key == player.current else ""
                ui.draw_text(surface, WEAPONS[key].name + active, 26, ui.WHITE, (rect.x + 34, rect.y + 6), "topleft")
                reserve = "neomezeně" if weapon.spec.infinite else str(weapon.reserve)
                ui.draw_text(surface, f"{weapon.mag}/{weapon.spec.mag_size}   zásoba: {reserve}", 20, ui.GREY, (rect.x + 34, rect.y + 28), "topleft")
                for n in range(len(weapon.attachments)):
                    pygame.draw.circle(surface, ui.GOLD, (rect.right - 14 - n * 12, rect.centery), 4)
                self.zones.append((rect, ("select", key)))
            else:
                ui.draw_text(surface, "???", 26, (85, 85, 90), (rect.x + 34, rect.centery), "midleft")

        # vybraná zbraň
        weapon = player.weapons[self.selected]
        spec, base = weapon.spec, weapon.base
        mx = PANEL.x + 350
        ui.draw_text(surface, spec.name, 34, ui.WHITE, (mx, top), "topleft", bold=True)
        rows = (
            ("Damage", f"{round(spec.damage, 1):g}" + (f" x {spec.pellets}" if spec.pellets > 1 else ""), spec.damage / base.damage),
            ("Rychlost palby", f"{spec.fire_rate:.1f}/s", spec.fire_rate / base.fire_rate),
            ("Zásobník", f"{spec.mag_size}", spec.mag_size / base.mag_size),
            ("Přebíjení", f"{spec.reload_time:.1f} s", base.reload_time / spec.reload_time),
            ("Rozptyl", f"{spec.spread:.1f}°", base.spread / spec.spread),
            ("Dostřel", f"{spec.range:.0f}", spec.range / base.range),
        )
        for i, (label, value, ratio) in enumerate(rows):
            y = top + 48 + i * 26
            color = (120, 220, 120) if ratio > 1.001 else ui.WHITE
            ui.draw_text(surface, label, 24, ui.GREY, (mx, y), "topleft")
            ui.draw_text(surface, value, 24, color, (mx + 230, y), "topright")
        ui.draw_text(surface, "Přílepky (klik = sundat)", 26, ui.GREY, (mx, top + 218), "topleft")
        for i, slot in enumerate(SLOTS):
            rect = pygame.Rect(mx, top + 250 + i * 58, 250, 52)
            key = weapon.attachments.get(slot)
            pygame.draw.rect(surface, (32, 32, 38), rect, border_radius=6)
            pygame.draw.rect(surface, ui.GOLD if key else (70, 70, 76), rect, 2, border_radius=6)
            ui.draw_text(surface, SLOT_TITLES[slot], 20, ui.GREY, (rect.x + 10, rect.y + 5), "topleft")
            if key:
                ui.draw_text(surface, ATTACHMENTS[key].name, 26, ui.WHITE, (rect.x + 10, rect.y + 24), "topleft")
                self.zones.append((rect, ("unequip", slot)))
            else:
                ui.draw_text(surface, "- prázdný -", 24, (90, 90, 96), (rect.x + 10, rect.y + 26), "topleft")

        # batoh
        bx = PANEL.x + 640
        ui.draw_text(surface, "Batoh (klik = nasadit na vybranou zbraň)", 24, ui.GREY, (bx, top), "topleft")
        if not player.backpack:
            ui.draw_text(surface, "Prázdný. Přílepky koupíš u obchodníka.", 24, (110, 110, 115), (bx, top + 40), "topleft")
        for i, (key, count) in enumerate(sorted(player.backpack.items())):
            rect = pygame.Rect(bx, top + 34 + i * 62, 410, 56)
            spec = ATTACHMENTS[key]
            pygame.draw.rect(surface, (32, 32, 38), rect, border_radius=6)
            pygame.draw.rect(surface, (90, 90, 96), rect, 2, border_radius=6)
            ui.draw_text(surface, f"{spec.name}  x{count}   [{SLOT_TITLES[spec.slot]}]", 26, ui.WHITE, (rect.x + 10, rect.y + 5), "topleft")
            ui.draw_text(surface, spec.desc, 21, ui.GREY, (rect.x + 10, rect.y + 31), "topleft")
            self.zones.append((rect, ("equip", key)))
        ui.draw_text(surface, f"Granáty: {player.grenades} / {S.GRENADE_MAX}", 28, ui.WHITE, (bx, PANEL.bottom - 110), "topleft")
        ui.draw_text(surface, f"Zabití: {player.kills}", 28, ui.WHITE, (bx, PANEL.bottom - 78), "topleft")

    def _draw_shop(self, surface, player, near: bool) -> None:
        top = PANEL.y + 84
        for i, category in enumerate(shop.CATEGORIES):
            rect = pygame.Rect(PANEL.x + 24 + i * 170, top, 160, 40)
            self._button(surface, rect, shop.CATEGORY_TITLES[category], self.category == category, ("category", category))
        status = "Obchodník tě vítá. Co to bude?" if near else "Jsi daleko od stánku, nakupovat můžeš jen u obchodníka."
        ui.draw_text(surface, status, 24, ui.GOLD if near else (240, 130, 100), (PANEL.right - 28, top + 20), "midright")
        for i, item in enumerate(shop.items_in(self.category)):
            rect = pygame.Rect(PANEL.x + 24, top + 56 + i * 58, PANEL.width - 48, 52)
            reason = shop.check_buy(player, item.id, near)
            affordable = player.cash >= item.price
            pygame.draw.rect(surface, (32, 32, 38), rect, border_radius=6)
            pygame.draw.rect(surface, (90, 160, 90) if reason is None else (70, 70, 76), rect, 2, border_radius=6)
            name_color = ui.WHITE if reason is None else (140, 140, 145)
            ui.draw_text(surface, item.name, 28, name_color, (rect.x + 14, rect.y + 5), "topleft")
            ui.draw_text(surface, item.desc, 22, ui.GREY, (rect.x + 14, rect.y + 29), "topleft")
            owned = ""
            if item.id.startswith("att:"):
                count = player.backpack.get(item.id[4:], 0)
                owned = f"v batohu: {count}" if count else ""
            elif item.id.startswith("wpn:") and item.id[4:] in player.weapons:
                owned = "vlastníš"
            if owned:
                ui.draw_text(surface, owned, 22, ui.GREY, (rect.right - 160, rect.centery), "midright")
            ui.draw_text(surface, f"$ {item.price}", 32, ui.GOLD if affordable else (200, 80, 70), (rect.right - 16, rect.centery), "midright")
            self.zones.append((rect, ("buy", item.id)))
