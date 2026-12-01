"""Ukládání uživatelského nastavení (zatím jen celá obrazovka) do JSON souboru."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config.json"


class Config:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else DEFAULT_PATH
        self.fullscreen = False
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.fullscreen = data["fullscreen"] is True
        except (OSError, ValueError, KeyError, TypeError):
            self.fullscreen = False

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps({"fullscreen": self.fullscreen}, indent=2), encoding="utf-8")
        except OSError:
            pass  # hra musí běžet i bez možnosti zápisu na disk
