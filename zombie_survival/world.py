"""Mapa opuštěného města: bloky s budovami, ulice, překážky a vykreslení podlahy."""
from __future__ import annotations

import math
import random
from typing import List, Optional, Sequence, Tuple

import pygame
from pygame.math import Vector2

from . import settings as S
from .utils import push_out_of_rect

BLOCK_XS = (160, 920, 1680)
BLOCK_W = 560
BLOCK_YS = (160, 900)
BLOCK_H = 540

ASPHALT = (54, 55, 60)
SIDEWALK = (108, 108, 102)
SIDEWALK_LINE = (96, 96, 90)
CURB = (150, 150, 142)
ROOFS = ((92, 80, 74), (72, 82, 92), (98, 86, 68), (68, 76, 70), (88, 70, 76))
CAR_COLORS = ((120, 40, 36), (50, 70, 100), (95, 95, 90), (60, 85, 60), (130, 110, 50))


class World:
    def __init__(self, seed: Optional[int] = None):
        self.rng = random.Random(seed)
        self.width = S.WORLD_W
        self.height = S.WORLD_H
        self.spawn_point = Vector2(self.width / 2, self.height / 2)
        self.buildings: List[pygame.Rect] = self._make_buildings()
        self.props: List[tuple] = self._make_props()
        self.obstacles: List[pygame.Rect] = list(self.buildings) + [rect for _, rect in self.props]
        self.stall, self.stall_side = self._make_stall()
        self.obstacles.append(self.stall)
        self.shop_pos = Vector2(self.stall.center)
        self.ground = self._render()

    # ---------- generování ----------
    def _make_buildings(self) -> List[pygame.Rect]:
        rng = self.rng
        buildings = []
        for bx in BLOCK_XS:
            for by in BLOCK_YS:
                left, right = rng.randint(50, 100), rng.randint(50, 100)
                top, bottom = rng.randint(50, 100), rng.randint(50, 100)
                buildings.append(pygame.Rect(bx + left, by + top, BLOCK_W - left - right, BLOCK_H - top - bottom))
        return buildings

    def _make_props(self) -> List[tuple]:
        rng = self.rng
        props: List[tuple] = []
        keep_clear = pygame.Rect(0, 0, 440, 440)
        keep_clear.center = (int(self.spawn_point.x), int(self.spawn_point.y))
        margin = S.WORLD_MARGIN + 70
        kinds = ("car", "car", "crate", "dumpster", "barricade")
        for _ in range(600):
            if len(props) >= 26:
                break
            kind = rng.choice(kinds)
            w, h = {"car": (96, 46), "crate": (42, 42), "dumpster": (72, 40), "barricade": (112, 22)}[kind]
            if rng.random() < 0.5:
                w, h = h, w
            rect = pygame.Rect(rng.randint(margin, self.width - margin - w), rng.randint(margin, self.height - margin - h), w, h)
            if rect.colliderect(keep_clear):
                continue
            # mezery mezi překážkami musí být širší než největší zombík (průměr 44 px)
            if any(rect.colliderect(b.inflate(140, 140)) for b in self.buildings):
                continue
            if any(rect.colliderect(other.inflate(150, 150)) for _, other in props):
                continue
            props.append((kind, rect))
        return props

    def _make_stall(self) -> Tuple[pygame.Rect, str]:
        """Stánek obchodníka přisazený ke zdi některé budovy; před ním musí zůstat volné místo pro zákazníky."""
        rng = self.rng
        margin = S.WORLD_MARGIN + 60
        inner = pygame.Rect(margin, margin, self.width - 2 * margin, self.height - 2 * margin)
        buildings = list(self.buildings)
        rng.shuffle(buildings)
        for building in buildings:
            for side in rng.sample("snwe", 4):
                shift = rng.randint(-60, 60)
                if side in "sn":
                    rect = pygame.Rect(building.centerx - 50 + shift, building.bottom if side == "s" else building.top - 40, 100, 40)
                    front = pygame.Rect(rect.x, rect.bottom, rect.w, 80) if side == "s" else pygame.Rect(rect.x, rect.y - 80, rect.w, 80)
                else:
                    rect = pygame.Rect(building.right if side == "e" else building.left - 40, building.centery - 50 + shift, 40, 100)
                    front = pygame.Rect(rect.right, rect.y, 80, rect.h) if side == "e" else pygame.Rect(rect.x - 80, rect.y, 80, rect.h)
                if not (inner.contains(rect) and inner.contains(front)):
                    continue
                others = self.props_rects()
                if any(rect.colliderect(o.inflate(60, 60)) or front.colliderect(o) for o in others):
                    continue
                if any(rect.colliderect(b.inflate(60, 60)) or front.colliderect(b) for b in self.buildings if b is not building):
                    continue
                return rect, side
        rect = pygame.Rect(0, 0, 100, 40)  # nouzově vedle startu
        rect.center = (int(self.spawn_point.x), int(self.spawn_point.y) - 300)
        return rect, "s"

    def props_rects(self) -> List[pygame.Rect]:
        return [rect for _, rect in self.props]

    def _draw_stall(self, surf) -> None:
        rect, side = self.stall, self.stall_side
        self._shadow(surf, rect, 8)
        pygame.draw.rect(surf, (110, 76, 44), rect)
        horizontal = rect.width > rect.height
        length = rect.width if horizontal else rect.height
        awning = rect.inflate(-8, -8)
        for i in range(0, length - 8, 12):
            color = (205, 55, 45) if (i // 12) % 2 == 0 else (238, 232, 220)
            stripe = pygame.Rect(awning.x + i, awning.y, 12, awning.height) if horizontal else pygame.Rect(awning.x, awning.y + i, awning.width, 12)
            pygame.draw.rect(surf, color, stripe.clip(awning))
        pygame.draw.rect(surf, (60, 40, 22), rect, 3)
        # bedničky se zbožím na straně k zákazníkům
        for k in range(3):
            if side in "sn":
                box = pygame.Rect(rect.x + 14 + k * 30, rect.bottom if side == "s" else rect.y - 12, 22, 12)
            else:
                box = pygame.Rect(rect.right if side == "e" else rect.x - 12, rect.y + 14 + k * 30, 12, 22)
            pygame.draw.rect(surf, (150, 110, 60), box)
            pygame.draw.rect(surf, (70, 48, 26), box, 2)

    # ---------- vykreslení ----------
    def _render(self) -> pygame.Surface:
        rng = self.rng
        surf = pygame.Surface((self.width, self.height))
        surf.fill(ASPHALT)
        for _ in range(9000):
            shade = rng.choice(((46, 47, 52), (62, 63, 68), (50, 51, 55)))
            surf.fill(shade, (rng.randrange(self.width), rng.randrange(self.height), rng.randint(1, 3), rng.randint(1, 2)))

        for bx in BLOCK_XS:
            for by in BLOCK_YS:
                block = pygame.Rect(bx, by, BLOCK_W, BLOCK_H)
                surf.fill(SIDEWALK, block)
                for x in range(bx, bx + BLOCK_W, 70):
                    pygame.draw.line(surf, SIDEWALK_LINE, (x, by), (x, by + BLOCK_H))
                for y in range(by, by + BLOCK_H, 70):
                    pygame.draw.line(surf, SIDEWALK_LINE, (bx, y), (bx + BLOCK_W, y))
                pygame.draw.rect(surf, CURB, block, 5)

        self._draw_road_markings(surf)
        for building in self.buildings:
            self._draw_building(surf, building)
        for kind, rect in self.props:
            self._draw_prop(surf, kind, rect)
        self._draw_stall(surf)
        self._draw_border(surf)
        return surf

    def _draw_road_markings(self, surf) -> None:
        yellow = (190, 160, 40)
        for cx in (820, 1580):
            for y in range(0, self.height, 90):
                pygame.draw.rect(surf, yellow, (cx - 3, y, 6, 45))
        for x in range(0, self.width, 90):
            pygame.draw.rect(surf, yellow, (x, 797, 45, 6))
        white = (170, 170, 170)
        for cx in (820, 1580):  # přechody pro chodce u křižovatek
            for dx in range(-80, 81, 32):
                pygame.draw.rect(surf, white, (cx + dx - 8, 668, 16, 28))
                pygame.draw.rect(surf, white, (cx + dx - 8, 904, 16, 28))

    def _shadow(self, surf, rect: pygame.Rect, offset: int = 10) -> None:
        shadow = pygame.Surface(rect.size, pygame.SRCALPHA)
        shadow.fill((0, 0, 0, 90))
        surf.blit(shadow, rect.move(offset, offset))

    def _draw_building(self, surf, rect: pygame.Rect) -> None:
        rng = self.rng
        roof = rng.choice(ROOFS)
        dark = tuple(max(0, c - 28) for c in roof)
        light = tuple(min(255, c + 14) for c in roof)
        self._shadow(surf, rect, 14)
        pygame.draw.rect(surf, dark, rect)
        pygame.draw.rect(surf, roof, rect.inflate(-16, -16))
        pygame.draw.rect(surf, light, rect.inflate(-16, -16), 2)
        for _ in range(rng.randint(3, 6)):  # ventilace a světlíky
            w, h = rng.randint(28, 64), rng.randint(28, 64)
            vent = pygame.Rect(rng.randint(rect.left + 30, rect.right - 30 - w), rng.randint(rect.top + 30, rect.bottom - 30 - h), w, h)
            pygame.draw.rect(surf, dark, vent)
            pygame.draw.rect(surf, light, vent.inflate(-8, -8), 2)
            pygame.draw.line(surf, dark, vent.midleft, vent.midright, 2)
        for _ in range(rng.randint(2, 4)):  # začouzené skvrny
            burn = pygame.Surface((90, 60), pygame.SRCALPHA)
            pygame.draw.ellipse(burn, (0, 0, 0, 40), burn.get_rect())
            surf.blit(burn, (rng.randint(rect.left, rect.right - 90), rng.randint(rect.top, rect.bottom - 60)))

    def _draw_prop(self, surf, kind: str, rect: pygame.Rect) -> None:
        rng = self.rng
        self._shadow(surf, rect, 6)
        if kind == "car":
            body = rng.choice(CAR_COLORS)
            pygame.draw.rect(surf, body, rect, border_radius=10)
            if rect.width > rect.height:
                cabin = rect.inflate(-int(rect.width * 0.45), -14)
            else:
                cabin = rect.inflate(-14, -int(rect.height * 0.45))
            pygame.draw.rect(surf, tuple(max(0, c - 40) for c in body), cabin, border_radius=6)
            pygame.draw.rect(surf, (25, 30, 36), cabin.inflate(-8, -8), border_radius=4)
            pygame.draw.rect(surf, (20, 20, 20), rect, 2, border_radius=10)
        elif kind == "crate":
            pygame.draw.rect(surf, (128, 92, 52), rect)
            pygame.draw.rect(surf, (84, 58, 30), rect, 3)
            pygame.draw.line(surf, (84, 58, 30), rect.topleft, rect.bottomright, 3)
            pygame.draw.line(surf, (84, 58, 30), rect.topright, rect.bottomleft, 3)
        elif kind == "dumpster":
            pygame.draw.rect(surf, (46, 92, 62), rect, border_radius=3)
            pygame.draw.rect(surf, (28, 60, 40), rect, 3, border_radius=3)
            if rect.width > rect.height:
                pygame.draw.line(surf, (28, 60, 40), rect.midtop, rect.midbottom, 3)
            else:
                pygame.draw.line(surf, (28, 60, 40), rect.midleft, rect.midright, 3)
        else:  # barikáda s pruhy
            pygame.draw.rect(surf, (230, 230, 230), rect)
            length = max(rect.width, rect.height)
            for i in range(0, length, 20):
                stripe = pygame.Rect(rect.x + i, rect.y, 10, rect.height) if rect.width > rect.height else pygame.Rect(rect.x, rect.y + i, rect.width, 10)
                pygame.draw.rect(surf, (200, 60, 40), stripe.clip(rect))
            pygame.draw.rect(surf, (40, 40, 40), rect, 2)

    def _draw_border(self, surf) -> None:
        m = S.WORLD_MARGIN
        wall, edge = (34, 32, 31), (88, 80, 72)
        for rect in ((0, 0, self.width, m), (0, self.height - m, self.width, m), (0, 0, m, self.height), (self.width - m, 0, m, self.height)):
            pygame.draw.rect(surf, wall, rect)
        pygame.draw.rect(surf, edge, (m - 3, m - 3, self.width - 2 * m + 6, self.height - 2 * m + 6), 3)

    def add_decal(self, pos: Vector2, radius: float, color=(80, 14, 14)) -> None:
        rng = self.rng
        for _ in range(rng.randint(3, 6)):
            offset = Vector2(rng.uniform(-radius, radius), rng.uniform(-radius, radius))
            pygame.draw.circle(self.ground, color, (int(pos.x + offset.x), int(pos.y + offset.y)), rng.randint(2, max(3, int(radius * 0.55))))

    # ---------- kolize ----------
    def blocked_point(self, point: Vector2) -> bool:
        m = S.WORLD_MARGIN
        if point.x < m or point.y < m or point.x > self.width - m or point.y > self.height - m:
            return True
        probe = pygame.Rect(int(point.x) - 5, int(point.y) - 5, 10, 10)
        return probe.collidelist(self.obstacles) != -1

    def resolve_circle(self, pos: Vector2, radius: float) -> None:
        """Vytlačí kruh z překážek a drží ho uvnitř mapy."""
        box = pygame.Rect(int(pos.x - radius) - 1, int(pos.y - radius) - 1, int(radius * 2) + 3, int(radius * 2) + 3)
        for index in box.collidelistall(self.obstacles):
            push_out_of_rect(pos, radius, self.obstacles[index])
        m = S.WORLD_MARGIN
        pos.x = max(m + radius, min(self.width - m - radius, pos.x))
        pos.y = max(m + radius, min(self.height - m - radius, pos.y))

    def steer(self, pos: Vector2, direction: Vector2, radius: float, side: int) -> Tuple[Vector2, int]:
        """Najde volný směr, když je přímá cesta blokovaná. Vrací (směr, strana obcházení).

        Nejdřív se zkoušejí všechny úhly na zvolené straně, na opačnou se přejde jen
        když je celá zablokovaná. Díky tomu zombík mezi stranami nepřepíná a neuvízne.
        """
        reach = radius + 22
        for sign in (side, -side):
            for degrees in (45, 90, 135):
                candidate = direction.rotate(degrees * sign)
                if not self.blocked_point(pos + candidate * reach):
                    return candidate, sign
        return direction.rotate(90 * side), side

    def shorter_side(self, pos: Vector2, direction: Vector2, radius: float, default: int) -> int:
        """Strana (+1/-1), kterou je kratší obejít překážku stojící v cestě."""
        point = pos + direction * (radius + 22)
        probe = pygame.Rect(int(point.x) - 5, int(point.y) - 5, 10, 10)
        index = probe.collidelist(self.obstacles)
        if index == -1:
            return default
        rect = self.obstacles[index]
        corners = [Vector2(rect.topleft), Vector2(rect.topright), Vector2(rect.bottomleft), Vector2(rect.bottomright)]
        extent = {}
        for sign in (1, -1):
            tangent = direction.rotate(90 * sign)
            extent[sign] = max((corner - pos).dot(tangent) for corner in corners)
        return 1 if extent[1] <= extent[-1] else -1

    # ---------- náhodné body ----------
    def is_free(self, point: Vector2, radius: float = 30) -> bool:
        m = S.WORLD_MARGIN + radius
        if not (m <= point.x <= self.width - m and m <= point.y <= self.height - m):
            return False
        box = pygame.Rect(int(point.x - radius), int(point.y - radius), int(radius * 2), int(radius * 2))
        return box.collidelist(self.obstacles) == -1

    def spawn_position(self, player_pos: Vector2, view: pygame.Rect, others: Sequence[Vector2] = ()) -> Vector2:
        """Bod mimo obrazovku; z několika kandidátů se bere ten nejblíž hráči.

        others jsou pozice dalších hráčů (multiplayer): zombík se nesmí objevit v jejich záběru.
        """
        rng = self.rng
        hidden = [view.inflate(120, 120)]
        for other in others:
            rect = pygame.Rect(0, 0, S.SCREEN_W + 120, S.SCREEN_H + 120)
            rect.center = (int(other.x), int(other.y))
            hidden.append(rect)
        anchors = [player_pos, *others]
        candidates = []
        for _ in range(60):
            point = Vector2(rng.uniform(0, self.width), rng.uniform(0, self.height))
            if not self.is_free(point, 28) or any(r.collidepoint(point) for r in hidden):
                continue
            if any(point.distance_to(a) < 400 for a in anchors):
                continue
            candidates.append(point)
            if len(candidates) >= 6:
                break
        if candidates:
            return min(candidates, key=lambda p: p.distance_squared_to(player_pos))
        for _ in range(200):
            point = Vector2(rng.uniform(0, self.width), rng.uniform(0, self.height))
            if self.is_free(point, 28) and all(point.distance_to(a) > 250 for a in anchors):
                return point
        return Vector2(S.WORLD_MARGIN + 40, S.WORLD_MARGIN + 40)

    def random_free_point(self, near: Vector2, min_dist: float, max_dist: float) -> Vector2:
        rng = self.rng
        for _ in range(100):
            angle = rng.uniform(0, math.tau)
            point = near + Vector2(math.cos(angle), math.sin(angle)) * rng.uniform(min_dist, max_dist)
            if self.is_free(point, 30):
                return point
        return Vector2(self.spawn_point)
