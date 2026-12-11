from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_HINTS = [
    "who's watching", "who is watching", "choose profile", "choose a profile",
    "select profile", "select a profile",
]


def norm(s: str) -> str:
    return " ".join(s.replace("’", "'").casefold().split())


@dataclass
class Person:
    name: str
    aliases: list[str] = field(default_factory=list)
    index: int | None = None  # tile position (0-based) on the profile screen, if text can't be read

    def names(self) -> list[str]:
        return [self.name, *self.aliases]


@dataclass
class ProfileCfg:
    default: str | None = None
    screen_hints: list[str] = field(default_factory=lambda: list(DEFAULT_HINTS))
    refire_link: bool = False  # re-send the deep link after the profile is chosen
    start_index: int = 0       # which tile has focus when the picker opens
    people: dict[str, Person] = field(default_factory=dict)

    def find(self, who: str | None) -> Person | None:
        who = who or self.default
        if not who:
            return None
        w = norm(who)
        for p in self.people.values():
            if any(norm(n) == w for n in p.names()):
                return p
        for p in self.people.values():
            if any(len(w) >= 3 and (w in norm(n) or norm(n) in w) for n in p.names()):
                return p
        return None


@dataclass
class AppCfg:
    key: str
    package: str
    aliases: list[str] = field(default_factory=list)
    profiles: ProfileCfg | None = None


@dataclass
class Config:
    addr: str = "192.168.1.50:5555"
    adb_bin: str = "adb"
    max_volume_percent: int = 60
    max_step: int = 5
    apps: dict[str, AppCfg] = field(default_factory=dict)
    library_path: Path | None = None

    def app(self, name: str) -> AppCfg | None:
        n = norm(name)
        for a in self.apps.values():
            if n == norm(a.key) or n in [norm(x) for x in a.aliases]:
                return a
        return None


def _profiles(raw: dict | None) -> ProfileCfg | None:
    if not raw:
        return None
    people = {}
    for name, p in (raw.get("people") or {}).items():
        p = p or {}
        people[name] = Person(name=name, aliases=list(p.get("aliases", [])), index=p.get("index"))
    return ProfileCfg(
        default=raw.get("default"),
        screen_hints=list(raw.get("screen_hints") or DEFAULT_HINTS),
        refire_link=bool(raw.get("refire_link", False)),
        start_index=int(raw.get("start_index", 0)),
        people=people,
    )


def load(path: str | os.PathLike | None = None) -> Config:
    path = Path(path or os.environ.get("TVMCP_CONFIG", "config.yaml"))
    raw: dict = {}
    if path.exists():
        raw = yaml.safe_load(path.read_text()) or {}
    tv = raw.get("tv") or {}
    vol = raw.get("volume") or {}
    cfg = Config(
        addr=os.environ.get("TV_ADDR") or tv.get("addr") or Config.addr,
        adb_bin=tv.get("adb_bin", "adb"),
        max_volume_percent=int(vol.get("max_percent", 60)),
        max_step=int(vol.get("max_step", 5)),
    )
    for key, a in (raw.get("apps") or {}).items():
        cfg.apps[key] = AppCfg(
            key=key, package=a.get("package", ""), aliases=list(a.get("aliases", [])),
            profiles=_profiles(a.get("profiles")),
        )
    lib = raw.get("library")
    if lib:
        cfg.library_path = (path.parent / lib).resolve()
    return cfg
