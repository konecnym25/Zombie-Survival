"""Pomocné geometrické a kreslicí funkce."""
from __future__ import annotations

import math
from typing import Optional

import pygame
from pygame.math import Vector2


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def lerp_color(a, b, t: float):
    t = clamp(t, 0.0, 1.0)
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def push_out_of_rect(pos: Vector2, radius: float, rect: pygame.Rect) -> bool:
    """Vytlačí kruh (pos, radius) z obdélníku. Mění pos a vrací True při kolizi."""
    cx = min(max(pos.x, rect.left), rect.right)
    cy = min(max(pos.y, rect.top), rect.bottom)
    dx = pos.x - cx
    dy = pos.y - cy
    dist_sq = dx * dx + dy * dy
    if dist_sq >= radius * radius:
        return False
    if dist_sq > 1e-6:
        dist = math.sqrt(dist_sq)
        scale = (radius - dist) / dist
        pos.x += dx * scale
        pos.y += dy * scale
    else:
        # střed leží uvnitř obdélníku, vyjdeme nejbližší stranou
        gaps = (
            (pos.x - rect.left, "l"),
            (rect.right - pos.x, "r"),
            (pos.y - rect.top, "t"),
            (rect.bottom - pos.y, "b"),
        )
        side = min(gaps)[1]
        if side == "l":
            pos.x = rect.left - radius
        elif side == "r":
            pos.x = rect.right + radius
        elif side == "t":
            pos.y = rect.top - radius
        else:
            pos.y = rect.bottom + radius
    return True


def segment_circle_t(a: Vector2, b: Vector2, center: Vector2, radius: float) -> Optional[float]:
    """Parametr t (0..1) nejbližšího bodu úsečky a-b ke kruhu, nebo None, pokud ho úsečka mine."""
    ab = b - a
    length_sq = ab.length_squared()
    t = 0.0 if length_sq == 0 else clamp((center - a).dot(ab) / length_sq, 0.0, 1.0)
    closest = a + ab * t
    if closest.distance_squared_to(center) <= radius * radius:
        return t
    return None


def segment_rect_t(a: Vector2, b: Vector2, rect: pygame.Rect) -> Optional[float]:
    """Parametr t (0..1), kde úsečka a-b poprvé vstoupí do obdélníku, nebo None."""
    t0, t1 = 0.0, 1.0
    d = b - a
    for p, q, lo, hi in ((a.x, d.x, rect.left, rect.right), (a.y, d.y, rect.top, rect.bottom)):
        if abs(q) < 1e-9:
            if p < lo or p > hi:
                return None
        else:
            ta, tb = (lo - p) / q, (hi - p) / q
            if ta > tb:
                ta, tb = tb, ta
            t0, t1 = max(t0, ta), min(t1, tb)
            if t0 > t1:
                return None
    return t0


_shadow_cache = {}


def draw_shadow(surface: pygame.Surface, center, radius: int) -> None:
    key = int(radius)
    shadow = _shadow_cache.get(key)
    if shadow is None:
        shadow = pygame.Surface((key * 2 + 6, key * 2 + 6), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow, (0, 0, 0, 80), shadow.get_rect())
        _shadow_cache[key] = shadow
    surface.blit(shadow, (center[0] - shadow.get_width() // 2 + 3, center[1] - shadow.get_height() // 2 + 5))
