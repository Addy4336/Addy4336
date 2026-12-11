"""A small personal catalogue: friendly title -> app + deep link.

There is no free API that turns "Panchayat season 4 episode 1" into a Prime/Netflix/Hotstar
deep link, so you save links once (share link from the phone app, or `tv-mcp probe` to learn
which link formats your TV accepts) and the server matches spoken names against them.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import norm


@dataclass
class Entry:
    name: str
    app: str
    link: str
    aliases: list[str] = field(default_factory=list)

    def names(self) -> list[str]:
        return [self.name, *self.aliases]


class Library:
    def __init__(self, entries: list[Entry] | None = None):
        self.entries = entries or []

    @classmethod
    def load(cls, path: Path | None) -> "Library":
        if not path or not Path(path).exists():
            return cls()
        raw = yaml.safe_load(Path(path).read_text()) or {}
        return cls([
            Entry(name=t["name"], app=t["app"], link=t["link"], aliases=list(t.get("aliases", [])))
            for t in raw.get("titles", [])
        ])

    def find(self, query: str, app: str | None = None) -> Entry | None:
        pool = [e for e in self.entries if app is None or e.app == app]
        q = norm(query)
        for e in pool:
            if q in [norm(n) for n in e.names()]:
                return e
        flat = {norm(n): e for e in pool for n in e.names()}
        close = difflib.get_close_matches(q, list(flat), n=1, cutoff=0.6)
        return flat[close[0]] if close else None
