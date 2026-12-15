"""Hlavní aplikace: menu, žebříčky, multiplayer, nápověda, hra, pauza a obrazovka Game Over."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pygame
from pygame.math import Vector2

from . import settings as S
from . import ui
from .config import Config, clean_name
from .entities import PLAYER_COLORS, Zombie
from .highscore import BOARD_TITLES, BOARDS, HighScores
from .net import Client, Host, local_ip
from .netstate import apply_snapshot, build_snapshot
from .panel import Panel
from .session import Input, Session
from .sound import SoundBank
from .weapons import WEAPON_ORDER

CONTROLS = (
    ("W A S D", "pohyb"),
    ("Myš", "míření"),
    ("Levé tlačítko myši", "střelba (u automatických zbraní lze držet)"),
    ("G  /  pravé tlačítko myši", "hod granátu (dolétne ke kurzoru)"),
    ("R", "přebití zbraně"),
    ("1 – 8  /  kolečko myši", "výběr zbraně"),
    ("I  /  Tab", "inventář a přílepky na zbraně"),
    ("E", "obchod (u stánku obchodníka)"),
    ("ESC  /  P", "pauza"),
    ("M", "vypnout / zapnout zvuk"),
    ("F11  /  Alt + Enter", "celá obrazovka"),
)

TIPS = (
    "Za zabité zombíky a přežité vlny dostáváš peníze. Najdeš je na šipce se symbolem $ u stánku obchodníka.",
    "Přílepky (optika, zásobník, hlaveň) vylepšují zbraně; nasadíš je v inventáři (I).",
    "Červené sudy vybuchují, když do nich střelíš nebo hodíš granát. Drž se od nich dál!",
    "Každou minutu přijde bonus pro celý tým. Multiplayer: hostitel dá ostatním svou IP adresu (port 5555).",
)

(M_PLAY, M_MULTI, M_BOARDS, M_HELP, M_NAME, M_FULL, M_QUIT) = range(7)
TEXT_STATES = ("name", "mp_join")


@dataclass
class Result:
    score: int
    wave: int
    kills: int
    rank: Optional[int]
    new_record: bool
    ranks: Dict[str, Optional[int]] = field(default_factory=dict)
    players: List[Tuple[str, int]] = field(default_factory=list)


def parse_address(text: str) -> Tuple[str, int]:
    """'host' nebo 'host:port' -> (host, port). Při špatném portu vyhodí ValueError."""
    text = text.strip()
    host, sep, port = text.rpartition(":")
    if not sep:
        return text, S.NET_PORT
    value = int(port)
    if not (0 < value < 65536) or not host:
        raise ValueError(text)
    return host, value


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
        self.host: Optional[Host] = None
        self.client: Optional[Client] = None
        self.net_message = ""
        self.join_error = ""
        self.connect_target = ""
        self.text_input = ui.TextInput()
        self.panel = Panel(self._do_action)
        self.pending_actions: List[list] = []
        self.board_index = 0

        cx = S.SCREEN_W // 2
        self.menu_buttons = ui.ButtonList(["Hrát", "Multiplayer", "Žebříčky", "Ovládání", "", "", "Konec"], cx, 285, height=44, gap=10)
        self.multi_buttons = ui.ButtonList(["Hostovat hru", "Připojit se", "Zpět"], cx, 330)
        self.host_lobby_buttons = ui.ButtonList(["Spustit hru", "Zpět"], cx, 560, width=300)
        self.client_lobby_buttons = ui.ButtonList(["Odpojit"], cx, 560, width=300)
        self.back_buttons = ui.ButtonList(["Zpět"], cx, 630, width=240)
        self.pause_buttons = ui.ButtonList(["Pokračovat", "", "Hlavní menu"], cx, 290)
        self.over_buttons = ui.ButtonList(["Hrát znovu", "Hlavní menu"], cx, 580, width=300)
        self._update_labels()
        self.vignette = ui.make_vignette((S.SCREEN_W, S.SCREEN_H), strength=210)
        self.dim = pygame.Surface((S.SCREEN_W, S.SCREEN_H))
        self.dim.fill((0, 0, 0))
        self.dim.set_alpha(170)
        self.menu_zombies = self._make_menu_zombies()
        self._set_state("menu")

    # ---------- pomocné ----------
    @property
    def mode(self) -> str:
        if self.host is not None and self.session is not None:
            return "host"
        if self.client is not None and self.session is not None:
            return "client"
        return "solo"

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
        self._update_labels()

    def _update_labels(self) -> None:
        label = "Celá obrazovka: " + ("ZAP" if self.fullscreen else "VYP")
        self.menu_buttons.buttons[M_FULL].label = label
        self.menu_buttons.buttons[M_NAME].label = f"Jméno: {self.config.name}"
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
        self.session = Session(self.sound, names=[self.config.name])
        self.result = None
        self._set_state("playing")

    def _finish_game(self) -> None:
        session = self.session
        previous_best = self.scores.best_score
        mode = "coop" if session.multi else "solo"
        rank = self.scores.add(session.score, session.wave_number, session.kills, self.config.name, mode)
        players = [(p.name, p.kills) for p in session.players] if session.multi else []
        self.result = Result(
            session.score, session.wave_number, session.kills, rank,
            session.score > previous_best and session.score > 0, dict(self.scores.last_ranks), players,
        )
        labels = ["Hlavní menu"] if session.multi else ["Hrát znovu", "Hlavní menu"]
        self.over_buttons = ui.ButtonList(labels, S.SCREEN_W // 2, 580, width=300)
        self._set_state("gameover")

    def _leave_network(self) -> None:
        if self.host is not None:
            self.host.close()
            self.host = None
        if self.client is not None:
            self.client.close()
            self.client = None

    def _to_menu(self) -> None:
        self._leave_network()
        self.session = None
        self.pause_buttons.selected = 0
        self._set_state("menu")

    def _show_error(self, message: str) -> None:
        self._leave_network()
        self.session = None
        self.net_message = message
        self._set_state("mp_error")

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
                    if event.key == pygame.K_m and self.state not in TEXT_STATES:
                        self.sound.toggle_mute()
                events.append(event)
            getattr(self, f"_state_{self.state}")(dt, events)
            pygame.display.flip()
        self._leave_network()
        pygame.quit()

    # ---------- menu ----------
    def _state_menu(self, dt: float, events) -> None:
        for event in events:
            choice = self.menu_buttons.handle(event)
            if choice == M_PLAY:
                self._start_game()
                return
            if choice == M_MULTI:
                self.multi_buttons.selected = 0
                self._set_state("mp_menu")
                return
            if choice == M_BOARDS:
                self._set_state("leaderboard")
                return
            if choice == M_HELP:
                self._set_state("help")
                return
            if choice == M_NAME:
                self.text_input = ui.TextInput(self.config.name, S.NAME_MAX_LEN)
                self._set_state("name")
                return
            if choice == M_FULL:
                self._toggle_fullscreen()
            elif choice == M_QUIT:
                self.running = False
                return
        self._draw_menu_background(dt)
        ui.draw_text(self.screen, "ZOMBIE", 150, (200, 30, 30), (S.SCREEN_W // 2, 110), "center", bold=True)
        ui.draw_text(self.screen, "SURVIVAL", 110, (235, 235, 235), (S.SCREEN_W // 2, 210), "center", bold=True)
        self.menu_buttons.draw(self.screen)
        if self.scores.best_score:
            text = f"Nejlepší skóre: {self.scores.best_score}   (nejvyšší vlna: {self.scores.best_wave})"
            ui.draw_text(self.screen, text, 28, ui.GOLD, (S.SCREEN_W // 2, S.SCREEN_H - 24), "center")

    def _state_help(self, dt: float, events) -> None:
        for event in events:
            if event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                self._set_state("menu")
                return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        ui.draw_text(self.screen, "OVLÁDÁNÍ", 80, (220, 50, 40), (S.SCREEN_W // 2, 70), "center", bold=True)
        y = 120
        for keys, action in CONTROLS:
            ui.draw_text(self.screen, keys, 30, ui.GOLD, (S.SCREEN_W // 2 - 20, y), "topright")
            ui.draw_text(self.screen, action, 30, ui.WHITE, (S.SCREEN_W // 2 + 20, y), "topleft")
            y += 34
        y += 14
        for tip in TIPS:
            ui.draw_text(self.screen, tip, 24, ui.GREY, (S.SCREEN_W // 2, y), "center")
            y += 28
        ui.draw_text(self.screen, "Stiskni libovolnou klávesu pro návrat", 28, ui.WHITE, (S.SCREEN_W // 2, S.SCREEN_H - 30), "center")

    def _state_name(self, dt: float, events) -> None:
        for event in events:
            result = self.text_input.handle(event)
            if result == "ok":
                name = clean_name(self.text_input.text)
                if name:
                    self.config.name = name
                    self.config.save()
                    self._update_labels()
                self._set_state("menu")
                return
            if result == "cancel":
                self._set_state("menu")
                return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        cx = S.SCREEN_W // 2
        ui.draw_text(self.screen, "JMÉNO HRÁČE", 80, (220, 50, 40), (cx, 170), "center", bold=True)
        self.text_input.draw(self.screen, (cx, 320), time=self.time)
        ui.draw_text(self.screen, "Zobrazuje se v žebříčcích a v multiplayeru", 28, ui.GREY, (cx, 390), "center")
        ui.draw_text(self.screen, "Enter = uložit     Esc = zpět", 28, ui.WHITE, (cx, S.SCREEN_H - 60), "center")

    # ---------- žebříčky ----------
    def _state_leaderboard(self, dt: float, events) -> None:
        cx = S.SCREEN_W // 2
        tabs = [pygame.Rect(cx - 315 + i * 210, 120, 200, 44) for i in range(len(BOARDS))]
        for event in events:
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_RIGHT, pygame.K_d, pygame.K_TAB):
                    self.board_index = (self.board_index + 1) % len(BOARDS)
                elif event.key in (pygame.K_LEFT, pygame.K_a):
                    self.board_index = (self.board_index - 1) % len(BOARDS)
                elif event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    self._set_state("menu")
                    return
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for i, rect in enumerate(tabs):
                    if rect.collidepoint(event.pos):
                        self.board_index = i
            if self.back_buttons.handle(event) == 0:
                self._set_state("menu")
                return
        board = BOARDS[self.board_index]
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        ui.draw_text(self.screen, "ŽEBŘÍČKY", 80, (220, 50, 40), (cx, 60), "center", bold=True)
        for i, rect in enumerate(tabs):
            active = i == self.board_index
            pygame.draw.rect(self.screen, (120, 25, 25) if active else (35, 35, 40), rect, border_radius=8)
            pygame.draw.rect(self.screen, (230, 70, 60) if active else (90, 90, 96), rect, 3, border_radius=8)
            ui.draw_text(self.screen, BOARD_TITLES[BOARDS[i]], 32, ui.WHITE if active else (200, 200, 205), rect.center, "center")
        ui.draw_leaderboard(self.screen, self.scores, board, cx, 190)
        ui.draw_text(self.screen, "Šipky vlevo / vpravo nebo klik: přepnout žebříček", 24, ui.GREY, (cx, 598), "center")
        self.back_buttons.draw(self.screen)

    # ---------- multiplayer ----------
    def _state_mp_menu(self, dt: float, events) -> None:
        for event in events:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._set_state("menu")
                return
            choice = self.multi_buttons.handle(event)
            if choice == 0:
                self._host_lobby()
                return
            if choice == 1:
                self.text_input = ui.TextInput(self.config.host_ip, 40, lambda c: c.isalnum() or c in ".:-_")
                self._set_state("mp_join")
                return
            if choice == 2:
                self._set_state("menu")
                return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        cx = S.SCREEN_W // 2
        ui.draw_text(self.screen, "MULTIPLAYER", 90, (220, 50, 40), (cx, 120), "center", bold=True)
        ui.draw_text(self.screen, "Kooperativní hra v místní síti (až 4 hráči)", 30, ui.GREY, (cx, 200), "center")
        ui.draw_text(self.screen, "Jeden hráč hostuje a ostatním dá svou IP adresu.", 26, ui.GREY, (cx, 240), "center")
        self.multi_buttons.draw(self.screen)

    def _host_lobby(self) -> None:
        try:
            self.host = Host(self.config.name)
        except OSError as exc:
            self._show_error(f"Hru se nepodařilo založit ({exc.strerror or exc.__class__.__name__}). Je port {S.NET_PORT} volný?")
            return
        self.host_lobby_buttons.selected = 0
        self.net_message = ""
        self._set_state("mp_host_lobby")

    def _state_mp_host_lobby(self, dt: float, events) -> None:
        host = self.host
        host.poll_lobby()
        for event in events:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._to_menu()
                return
            choice = self.host_lobby_buttons.handle(event)
            if choice == 0:
                if len(host.names) < 2:
                    self.net_message = "Počkej, až se připojí alespoň jeden další hráč."
                else:
                    self._start_hosted_game()
                    return
            elif choice == 1:
                self._to_menu()
                return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        cx = S.SCREEN_W // 2
        ui.draw_text(self.screen, "LOBBY", 90, (220, 50, 40), (cx, 90), "center", bold=True)
        ui.draw_text(self.screen, f"Tvoje adresa:  {local_ip()}:{host.port}", 40, ui.GOLD, (cx, 170), "center")
        ui.draw_text(self.screen, "(ostatní ji zadají v Multiplayer > Připojit se; v internetu je potřeba přesměrovat port)", 22, ui.GREY, (cx, 205), "center")
        self._draw_player_list(host.names, 250)
        if self.net_message:
            ui.draw_text(self.screen, self.net_message, 28, (240, 120, 100), (cx, 520), "center")
        self.host_lobby_buttons.draw(self.screen)

    def _draw_player_list(self, names: List[str], top: int) -> None:
        cx = S.SCREEN_W // 2
        for i in range(S.MAX_PLAYERS):
            rect = pygame.Rect(cx - 220, top + i * 58, 440, 48)
            pygame.draw.rect(self.screen, (35, 35, 40), rect, border_radius=8)
            pygame.draw.rect(self.screen, (90, 90, 96), rect, 2, border_radius=8)
            if i < len(names):
                pygame.draw.circle(self.screen, PLAYER_COLORS[i], (rect.x + 28, rect.centery), 14)
                ui.draw_text(self.screen, names[i] + ("  (hostitel)" if i == 0 else ""), 34, ui.WHITE, (rect.x + 56, rect.centery), "midleft")
            else:
                ui.draw_text(self.screen, "čeká se na hráče...", 28, (90, 90, 96), rect.center, "center")

    def _start_hosted_game(self) -> None:
        seed = random.randrange(2 ** 31)
        names = self.host.start(seed)
        self.session = Session(self.sound, seed, names=names, local_id=0)
        self.session.record_events = True
        self.result = None
        self._set_state("playing")

    def _state_mp_join(self, dt: float, events) -> None:
        for event in events:
            result = self.text_input.handle(event)
            if result == "cancel":
                self._set_state("mp_menu")
                return
            if result == "ok":
                try:
                    address, port = parse_address(self.text_input.text or "127.0.0.1")
                except ValueError:
                    self.join_error = "Neplatná adresa (použij např. 192.168.1.20 nebo 192.168.1.20:5555)"
                    continue
                self.join_error = ""
                self.config.host_ip = self.text_input.text
                self.config.save()
                self.client = Client(self.config.name, address, port)
                self.connect_target = f"{address}:{port}"
                self._set_state("mp_connecting")
                return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        cx = S.SCREEN_W // 2
        ui.draw_text(self.screen, "PŘIPOJIT SE", 90, (220, 50, 40), (cx, 140), "center", bold=True)
        ui.draw_text(self.screen, "Zadej IP adresu hostitele", 32, ui.WHITE, (cx, 240), "center")
        self.text_input.draw(self.screen, (cx, 320), time=self.time)
        if self.join_error:
            ui.draw_text(self.screen, self.join_error, 26, (240, 120, 100), (cx, 385), "center")
        ui.draw_text(self.screen, "Enter = připojit     Esc = zpět", 28, ui.WHITE, (cx, S.SCREEN_H - 60), "center")

    def _state_mp_connecting(self, dt: float, events) -> None:
        for event in events:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._leave_network()
                self._set_state("mp_join")
                return
        client = self.client
        client.poll()
        if client.error:
            self._show_error(client.error)
            return
        if client.names:
            self.client_lobby_buttons.selected = 0
            self._set_state("mp_client_lobby")
            return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        dots = "." * (int(self.time * 3) % 4)
        ui.draw_text(self.screen, f"Připojuji se k {self.connect_target}{dots}", 44, ui.WHITE, (S.SCREEN_W // 2, 320), "center")
        ui.draw_text(self.screen, "Esc = zrušit", 28, ui.GREY, (S.SCREEN_W // 2, 400), "center")

    def _state_mp_client_lobby(self, dt: float, events) -> None:
        client = self.client
        client.poll()
        for event in events:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._to_menu()
                return
            if self.client_lobby_buttons.handle(event) == 0:
                self._to_menu()
                return
        if client.error or client.host_left:
            self._show_error(client.error or "Hostitel zavřel lobby")
            return
        if client.start_info is not None:
            self._start_client_game(client.start_info)
            return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        cx = S.SCREEN_W // 2
        ui.draw_text(self.screen, "LOBBY", 90, (220, 50, 40), (cx, 90), "center", bold=True)
        ui.draw_text(self.screen, "Čekám, až hostitel spustí hru...", 36, ui.GOLD, (cx, 170), "center")
        self._draw_player_list(client.names, 250)
        self.client_lobby_buttons.draw(self.screen)

    def _start_client_game(self, info: dict) -> None:
        try:
            names = [str(n) for n in info["names"]]
            local_id, seed = int(info["id"]), int(info["seed"])
            if not (2 <= len(names) <= S.MAX_PLAYERS and 0 < local_id < len(names)):
                raise ValueError("neplatný start")
            self.session = Session(self.sound, seed, names=names, local_id=local_id, client=True)
        except (KeyError, TypeError, ValueError):
            self._show_error("Hostitel poslal neplatná data")
            return
        self.result = None
        self._set_state("playing")

    def _state_mp_error(self, dt: float, events) -> None:
        for event in events:
            if event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                self._set_state("mp_menu")
                return
        self._draw_menu_background(dt)
        self.screen.blit(self.dim, (0, 0))
        cx = S.SCREEN_W // 2
        ui.draw_text(self.screen, "CHYBA SPOJENÍ", 80, (220, 50, 40), (cx, 200), "center", bold=True)
        ui.draw_text(self.screen, self.net_message, 32, ui.WHITE, (cx, 320), "center")
        ui.draw_text(self.screen, "Stiskni libovolnou klávesu", 28, ui.GREY, (cx, 420), "center")

    # ---------- hra ----------
    def _gather_input(self, events) -> Input:
        inp = Input()
        keys = pygame.key.get_pressed()
        inp.move = Vector2(
            (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT]),
            (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (keys[pygame.K_w] or keys[pygame.K_UP]),
        )
        inp.aim = Vector2(pygame.mouse.get_pos())
        inp.fire_held = pygame.mouse.get_pressed()[0]
        weapon_keys = {pygame.K_1 + i: key for i, key in enumerate(WEAPON_ORDER)}
        for event in events:
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_r:
                    inp.reload = True
                elif event.key == pygame.K_g:
                    inp.throw = True
                elif event.key in weapon_keys:
                    inp.select = weapon_keys[event.key]
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    inp.fire_pressed = True
                elif event.button == 3:
                    inp.throw = True
            elif event.type == pygame.MOUSEWHEEL:
                inp.weapon_step -= event.y
        return inp

    def _input_message(self, inp: Input) -> dict:
        world_aim = inp.aim + self.session.camera
        actions, self.pending_actions = self.pending_actions, []
        return {
            "t": "in", "mv": [inp.move.x, inp.move.y], "aw": [round(world_aim.x, 1), round(world_aim.y, 1)],
            "fh": int(inp.fire_held), "fp": int(inp.fire_pressed), "rl": int(inp.reload), "gr": int(inp.throw),
            "sel": inp.select, "ws": inp.weapon_step, "ac": actions,
        }

    def _do_action(self, action: tuple) -> Optional[str]:
        """Nákup / práce s přílepky z panelu: klient je pošle hostiteli, ostatní je provedou hned."""
        if self.mode == "client":
            self.pending_actions.append(list(action))
            return None
        return self.session.apply_action(self.session.player, action)

    def _advance_session(self, dt: float, inp: Input) -> bool:
        """Posune hru o snímek podle režimu. Vrací False, pokud se přerušilo spojení."""
        session = self.session
        mode = self.mode
        if mode == "host":
            remote = self.host.poll_game()
            for pid in self.host.newly_dropped():
                session.drop_player(pid)
            session.update(dt, inp, remote)
            self.host.broadcast(build_snapshot(session), droppable=True)
        elif mode == "client":
            for message in self.client.poll():
                if message.get("t") == "s":
                    try:
                        apply_snapshot(session, message)
                    except (KeyError, IndexError, ValueError, TypeError, AttributeError):
                        pass  # poškozený snímek přeskočíme, další přijde za okamžik
            if self.client.host_left or self.client.error:
                return False
            session.update(dt, inp)
            self.client.send_input(self._input_message(inp))
        else:
            session.update(dt, inp)
        return True

    def _connection_lost(self) -> None:
        self._show_error(self.client.error if self.client and self.client.error else "Hostitel ukončil hru")

    def _state_playing(self, dt: float, events) -> None:
        solo = self.mode == "solo"
        for event in events:
            pause_key = event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_p)
            focus_lost = solo and event.type == pygame.WINDOWFOCUSLOST and self._focus_grace <= 0
            if pause_key or focus_lost:
                self.pause_buttons.selected = 0
                self._set_state("paused")
                return
            if event.type == pygame.KEYDOWN and self.session.player.alive:
                shop_key = event.key == pygame.K_e and self.session.near_shop(self.session.player)
                if shop_key or event.key in (pygame.K_i, pygame.K_TAB):
                    self.panel.open("shop" if shop_key else "inventory", self.session.player)
                    self._set_state("panel")
                    return
        session = self.session
        if not self._advance_session(dt, self._gather_input(events)):
            self._connection_lost()
            return
        self._draw_session()
        ui.draw_crosshair(self.screen, pygame.mouse.get_pos(), 0 if not session.player.alive else session.player.weapon.spec.spread)
        if session.finished:
            self._finish_game()

    def _draw_session(self) -> None:
        self.session.draw(self.screen)
        ui.draw_hud(self.screen, self.session, self.scores.best_score)

    def _state_panel(self, dt: float, events) -> None:
        for event in events:
            if self.panel.handle(event, self.session):
                self._set_state("playing")
                return
        if self.mode != "solo":  # v multiplayeru hra během inventáře běží dál
            if not self._advance_session(dt, Input(aim=Vector2(pygame.mouse.get_pos()))):
                self._connection_lost()
                return
            if self.session.finished:
                self._finish_game()
                return
        self._draw_session()
        self.screen.blit(self.dim, (0, 0))
        self.panel.draw(self.screen, self.session, dt)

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
                self._to_menu()
                return
        if self.mode != "solo":  # v multiplayeru hra během pauzy běží dál
            if not self._advance_session(dt, Input(aim=Vector2(pygame.mouse.get_pos()))):
                self._connection_lost()
                return
            if self.session.finished:
                self._finish_game()
                return
        self._draw_session()
        self.screen.blit(self.dim, (0, 0))
        ui.draw_text(self.screen, "PAUZA" if self.mode == "solo" else "MENU", 110, ui.WHITE, (S.SCREEN_W // 2, 190), "center", bold=True)
        if self.mode != "solo":
            ui.draw_text(self.screen, "V multiplayeru hra běží dál", 30, ui.GREY, (S.SCREEN_W // 2, 250), "center")
        self.pause_buttons.draw(self.screen)

    def _state_gameover(self, dt: float, events) -> None:
        for event in events:
            choice = self.over_buttons.handle(event)
            if choice is None:
                continue
            if self.over_buttons.buttons[choice].label == "Hrát znovu":
                self._start_game()
            else:
                self._to_menu()
            return
        if self.mode == "client":
            self.session.update(dt, Input(aim=Vector2(pygame.mouse.get_pos())))
        else:
            self._advance_session(dt, Input(aim=Vector2(pygame.mouse.get_pos())))
        self.session.draw(self.screen)
        self.screen.blit(self.dim, (0, 0))
        result = self.result
        cx = S.SCREEN_W // 2
        ui.draw_text(self.screen, "KONEC HRY", 110, (210, 35, 35), (cx, 70), "center", bold=True)
        ui.draw_text(self.screen, f"Skóre: {result.score}", 60, ui.WHITE, (cx, 150), "center")
        ui.draw_text(self.screen, f"Dosažená vlna: {result.wave}     Zabití zombíci: {result.kills}", 32, ui.GREY, (cx, 200), "center")
        if result.players:
            line = "     ".join(f"{name}: {kills}" for name, kills in result.players)
            ui.draw_text(self.screen, "Zabití hráčů:   " + line, 28, ui.GREY, (cx, 235), "center")
        if result.new_record:
            pulse = 0.65 + 0.35 * math.sin(self.time * 6)
            color = tuple(int(c * pulse) for c in ui.GOLD)
            ui.draw_text(self.screen, "NOVÝ REKORD!", 52, color, (cx, 285), "center", bold=True)
        elif any(rank is not None for rank in result.ranks.values()):
            places = ", ".join(f"{BOARD_TITLES[b].lower()} #{r + 1}" for b, r in result.ranks.items() if r is not None)
            ui.draw_text(self.screen, f"Do žebříčků ses dostal: {places}", 28, ui.GOLD, (cx, 285), "center")
        ui.draw_text(self.screen, "Nejlepší výsledky", 30, ui.WHITE, (cx, 335), "center")
        for i, entry in enumerate(self.scores.top("score", 5)):
            color = ui.GOLD if result.rank == i else ui.GREY
            name = entry.get("name") or "-"
            line = f"{i + 1}.  {name:<12.12} {entry['score']:>6} b.   vlna {entry['wave']:<3} {entry['date']}"
            ui.draw_text(self.screen, line, 28, color, (cx, 375 + i * 31), "center")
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
