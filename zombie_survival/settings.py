"""Globální konstanty hry."""

TITLE = "Zombie Survival"
SCREEN_W = 1280
SCREEN_H = 720
FPS = 60

WORLD_W = 2400
WORLD_H = 1600
WORLD_MARGIN = 36  # tloušťka ohrazení kolem mapy

PLAYER_RADIUS = 16
PLAYER_SPEED = 175.0
PLAYER_MAX_HP = 100
PLAYER_HIT_COOLDOWN = 0.35  # krátká nezranitelnost po zásahu
MAX_PLAYERS = 4
NET_PORT = 5555
NAME_MAX_LEN = 12

GRENADE_START = 2
GRENADE_MAX = 6
GRENADE_PACK = 2
GRENADE_FUSE = 1.6
GRENADE_THROW_SPEED = 520.0
GRENADE_RADIUS = 150
GRENADE_DAMAGE = 140
BARREL_RADIUS = 160
BARREL_DAMAGE = 120
BARREL_COUNT = 6
EXPLOSION_PLAYER_DAMAGE = 40  # poškození hráče uprostřed výbuchu (u okraje klesá)

SHOP_RANGE = 130  # jak blízko stánku musí hráč být, aby mohl nakupovat
CLEAR_CASH = 50  # peníze za přežitou vlnu = CLEAR_CASH * číslo vlny (každému živému hráči)

HEALTH_PACK_HEAL = 35
WAVE_CLEAR_HEAL = 15
WAVE_CLEAR_BONUS = 100  # bonus za vlnu = WAVE_CLEAR_BONUS * číslo vlny

HIGHSCORE_LIMIT = 10
