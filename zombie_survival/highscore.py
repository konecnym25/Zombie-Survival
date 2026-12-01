"""Ukládání nejlepších výsledků do JSON souboru."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Optional

from . import settings as S

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "highscore.json"


class HighScores:
    def __init__(self, path: Optional[Path] = None, limit: int = S.HIGHSCORE_LIMIT):
        self.path = Path(path) if path else DEFAULT_PATH
        self.limit = limit
        self.entries: List[Dict] = []
        self.load()

    @property
    def best_score(self) -> int:
        return self.entries[0]["score"] if self.entries else 0

    @property
    def best_wave(self) -> int:
        return max((e["wave"] for e in self.entries), default=0)

    def load(self) -> None:
        self.entries = []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for item in data.get("entries", []):
                self.entries.append({
                    "score": int(item["score"]),
                    "wave": int(item["wave"]),
                    "kills": int(item["kills"]),
                    "date": str(item.get("date", "")),
                })
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.entries = []
        self._normalize()

    def _normalize(self) -> None:
        self.entries.sort(key=lambda e: e["score"], reverse=True)
        del self.entries[self.limit:]

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps({"entries": self.entries}, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass  # hra musí běžet i bez možnosti zápisu na disk

    def add(self, score: int, wave: int, kills: int) -> Optional[int]:
        """Zapíše výsledek a vrátí jeho pořadí (od 0), nebo None, pokud se do žebříčku nevešel."""
        if score <= 0:
            return None
        entry = {"score": int(score), "wave": int(wave), "kills": int(kills), "date": time.strftime("%d.%m.%Y")}
        # při shodě skóre zůstává starší výsledek výše
        position = sum(1 for e in self.entries if e["score"] >= entry["score"])
        if position >= self.limit:
            return None
        self.entries.insert(position, entry)
        self._normalize()
        self.save()
        return position
