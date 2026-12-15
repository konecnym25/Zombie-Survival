"""Ukládání nejlepších výsledků do JSON souboru."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import settings as S

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "highscore.json"


BOARDS = ("score", "wave", "kills")
BOARD_TITLES = {"score": "Skóre", "wave": "Vlna", "kills": "Zabití"}
MODES = ("solo", "coop")
MODE_TITLES = {"solo": "sólo", "coop": "co-op"}


def _sort_key(board: str, entry: Dict) -> Tuple[int, int]:
    """Čím větší klíč, tím lepší pořadí; shoda se řeší skóre."""
    return (entry[board], entry["score"])


class HighScores:
    """Tři žebříčky (podle skóre, dosažené vlny a počtu zabití). Pole `entries` je žebříček podle skóre."""

    def __init__(self, path: Optional[Path] = None, limit: int = S.HIGHSCORE_LIMIT):
        self.path = Path(path) if path else DEFAULT_PATH
        self.limit = limit
        self.boards: Dict[str, List[Dict]] = {board: [] for board in BOARDS}
        self.last_ranks: Dict[str, Optional[int]] = {board: None for board in BOARDS}
        self.load()

    @property
    def entries(self) -> List[Dict]:
        return self.boards["score"]

    @property
    def best_score(self) -> int:
        return self.entries[0]["score"] if self.entries else 0

    @property
    def best_wave(self) -> int:
        top = self.boards["wave"]
        return top[0]["wave"] if top else 0

    def top(self, board: str, count: Optional[int] = None) -> List[Dict]:
        return self.boards[board][:count]

    @staticmethod
    def _parse(items) -> List[Dict]:
        entries = []
        for item in items:
            mode = str(item.get("mode", "solo"))
            entries.append({
                "score": int(item["score"]),
                "wave": int(item["wave"]),
                "kills": int(item["kills"]),
                "date": str(item.get("date", "")),
                "name": str(item.get("name", ""))[:S.NAME_MAX_LEN],
                "mode": mode if mode in MODES else "solo",
            })
        return entries

    def load(self) -> None:
        self.boards = {board: [] for board in BOARDS}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            base = self._parse(data.get("entries", []))
            self.boards["score"] = base
            # starší soubory mají jen žebříček podle skóre; ostatní se z něj odvodí
            self.boards["wave"] = self._parse(data["wave"]) if "wave" in data else list(base)
            self.boards["kills"] = self._parse(data["kills"]) if "kills" in data else list(base)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.boards = {board: [] for board in BOARDS}
        self._normalize()

    def _normalize(self) -> None:
        for board, entries in self.boards.items():
            entries.sort(key=lambda e: _sort_key(board, e), reverse=True)
            del entries[self.limit:]

    def save(self) -> None:
        data = {"entries": self.boards["score"], "wave": self.boards["wave"], "kills": self.boards["kills"]}
        try:
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass  # hra musí běžet i bez možnosti zápisu na disk

    def add(self, score: int, wave: int, kills: int, name: str = "", mode: str = "solo") -> Optional[int]:
        """Zapíše výsledek do všech žebříčků a vrátí jeho pořadí (od 0) podle skóre, nebo None, pokud se nevešel.

        Pořadí v ostatních žebříčcích je v `last_ranks`.
        """
        self.last_ranks = {board: None for board in BOARDS}
        if score <= 0:
            return None
        entry = {
            "score": int(score), "wave": int(wave), "kills": int(kills), "date": time.strftime("%d.%m.%Y"),
            "name": name[:S.NAME_MAX_LEN], "mode": mode if mode in MODES else "solo",
        }
        for board, entries in self.boards.items():
            # při shodě zůstává starší výsledek výše
            position = sum(1 for e in entries if _sort_key(board, e) >= _sort_key(board, entry))
            if position < self.limit:
                entries.insert(position, dict(entry))
                self.last_ranks[board] = position
        self._normalize()
        if any(rank is not None for rank in self.last_ranks.values()):
            self.save()
        return self.last_ranks["score"]
