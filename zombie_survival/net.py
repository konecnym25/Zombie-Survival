"""Síťová vrstva pro LAN co-op: TCP spojení, JSON zprávy oddělené koncem řádku.

Hostitel počítá celou hru, klienti posílají jen svůj vstup a vykreslují stav, který jim hostitel pošle.
"""
from __future__ import annotations

import json
import math
import socket
import threading
from typing import Dict, List, Optional

from pygame.math import Vector2

from . import settings as S
from .session import Input
from .shop import parse_action
from .weapons import WEAPONS

PROTOCOL = 2
MAX_PENDING_ACTIONS = 16
MAX_LINE = 2_000_000
MAX_OUT = 4_000_000
CONNECT_TIMEOUT = 4.0


def local_ip() -> str:
    """Adresa tohoto počítače v místní síti (pro zobrazení v lobby)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))  # UDP connect nic neodesílá
            return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class Connection:
    """Neblokující obousměrné spojení s ořezáváním zpráv podle řádků."""

    def __init__(self, sock: socket.socket):
        sock.setblocking(False)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.sock = sock
        self.inbuf = bytearray()
        self.outbuf = bytearray()
        self.closed = False

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self.sock.close()
            except OSError:
                pass

    def send(self, message: dict, droppable: bool = False) -> bool:
        """droppable zprávy (snímky stavu) se zahodí, pokud se předchozí ještě neodeslala."""
        if self.closed or (droppable and self.outbuf):
            return False
        self.outbuf += (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")
        if len(self.outbuf) > MAX_OUT:
            self.close()
            return False
        self._flush()
        return True

    def _flush(self) -> None:
        while self.outbuf and not self.closed:
            try:
                sent = self.sock.send(self.outbuf)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                self.close()
                return
            del self.outbuf[:sent]

    def poll(self) -> List[dict]:
        """Vrátí všechny dosud přijaté zprávy (i těsně před zavřením spojení)."""
        self._flush()
        while not self.closed:
            try:
                chunk = self.sock.recv(65536)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                self.close()
                break
            if not chunk:
                self.close()
                break
            self.inbuf += chunk
            if len(self.inbuf) > MAX_LINE and b"\n" not in self.inbuf:
                self.close()
                break
        messages = []
        while True:
            end = self.inbuf.find(b"\n")
            if end < 0:
                break
            line = bytes(self.inbuf[:end])
            del self.inbuf[:end + 1]
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict):
                messages.append(message)
        return messages


def _finite(*values) -> bool:
    return all(isinstance(v, (int, float)) and math.isfinite(v) for v in values)


class RemoteInput:
    """Vstup vzdáleného hráče; jednorázové akce se sčítají, dokud je hostitel nezpracuje."""

    def __init__(self) -> None:
        self.input = Input(aim_world=Vector2())

    def merge(self, message: dict) -> None:
        try:
            move, aim = message["mv"], message["aw"]
            if not _finite(move[0], move[1], aim[0], aim[1]):
                return
            inp = self.input
            inp.move = Vector2(max(-1.0, min(1.0, move[0])), max(-1.0, min(1.0, move[1])))
            inp.aim_world = Vector2(aim[0], aim[1])
            inp.fire_held = bool(message.get("fh"))
            inp.fire_pressed = inp.fire_pressed or bool(message.get("fp"))
            inp.reload = inp.reload or bool(message.get("rl"))
            inp.throw = inp.throw or bool(message.get("gr"))
            if message.get("sel") in WEAPONS:
                inp.select = message["sel"]
            step = message.get("ws", 0)
            if isinstance(step, int):
                inp.weapon_step = max(-5, min(5, inp.weapon_step + step))
            actions = message.get("ac", [])
            if isinstance(actions, list):
                for action in actions[:8]:
                    parsed = parse_action(action)
                    if parsed is not None and len(inp.actions) < MAX_PENDING_ACTIONS:
                        inp.actions.append(list(parsed))
        except (KeyError, IndexError, TypeError):
            return

    def take(self) -> Input:
        """Vrátí vstup pro tento snímek a vynuluje jednorázové akce."""
        taken = self.input
        self.input = Input(
            move=Vector2(taken.move), aim_world=Vector2(taken.aim_world), fire_held=taken.fire_held,
        )
        return taken


class Peer:
    def __init__(self, conn: Connection):
        self.conn = conn
        self.name: Optional[str] = None  # None = ještě neposlal hello
        self.pid = -1
        self.remote = RemoteInput()
        self.dropped = False


def clean_peer_name(value) -> str:
    return " ".join(str(value).split())[:S.NAME_MAX_LEN] or "Hráč"


class Host:
    """Hostitel: naslouchá, vede lobby a během hry sbírá vstupy klientů."""

    def __init__(self, name: str, port: int = S.NET_PORT):
        self.name = name
        self.port = port
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("", port))
        self.server.listen(S.MAX_PLAYERS)
        self.server.setblocking(False)
        self.port = self.server.getsockname()[1]
        self.peers: List[Peer] = []
        self.started = False

    @property
    def names(self) -> List[str]:
        return [self.name] + [p.name for p in self.peers if p.name is not None]

    def poll_lobby(self) -> bool:
        """Přijme nové hráče a vyřídí hello. Vrátí True, pokud se seznam hráčů změnil."""
        changed = False
        while True:
            try:
                sock, _ = self.server.accept()
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                break
            self.peers.append(Peer(Connection(sock)))
        for peer in list(self.peers):
            for message in peer.conn.poll():
                if message.get("t") == "hello" and peer.name is None:
                    if message.get("v") != PROTOCOL or len(self.names) >= S.MAX_PLAYERS:
                        peer.conn.send({"t": "full" if message.get("v") == PROTOCOL else "version"})
                        peer.conn.close()
                    else:
                        peer.name = clean_peer_name(message.get("name", ""))
                        changed = True
            if peer.conn.closed:
                self.peers.remove(peer)
                changed = changed or peer.name is not None
        if changed:
            self.broadcast({"t": "lobby", "names": self.names})
        return changed

    def start(self, seed: int) -> List[str]:
        """Rozešle start hry a přiřadí hráčům čísla. Vrátí jména v pořadí číslování."""
        self.peers = [p for p in self.peers if p.name is not None and not p.conn.closed]
        names = self.names
        for index, peer in enumerate(self.peers):
            peer.pid = index + 1
            peer.conn.send({"t": "start", "seed": seed, "names": names, "id": peer.pid})
        self.started = True
        return names

    def broadcast(self, message: dict, droppable: bool = False) -> None:
        for peer in self.peers:
            if peer.name is not None:
                peer.conn.send(message, droppable)

    def poll_game(self) -> Dict[int, Input]:
        """Zpracuje příchozí vstupy a vrátí vstupy vzdálených hráčů pro tento snímek."""
        inputs = {}
        for peer in self.peers:
            if peer.dropped:
                continue
            for message in peer.conn.poll():
                if message.get("t") == "in":
                    peer.remote.merge(message)
            inputs[peer.pid] = peer.remote.take()
        return inputs

    def newly_dropped(self) -> List[int]:
        """Čísla hráčů, kterým se právě ukončilo spojení."""
        gone = []
        for peer in self.peers:
            if peer.conn.closed and not peer.dropped:
                peer.dropped = True
                gone.append(peer.pid)
        return gone

    def close(self) -> None:
        for peer in self.peers:
            peer.conn.send({"t": "bye"})
            peer.conn.close()
        try:
            self.server.close()
        except OSError:
            pass


class Client:
    """Klient: připojí se v samostatném vlákně (aby menu nezamrzlo) a pak jen posílá vstup a přijímá stav."""

    def __init__(self, name: str, address: str, port: int = S.NET_PORT):
        self.name = name
        self.address = address
        self.port = port
        self.conn: Optional[Connection] = None
        self.error = ""
        self.names: List[str] = []
        self.start_info: Optional[dict] = None
        self.host_left = False
        self._sock: Optional[socket.socket] = None
        self._connect_done = False
        self._abandoned = False
        self._thread = threading.Thread(target=self._connect, daemon=True)
        self._thread.start()

    @property
    def connecting(self) -> bool:
        return self.conn is None and not self.error

    def _connect(self) -> None:
        try:
            sock = socket.create_connection((self.address, self.port), timeout=CONNECT_TIMEOUT)
        except (OSError, ValueError, UnicodeError) as exc:
            self.error = f"Nepodařilo se připojit ({exc.__class__.__name__})"
        else:
            if self._abandoned:
                sock.close()
            else:
                self._sock = sock
        self._connect_done = True

    def poll(self) -> List[dict]:
        """Vrátí zprávy ze hry (snímky). Lobby a start zpracuje sám."""
        if self.conn is None:
            if self._connect_done and self._sock is not None:
                self.conn = Connection(self._sock)
                self.conn.send({"t": "hello", "v": PROTOCOL, "name": self.name})
            return []
        game = []
        for message in self.conn.poll():
            kind = message.get("t")
            if kind == "lobby":
                self.names = [str(n) for n in message.get("names", [])]
            elif kind == "start":
                self.start_info = message
            elif kind == "full":
                self.error = "Hra je plná"
            elif kind == "version":
                self.error = "Nekompatibilní verze hry"
            elif kind == "bye":
                self.host_left = True
            else:
                game.append(message)
        if self.conn.closed and not self.error:
            self.error = "Spojení s hostitelem bylo ukončeno"
        return game

    def send_input(self, message: dict) -> None:
        if self.conn is not None:
            self.conn.send(message)

    def close(self) -> None:
        self._abandoned = True
        if self.conn is not None:
            self.conn.close()
        elif self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
