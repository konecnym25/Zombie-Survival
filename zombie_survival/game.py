"""Hlavní aplikace: menu, nápověda, hra, pauza a obrazovka Game Over."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import List, Optional

import pygame
from pygame.math import Vector2

from . import settings as S
from . import ui
from .config import Config
from .entities import Zombie
from .highscore import HighScores
from .session import Input, Session
from .sound import SoundBank

CONTROLS = (
    ("W A S D", "pohyb"),
    ("Myš", "míření"),
    ("Levé tlačítko myši", "střelba (u automatických zbraní lze držet)"),
    ("R", "přebití zbraně"),
    ("1 – 4  /  kolečko myši", "výběr zbraně"),
    ("ESC  /  P", "pauza"),
    ("M", "vypnout / zapnout zvuk"),
    ("F11  /  Alt + Enter", "celá obrazovka"),
)

TIPS = (
    "Sbírej lékárničky (kříž), munici (náboje) a nové zbraně (modrá bedna).",
    "Na začátku každé vlny se objeví zásobovací bedna, šipka ukáže, kde leží.",
    "Zombíci jsou pomalejší než ty. Neustále se pohybuj a využívej překážky.",
)


@dataclass
class Result:
    score: int
    wave: int
    kills: int
    rank: Optional[int]
    new_record: bool


class Game:
    def __init__(self) -> None:
        pygame.mixer.pre_init(22050, -16, 2, 512)
        pygame.init()
        pygame.display.set_caption(S.TITLE)
        self.config = Config()
        self.fullscreen = self.config.fullscreen
        self._focus_grace = 0.0
        self.screen = self._create_window()
        self.clock = pygame.time.Clock()
        self.sound = SoundBank()
        self.scores = HighScores()
        self.session: Optional[Session] = None
        self.result: Optional[Result] = None
        self.running = True
        self.time = 0.0
        self.state = "menu"

        cx = S.SCREEN_W // 2
        self.menu_buttons = ui.ButtonList(["Hrát", "Ovládání", "", "Konec"], cx, 330)
        self.pause_buttons = ui.ButtonList(["Pokračovat", "", "Hlavní menu"], cx, 290)
        self.over_buttons = ui.ButtonList(["Hrát znovu", "Hlavní menu"], cx, 560, width=300)
        self._update_fullscreen_labels()
        self.vignette = ui.make_vignette((S.SCREEN_W, S.SCREEN_H), strength=210)
        self.dim = pygame.Surface((S.SCREEN_W, S.SCREEN_H))
        self.dim.fill((0, 0, 0))
        self.dim.set_alpha(170)
        self.menu_zombies = self._make_menu_zombies()
        self._set_state("menu")

    # ---------- pomocné ----------
    def _create_window(self) -> pygame.Surface:
        flags = pygame.SCALED | (pygame.FULLSCREEN if self.fullscreen else 0)
        return pygame.display.set_mode((S.SCREEN_W, S.SCREEN_H), flags)

    def _toggle_fullscreen(self) -> None:
        self.fullscreen = not self.fullscreen
        self.config.fullscreen = self.fullscreen
        self.config.save()
        self.screen = self._create_window()
        pygame.mouse.set_visible(self.state != "playing")
        self._focus_grace = 1.0  # změna režimu může krátce vyvolat ztrátu focusu, což by hru zbytečně pozastavilo
        self._update_fullscreen_labels()

    def _update_fullscreen_labels(self) -> None:
        label = "Celá obrazovka: " + ("ZAP" if self.fullscreen else "VYP")
        self.menu_buttons.buttons[2].label = label
        self.pause_buttons.buttons[1].label = label

    def _make_menu_zombies(self) -> List[Zombie]:
        rng = random.Random(7)
        zombies = []
        for i in range(9):
            kind = rng.choice(("normal", "normal", "runner", "brute"))
            zombie = Zombie(kind, Vector2(rng.uniform(0, S.SCREEN_W), rng.uniform(60, S.SCREEN_H - 60)), 1, rng)
            zombie.walk_speed = rng.uniform(25, 60)
            zombies.append(zombie)
        return zombies

    def _set_state(self, state: str) -> None:
        self.state = state
        pygame.mouse.set_visible(state != "playing")

    def _start_game(self) -> None:
        self.session = Session(self.sound)
        self.result = None
        self._set_state("playing")

    def _finish_game(self) -> None:
        session = self.session
        previous_best = self.scores.best_score
        rank = self.scores.add(session.score, session.wave_number, session.kills)
        self.result = Result(session.score, session.wave_number, session.kills, rank, session.score > previous_best and session.score > 0)
        self.over_buttons.selected = 0
        self._set_state("gameover")

    def run(self) -> None:
        while self.running:
            dt = min(self.clock.tick(S.FPS) / 1000.0, 0.05)
            self.time += dt
            self._focus_grace = max(0.0, self._focus_grace - dt)
            events = []
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                elif event.type == pygame.KEYDOWN:
                    alt_enter = event.key == pygame.K_RETURN and event.mod & pygame.KMOD_ALT
                    if event.key == pygame.K_F11 or alt_enter:
                        self._toggle_fullscreen()
                        continue
                    if event.key == pygame.K_m:
                        self.sound.toggle_mute()
                events.append(event)
            getattr(self, f"_state_{self.state}")(dt, events)
            pygame.display.flip()
        pygame.quit()

    # ---------- stavy ----------
    def _state_menu(self, dt: float, events) -> None:
        for event in events:
            choice = self.menu_buttons.handle(event)
            if choice == 0:
                self._start_game()
                return
            if choice == 1:
                self._set_state("help")
                return
            if choice == 2:
                self._toggle_fullscreen()
            elif choice == 3:
                self.running = False
                return
        self._draw_menu_background(dt)
        ui.draw_text(self.screen, "ZOMBIE", 150, (200, 30, 30), (S.SCREEN_W // 2, 130), "center", bold=True)
        ui.draw_text(self.screen, "SURVIVAL", 110, (235, 235, 235), (S.SCREEN_W // 2, 235), "center", bold=True)
        self.menu_buttons.draw(self.screen)
        if self.scores.best_score:
            text = f"Nejlepší skóre: {self.scores.best_score}   (nejvyšší vlna: {self.scores.best_wave})"
            ui.draw_text(self.screen, text, 30, ui.GOLD, (S.SCREEN_W // 2, S.SCREEN_H - 60), "center")

    def _state_help(self, dt: float, events) -> None:
        for event in events:
            if event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                self._set_state("menu")
                return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        ui.draw_text(self.screen, "OVLÁDÁNÍ", 80, (220, 50, 40), (S.SCREEN_W // 2, 90), "center", bold=True)
        y = 170
        for keys, action in CONTROLS:
            ui.draw_text(self.screen, keys, 34, ui.GOLD, (S.SCREEN_W // 2 - 20, y), "topright")
            ui.draw_text(self.screen, action, 34, ui.WHITE, (S.SCREEN_W // 2 + 20, y), "topleft")
            y += 44
        y += 16
        for tip in TIPS:
            ui.draw_text(self.screen, tip, 26, ui.GREY, (S.SCREEN_W // 2, y), "center")
            y += 32
        ui.draw_text(self.screen, "Stiskni libovolnou klávesu pro návrat", 28, ui.WHITE, (S.SCREEN_W // 2, S.SCREEN_H - 40), "center")

    def _gather_input(self, events) -> Input:
        inp = Input()
        keys = pygame.key.get_pressed()
        inp.move = Vector2(
            (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT]),
            (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (keys[pygame.K_w] or keys[pygame.K_UP]),
        )
        inp.aim = Vector2(pygame.mouse.get_pos())
        inp.fire_held = pygame.mouse.get_pressed()[0]
        weapon_keys = {pygame.K_1: "pistol", pygame.K_2: "shotgun", pygame.K_3: "smg", pygame.K_4: "rifle"}
        for event in events:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_r:
                    inp.reload = True
                elif event.key in weapon_keys:
                    inp.select = weapon_keys[event.key]
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                inp.fire_pressed = True
            elif event.type == pygame.MOUSEWHEEL:
                inp.weapon_step -= event.y
        return inp

    def _state_playing(self, dt: float, events) -> None:
        for event in events:
            pause_key = event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_p)
            focus_lost = event.type == pygame.WINDOWFOCUSLOST and self._focus_grace <= 0
            if pause_key or focus_lost:
                self.pause_buttons.selected = 0
                self._set_state("paused")
                return
        session = self.session
        session.update(dt, self._gather_input(events))
        self._draw_session()
        ui.draw_crosshair(self.screen, pygame.mouse.get_pos(), 0 if session.dead else session.player.weapon.spec.spread)
        if session.finished:
            self._finish_game()

    def _draw_session(self) -> None:
        self.session.draw(self.screen)
        ui.draw_hud(self.screen, self.session, self.scores.best_score)

    def _state_paused(self, dt: float, events) -> None:
        for event in events:
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_p):
                self._set_state("playing")
                return
            choice = self.pause_buttons.handle(event)
            if choice == 0:
                self._set_state("playing")
                return
            if choice == 1:
                self._toggle_fullscreen()
            elif choice == 2:
                self._set_state("menu")
                return
        self._draw_session()
        self.screen.blit(self.dim, (0, 0))
        ui.draw_text(self.screen, "PAUZA", 110, ui.WHITE, (S.SCREEN_W // 2, 190), "center", bold=True)
        self.pause_buttons.draw(self.screen)

    def _state_gameover(self, dt: float, events) -> None:
        for event in events:
            choice = self.over_buttons.handle(event)
            if choice == 0:
                self._start_game()
                return
            if choice == 1:
                self._set_state("menu")
                return
        self.session.update(dt, Input(aim=Vector2(pygame.mouse.get_pos())))
        self.session.draw(self.screen)
        self.screen.blit(self.dim, (0, 0))
        result = self.result
        cx = S.SCREEN_W // 2
        ui.draw_text(self.screen, "KONEC HRY", 120, (210, 35, 35), (cx, 100), "center", bold=True)
        ui.draw_text(self.screen, f"Skóre: {result.score}", 64, ui.WHITE, (cx, 190), "center")
        ui.draw_text(self.screen, f"Dosažená vlna: {result.wave}     Zabití zombíci: {result.kills}", 34, ui.GREY, (cx, 245), "center")
        if result.new_record:
            pulse = 0.65 + 0.35 * math.sin(self.time * 6)
            color = tuple(int(c * pulse) for c in ui.GOLD)
            ui.draw_text(self.screen, "NOVÝ REKORD!", 56, color, (cx, 300), "center", bold=True)
        ui.draw_text(self.screen, "Nejlepší výsledky", 32, ui.WHITE, (cx, 355), "center")
        for i, entry in enumerate(self.scores.entries):
            mine = result.rank == i
            color = ui.GOLD if mine else ui.GREY
            line = f"{i + 1}.   {entry['score']:>6} b.    vlna {entry['wave']}    {entry['date']}"
            ui.draw_text(self.screen, line, 30, color, (cx, 395 + i * 31), "center")
        self.over_buttons.draw(self.screen)

    # ---------- pozadí menu ----------
    def _draw_menu_background(self, dt: float) -> None:
        self.screen.fill((22, 18, 20))
        for y in range(0, S.SCREEN_H, 4):
            shade = 18 + int(14 * y / S.SCREEN_H)
            pygame.draw.line(self.screen, (shade + 6, shade, shade), (0, y), (S.SCREEN_W, y), 4)
        origin = Vector2()
        for zombie in self.menu_zombies:
            zombie.idle_walk(dt, Vector2(zombie.walk_speed, 0))
            if zombie.pos.x > S.SCREEN_W + 60:
                zombie.pos.x = -60
            zombie.draw(self.screen, origin)
        self.screen.blit(self.vignette, (0, 0))


def main() -> None:
    Game().run()
