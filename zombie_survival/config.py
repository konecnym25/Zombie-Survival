"""Ukládání uživatelského nastavení (celá obrazovka, jméno hráče, poslední adresa hostitele) do JSON souboru."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from . import settings as S

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config.json"
DEFAULT_NAME = "Hráč"


def clean_name(value: str) -> str:
    return " ".join(str(value).split())[:S.NAME_MAX_LEN]


class Config:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else DEFAULT_PATH
        self.fullscreen = False
        self.name = DEFAULT_NAME
        self.host_ip = ""
        self.load()

    def load(self) -> None:
        self.fullscreen = False
        self.name = DEFAULT_NAME
        self.host_ip = ""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.fullscreen = data["fullscreen"] is True
        except (OSError, ValueError, KeyError, TypeError):
            return
        name = clean_name(data.get("name", ""))
        self.name = name or DEFAULT_NAME
        host_ip = data.get("host_ip", "")
        self.host_ip = host_ip[:64] if isinstance(host_ip, str) else ""

    def save(self) -> None:
        data = {"fullscreen": self.fullscreen, "name": self.name, "host_ip": self.host_ip}
        try:
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass  # hra musí běžet i bez možnosti zápisu na disk
