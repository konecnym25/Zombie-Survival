"""Kreslení textu, tlačítka, HUD a pomocné efekty."""
from __future__ import annotations

import functools
import math
from typing import List, Optional

import pygame
from pygame.math import Vector2

from . import settings as S
from .highscore import MODE_TITLES
from .utils import lerp_color
from .weapons import WEAPON_ORDER, WEAPONS

WHITE = (240, 240, 240)
GREY = (150, 150, 155)
RED = (200, 40, 40)
GOLD = (255, 205, 70)

SLOT_NAMES = {
    "pistol": "Pistole", "shotgun": "Brokovnice", "smg": "Samopal", "rifle": "Puška",
    "revolver": "Revolver", "combat": "Bojová", "lmg": "Kulomet", "sniper": "Odstřel.",
}


@functools.lru_cache(maxsize=None)
def get_font(size: int, bold: bool = False) -> pygame.font.Font:
    font = pygame.font.Font(None, size)
    font.set_bold(bold)
    return font


def draw_text(surface, text, size, color, pos, anchor="topleft", shadow=True, bold=False, alpha=255):
    font = get_font(size, bold)
    img = font.render(text, True, color)
    rect = img.get_rect(**{anchor: pos})
    if alpha < 255:
        img.set_alpha(alpha)
    if shadow:
        shade = font.render(text, True, (0, 0, 0))
        if alpha < 255:
            shade.set_alpha(alpha)
        surface.blit(shade, rect.move(2, 2))
    surface.blit(img, rect)
    return rect


def make_vignette(size, color=(0, 0, 0), strength=190) -> pygame.Surface:
    """Ztmavení okrajů obrazovky; gradient se spočítá v malém rozlišení a zvětší."""
    sw, sh = 64, 36
    small = pygame.Surface((sw, sh), pygame.SRCALPHA)
    cx, cy = (sw - 1) / 2, (sh - 1) / 2
    for y in range(sh):
        for x in range(sw):
            d = math.hypot((x - cx) / cx, (y - cy) / cy) / 1.2
            a = int(strength * max(0.0, min(1.0, (d - 0.4) / 0.6)) ** 1.5)
            small.set_at((x, y), (*color, a))
    return pygame.transform.smoothscale(small, size)


class Button:
    def __init__(self, label: str, rect: pygame.Rect):
        self.label = label
        self.rect = rect

    def draw(self, surface, selected: bool) -> None:
        fill = (120, 25, 25) if selected else (35, 35, 40)
        border = (230, 70, 60) if selected else (90, 90, 96)
        pygame.draw.rect(surface, fill, self.rect, border_radius=8)
        pygame.draw.rect(surface, border, self.rect, 3, border_radius=8)
        draw_text(surface, self.label, 38, WHITE if selected else (200, 200, 205), self.rect.center, "center")


