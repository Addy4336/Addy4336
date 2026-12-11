"""Multi-step flows: get past a profile picker, open an app as a given person, play a saved title.

Streaming apps expose no API for "who's watching" or "play this episode", so these flows
drive the real UI, in three tiers (cheapest and most reliable first):
  1. read the profile names off the screen (uiautomator) and press the D-pad the right number of times
  2. fall back to a configured tile position (`index`)
  3. return the visible names (and let the caller look at a screenshot) so the model can choose
"""
from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

from . import ui
from .config import AppCfg, Config
from .driver import Tv, TvError
from .library import Library


class Flows:
    def __init__(self, tv: Tv, cfg: Config, library: Library,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 poll: float = 1.0, gate_timeout: float = 12.0):
        self.tv, self.cfg, self.library = tv, cfg, library
        self.sleep, self.poll, self.gate_timeout = sleep, poll, gate_timeout

    def _app(self, name: str) -> AppCfg:
        app = self.cfg.app(name)
        if not app:
            raise TvError(f"unknown app {name!r}; known: {', '.join(self.cfg.apps)}")
        return app

    async def select_profile(self, app_name: str, who: str | None = None) -> dict:
        app = self._app(app_name)
        pc = app.profiles
        if not pc:
            return {"status": "no_profiles_configured", "app": app.key}
        person = pc.find(who)
        wanted = person.names() if person else ([who] if who else [])
        if not wanted:
            return {"status": "no_profile_given", "hint": "pass a profile name or set a default"}

        nodes = await self.tv.ui_nodes()
        if not ui.looks_like_profile_screen(nodes, pc.screen_hints):
            return {"status": "not_on_profile_screen", "visible": [n.label for n in nodes if n.label][:15]}
        labels = ui.profile_labels(nodes, pc.screen_hints)
        target = ui.match_label(labels, wanted)

        if target is not None:
            cur = ui.focused_index(nodes, labels)
            moves = ui.plan_moves(0 if cur is None else cur, labels.index(target))
            method = "text"
        elif person and person.index is not None:
            moves = ui.plan_moves(pc.start_index, person.index)
            method = "index"
        else:
            return {"status": "needs_vision", "visible": [n.label for n in labels],
                    "hint": "take a screenshot, then use tv_key to move and select"}

        await self.tv.key(moves + ["select"], delay=0.3)
        await self.sleep(self.poll)
        after = await self.tv.ui_nodes()
        gone = not ui.looks_like_profile_screen(after, pc.screen_hints)
        return {"status": "selected" if gone else "uncertain", "method": method,
                "moves": moves, "profile": person.name if person else who,
                "verified": gone and method == "text"}

    async def _gate(self, app: AppCfg, who: str | None) -> dict | None:
        """Wait for a profile picker; pick a profile if one appears. None if none appeared."""
        pc = app.profiles
        if not pc:
            return None
        ticks = max(1, int(self.gate_timeout / self.poll)) if self.poll > 0 else 12
        for i in range(ticks):
            if ui.looks_like_profile_screen(await self.tv.ui_nodes(), pc.screen_hints):
                return await self.select_profile(app.key, who)
            await self.sleep(self.poll)
            if i >= 2 and await self.tv.foreground() == app.package:
                return None  # in the app for a few ticks and no picker showed up
        return None

    async def open_app(self, app_name: str, who: str | None = None) -> dict:
        app = self._app(app_name)
        await self.tv.open_package(app.package)
        gate = await self._gate(app, who) if app.profiles else None
        return {"status": "opened", "app": app.key, "profile_gate": gate}

    async def play_title(self, query: str, who: str | None = None, app_name: str | None = None) -> dict:
        entry = self.library.find(query, app_name)
        if not entry:
            return {"status": "not_in_library",
                    "hint": "add the title's link to library.yaml, or open the app and navigate with tv_key/tv_screenshot"}
        app = self._app(entry.app)
        await self.tv.open_url(entry.link, app.package or None)
        gate = await self._gate(app, who) if app.profiles else None
        if gate and app.profiles and app.profiles.refire_link and gate.get("status") in ("selected", "uncertain"):
            await self.sleep(self.poll)
            await self.tv.open_url(entry.link, app.package or None)
        await self.sleep(self.poll)
        pb = await self.tv.playback()
        return {"status": "playing" if pb and pb["state"] == "playing" else "launched",
                "title": entry.name, "app": app.key, "profile_gate": gate, "playback": pb,
                "note": None if pb and pb["state"] == "playing" else "not confirmed playing - check tv_screenshot"}