class ButtonList:
    """Svislé menu ovladatelné myší i klávesnicí."""

    def __init__(self, labels: List[str], center_x: int, top: int, width: int = 340, height: int = 54, gap: int = 14):
        self.buttons = [
            Button(label, pygame.Rect(center_x - width // 2, top + i * (height + gap), width, height))
            for i, label in enumerate(labels)
        ]
        self.selected = 0

    def handle(self, event: pygame.event.Event) -> Optional[int]:
        """Vrátí index aktivovaného tlačítka nebo None."""
        count = len(self.buttons)
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_w):
                self.selected = (self.selected - 1) % count
            elif event.key in (pygame.K_DOWN, pygame.K_s):
                self.selected = (self.selected + 1) % count
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                return self.selected
        elif event.type == pygame.MOUSEMOTION:
            for i, button in enumerate(self.buttons):
                if button.rect.collidepoint(event.pos):
                    self.selected = i
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i, button in enumerate(self.buttons):
                if button.rect.collidepoint(event.pos):
                    self.selected = i
                    return i
        return None

    def draw(self, surface) -> None:
        for i, button in enumerate(self.buttons):
            button.draw(surface, i == self.selected)


def draw_bar(surface, rect, ratio, fill, back=(30, 10, 10), border=(0, 0, 0)):
    pygame.draw.rect(surface, back, rect, border_radius=4)
    inner = rect.copy()
    inner.width = int(rect.width * max(0.0, min(1.0, ratio)))
    if inner.width > 0:
        pygame.draw.rect(surface, fill, inner, border_radius=4)
    pygame.draw.rect(surface, border, rect, 2, border_radius=4)


def draw_infinity(surface, midright, width: int, color) -> None:
    """Symbol nekonečna nakreslený jako lemniskáta (výchozí font ho neumí)."""
    a = width / 2
    cx, cy = midright[0] - a, midright[1]
    points = []
    for i in range(48):
        t = i * math.tau / 48
        k = 1 + math.sin(t) ** 2
        points.append((cx + a * math.cos(t) / k, cy + a * math.sin(t) * math.cos(t) / k))
    pygame.draw.lines(surface, (0, 0, 0), True, [(x + 2, y + 2) for x, y in points], 4)
    pygame.draw.lines(surface, color, True, points, 4)


def draw_hud(surface, session, best_score: int) -> None:
    player = session.player
    weapon = player.weapon
    spec = weapon.spec

    # zdraví
    ratio = player.hp / player.max_hp
    color = lerp_color((200, 40, 40), (70, 190, 70), ratio)
    bar = pygame.Rect(20, 20, 280, 26)
    draw_bar(surface, bar, ratio, color)
    draw_text(surface, f"ZDRAVÍ  {max(0, int(player.hp))}", 24, WHITE, bar.center, "center")
    if not player.alive and not session.dead:
        focus = session.camera_focus()
        text = f"Padl jsi, sleduješ: {focus.name or 'spoluhráče'}. Po konci vlny se oživíš."
        draw_text(surface, text, 30, GOLD, (S.SCREEN_W // 2, S.SCREEN_H - 120), "center")

    # skóre a vlna
    draw_text(surface, f"Skóre: {session.score}", 44, WHITE, (S.SCREEN_W - 20, 16), "topright")
    draw_text(surface, f"Rekord: {max(best_score, session.score)}", 26, GOLD, (S.SCREEN_W - 20, 58), "topright")
    draw_text(surface, f"Vlna {session.waves.wave}", 36, (230, 120, 100), (S.SCREEN_W - 20, 86), "topright")
    draw_text(surface, f"Zombíků zbývá: {session.zombies_remaining}", 26, GREY, (S.SCREEN_W - 20, 120), "topright")

    # zbraně
    slot_w, slot_h, gap = 106, 46, 4
    total = len(WEAPON_ORDER) * slot_w + (len(WEAPON_ORDER) - 1) * gap
    left = (S.SCREEN_W - total) // 2 - 20
    top = S.SCREEN_H - slot_h - 14
    for i, key in enumerate(WEAPON_ORDER):
        rect = pygame.Rect(left + i * (slot_w + gap), top, slot_w, slot_h)
        owned = key in player.weapons
        current = key == player.current
        fill = (95, 30, 30) if current else (28, 28, 32)
        pygame.draw.rect(surface, fill, rect, border_radius=6)
        pygame.draw.rect(surface, (230, 90, 70) if current else (70, 70, 76), rect, 3 if current else 2, border_radius=6)
        label_color = WHITE if owned else (85, 85, 90)
        draw_text(surface, str(i + 1), 22, GOLD if owned else (85, 85, 90), (rect.x + 7, rect.centery), "midleft")
        draw_text(surface, SLOT_NAMES[key] if owned else "???", 20, label_color, (rect.x + 22, rect.centery), "midleft", shadow=owned)
        if owned and player.weapons[key].attachments:
            for n in range(len(player.weapons[key].attachments)):
                pygame.draw.circle(surface, GOLD, (rect.right - 10 - n * 8, rect.y + 7), 3)

    # munice
    mag_color = RED if weapon.mag == 0 else WHITE
    draw_text(surface, spec.name, 28, GREY, (S.SCREEN_W - 20, S.SCREEN_H - 100), "topright")
    draw_text(surface, f"{weapon.mag}", 64, mag_color, (S.SCREEN_W - 110, S.SCREEN_H - 20), "bottomright")
    if spec.infinite:
        draw_infinity(surface, (S.SCREEN_W - 20, S.SCREEN_H - 40), 36, GREY)
        draw_text(surface, "/", 38, GREY, (S.SCREEN_W - 64, S.SCREEN_H - 26), "bottomright")
    else:
        draw_text(surface, f"/ {weapon.reserve}", 38, GREY, (S.SCREEN_W - 20, S.SCREEN_H - 26), "bottomright")
    if weapon.reloading:
        bar = pygame.Rect(S.SCREEN_W - 220, S.SCREEN_H - 118, 200, 10)
        draw_bar(surface, bar, weapon.reload_progress, (230, 200, 80), back=(30, 30, 30))
        draw_text(surface, "PŘEBÍJENÍ", 22, (230, 200, 80), (bar.left - 8, bar.centery), "midright")
    elif weapon.mag == 0 and not weapon.has_ammo():
        draw_text(surface, "BEZ MUNICE", 28, RED, (S.SCREEN_W - 20, S.SCREEN_H - 130), "topright")

    _draw_effect_panel(surface, session)
    _draw_team(surface, session)
    _draw_grenades(surface, player)
    _draw_beacons(surface, session)
    _draw_banner(surface, session)


def _clock(seconds: float) -> str:
    seconds = max(0, int(math.ceil(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _draw_effect_panel(surface, session) -> None:
    """Aktivní bonus (s odpočtem) nebo čas do dalšího bonusu u horního okraje."""
    effects = session.effects
    spec = effects.spec
    cx = S.SCREEN_W // 2
    if spec:
        pulse = 0.75 + 0.25 * math.sin(session.time * 7)
        color = tuple(int(c * pulse) for c in spec.color)
        draw_text(surface, spec.name, 34, color, (cx, 18), "midtop", bold=True)
        bar = pygame.Rect(cx - 130, 52, 260, 10)
        draw_bar(surface, bar, effects.remaining / spec.duration, spec.color, back=(30, 30, 30))
        draw_text(surface, f"{effects.remaining:0.0f} s", 22, WHITE, (bar.right + 8, bar.centery), "midleft")
    else:
        draw_text(surface, f"Další bonus za {_clock(effects.countdown)}", 24, GREY, (cx, 18), "midtop")


def _draw_team(surface, session) -> None:
    if not session.multi:
        return
    y = 56
    for p in session.players:
        name = p.name or f"Hráč {p.pid + 1}"
        mark = "" if p.connected else " (odpojen)"
        dead = not p.alive
        label_color = (110, 110, 115) if dead else p.color
        draw_text(surface, f"{name}{mark}", 22, label_color, (20, y), "topleft")
        bar = pygame.Rect(150, y + 3, 90, 12)
        draw_bar(surface, bar, p.hp / p.max_hp, lerp_color((200, 40, 40), (70, 190, 70), p.hp / p.max_hp))
        draw_text(surface, f"{p.kills}", 22, GOLD, (252, y), "topleft")
        y += 24


def _draw_grenades(surface, player) -> None:
    left, mid = 20, S.SCREEN_H - 58
    draw_text(surface, f"$ {player.cash}", 34, GOLD, (left, mid - 40), "midleft")
    pygame.draw.circle(surface, (70, 94, 58), (left + 12, mid), 11)
    pygame.draw.circle(surface, (30, 42, 28), (left + 12, mid), 11, 2)
    pygame.draw.rect(surface, (190, 190, 190), (left + 9, mid - 17, 6, 7))
    color = WHITE if player.grenades else (120, 120, 125)
    draw_text(surface, f"x {player.grenades}", 34, color, (left + 32, mid), "midleft")
    draw_text(surface, "G / pravé tl.", 20, GREY, (left, mid + 20), "topleft")
    draw_text(surface, "I = inventář", 20, GREY, (left, mid + 36), "topleft")


def _draw_beacons(surface, session) -> None:
    view = pygame.Rect(0, 0, S.SCREEN_W, S.SCREEN_H)
    inner = view.inflate(-90, -90)
    center = Vector2(view.center)
    targets = [(p.pos, p.color) for p in session.pickups if p.beacon]
    targets.append((session.world.shop_pos, GOLD))
    for target, color in targets:
        screen_pos = target - session.camera
        if view.collidepoint(screen_pos):
            continue
        direction = screen_pos - center
        if direction.length_squared() == 0:
            continue
        scale = min(
            (inner.width / 2) / max(abs(direction.x), 1e-6),
            (inner.height / 2) / max(abs(direction.y), 1e-6),
        )
        tip = center + direction * scale
        norm = direction.normalize()
        perp = Vector2(-norm.y, norm.x)
        points = [tip + norm * 16, tip - norm * 8 + perp * 12, tip - norm * 8 - perp * 12]
        pygame.draw.polygon(surface, color, points)
        pygame.draw.polygon(surface, (0, 0, 0), points, 2)
        if color == GOLD:
            draw_text(surface, "$", 26, GOLD, tip - norm * 30, "center")


def _draw_banner(surface, session) -> None:
    banner = session.banner
    if banner is None:
        return
    title, subtitle, remaining, total, color = banner
    fade = min(1.0, remaining / 0.5, (total - remaining) / 0.3 + 0.01)
    alpha = int(255 * max(0.0, fade))
    draw_text(surface, title, 84, color, (S.SCREEN_W // 2, 170), "center", bold=True, alpha=alpha)
    if subtitle:
        draw_text(surface, subtitle, 36, WHITE, (S.SCREEN_W // 2, 225), "center", alpha=alpha)


class TextInput:
    """Jednoduché textové pole: píše se přes KEYDOWN, Enter potvrdí, Esc zruší."""

    def __init__(self, text: str = "", max_len: int = 12, allowed=None):
        self.text = text[:max_len]
        self.max_len = max_len
        self.allowed = allowed  # funkce znak -> bool, None = jakýkoliv tisknutelný znak

    def handle(self, event: pygame.event.Event) -> Optional[str]:
        """Vrátí 'ok' (Enter), 'cancel' (Esc) nebo None."""
        if event.type != pygame.KEYDOWN:
            return None
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            return "ok"
        if event.key == pygame.K_ESCAPE:
            return "cancel"
        if event.key == pygame.K_BACKSPACE:
            self.text = self.text[:-1]
        elif event.unicode and event.unicode.isprintable() and len(self.text) < self.max_len:
            if self.allowed is None or self.allowed(event.unicode):
                self.text += event.unicode
        return None

    def draw(self, surface, center, width: int = 520, time: float = 0.0) -> None:
        rect = pygame.Rect(0, 0, width, 60)
        rect.center = center
        pygame.draw.rect(surface, (30, 30, 36), rect, border_radius=8)
        pygame.draw.rect(surface, (230, 70, 60), rect, 3, border_radius=8)
        cursor = "_" if int(time * 2) % 2 == 0 else " "
        draw_text(surface, self.text + cursor, 44, WHITE, rect.center, "center")


def draw_leaderboard(surface, scores, board: str, cx: int, top: int, highlight: Optional[int] = None,
                     rows: int = 10, row_h: int = 34, show_date: bool = True) -> None:
    """Tabulka jednoho žebříčku; sloupec, podle kterého se řadí, je zvýrazněný."""
    columns = (("score", cx - 20, "topright", "Skóre"), ("wave", cx + 80, "topright", "Vlna"), ("kills", cx + 190, "topright", "Zabití"))
    draw_text(surface, "#", 26, GREY, (cx - 440, top), "topleft")
    draw_text(surface, "Jméno", 26, GREY, (cx - 395, top), "topleft")
    for key, x, anchor, title in columns:
        draw_text(surface, title, 26, GOLD if key == board else GREY, (x, top), anchor)
    draw_text(surface, "Režim", 26, GREY, (cx + 225, top), "topleft")
    if show_date:
        draw_text(surface, "Datum", 26, GREY, (cx + 320, top), "topleft")
    pygame.draw.line(surface, (90, 90, 96), (cx - 450, top + 28), (cx + 450, top + 28), 2)
    entries = scores.top(board, rows)
    if not entries:
        draw_text(surface, "Zatím žádné výsledky", 30, GREY, (cx, top + 80), "center")
    for i, entry in enumerate(entries):
        y = top + 38 + i * row_h
        base = GOLD if i == highlight else WHITE
        draw_text(surface, f"{i + 1}.", 28, base, (cx - 440, y), "topleft")
        draw_text(surface, entry.get("name") or "-", 28, base, (cx - 395, y), "topleft")
        for key, x, anchor, _ in columns:
            draw_text(surface, str(entry[key]), 28, GOLD if (key == board and i != highlight) else base, (x, y), anchor)
        draw_text(surface, MODE_TITLES.get(entry.get("mode", "solo"), "sólo"), 26, GREY if i != highlight else base, (cx + 225, y), "topleft")
        if show_date:
            draw_text(surface, entry["date"], 26, GREY if i != highlight else base, (cx + 320, y), "topleft")


def draw_crosshair(surface, pos, spread: float = 0.0) -> None:
    x, y = int(pos[0]), int(pos[1])
    gap = 6 + int(spread)
    color = (255, 240, 200)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        start = (x + dx * gap, y + dy * gap)
        end = (x + dx * (gap + 9), y + dy * (gap + 9))
        pygame.draw.line(surface, (0, 0, 0), start, end, 5)
        pygame.draw.line(surface, color, start, end, 3)
    pygame.draw.circle(surface, color, (x, y), 2)
