"""The MCP server. Narrow tools only: no raw `adb shell`, no install/uninstall."""
from __future__ import annotations

import functools
from typing import Callable, Literal

from mcp.server.mcpserver import Image, MCPServer

from . import youtube
from .config import Config
from .driver import KEYCODES, Tv, TvError
from .flows import Flows
from .library import Library
from .probe import parse_intent_filters

# Keys exposed to the model. Power keys go through tv_power, volume through tv_volume.
Key = Literal["up", "down", "left", "right", "select", "back", "home", "menu", "search",
              "enter", "tv_input", "play_pause", "next", "previous", "rewind", "fast_forward"]
assert set(Key.__args__) <= set(KEYCODES)  # type: ignore[attr-defined]


def build_server(tv: Tv, cfg: Config, library: Library | None = None,
                 search: Callable = youtube.search, flows: Flows | None = None) -> MCPServer:
    library = library or Library.load(cfg.library_path)
    flows = flows or Flows(tv, cfg, library)
    mcp = MCPServer("tv")

    def guard(fn):
        @functools.wraps(fn)
        async def wrapped(*a, **k):
            try:
                return await fn(*a, **k)
            except (TvError, ValueError) as e:
                return {"ok": False, "error": str(e)}
        return wrapped

    def tool(fn):
        return mcp.tool()(guard(fn))

    @tool
    async def tv_status() -> dict:
        """Current TV state: power, foreground app, volume, and what is playing."""
        return await tv.status()

    @tool
    async def tv_power(action: Literal["on", "off"]) -> dict:
        """Turn the TV on (wake) or off (standby). Idempotent. If the TV is unreachable in standby, say so."""
        return await tv.power(action)

    @tool
    async def tv_volume(action: Literal["set", "up", "down", "mute", "unmute"],
                        percent: int = 0, steps: int = 1) -> dict:
        """Change volume. set: percent 0-100. up/down: a few steps. Volume is capped server-side."""
        if action == "set":
            return await tv.set_volume(percent)
        if action in ("up", "down"):
            return await tv.step_volume(action, steps)
        return await tv.mute(action == "mute")

    @tool
    async def tv_key(keys: list[Key]) -> dict:
        """Press remote buttons in order (max 10): D-pad, select, back, home, menu, media keys."""
        if not 1 <= len(keys) <= 10:
            raise ValueError("send between 1 and 10 keys")
        await tv.key(list(keys))
        return {"ok": True, "pressed": list(keys)}

    @tool
    async def tv_media(action: Literal["play", "pause", "play_pause", "next", "previous",
                                        "rewind", "fast_forward", "stop"]) -> dict:
        """Playback control for whatever app is playing."""
        await tv.key([action])
        return {"ok": True, "pressed": action}

    @tool
    async def tv_open_app(app: str, profile: str | None = None) -> dict:
        """Open an app by name (youtube, netflix, prime, hotstar...). If it asks 'Who's watching?', pick `profile`
        (or the configured default)."""
        return await flows.open_app(app, profile)

    @tool
    async def tv_select_profile(app: str, profile: str | None = None) -> dict:
        """On a 'Who's watching?' screen, choose a profile by name. Reads names off the screen when possible;
        otherwise reports what it could see so you can use tv_screenshot and tv_key."""
        return await flows.select_profile(app, profile)

    @tool
    async def tv_play_title(title: str, profile: str | None = None, app: str | None = None) -> dict:
        """Play a title from the saved library (e.g. 'Panchayat season 4 episode 1') as `profile`.
        Opens the right app via its saved link, passes the profile picker, and reports whether it is playing."""
        return await flows.play_title(title, profile, app)

    @tool
    async def tv_youtube_search(query: str, limit: int = 5) -> dict:
        """Search YouTube; returns ids, titles, channels and whether each is a live stream."""
        res = await search(query, max(1, min(limit, 10)))
        return {"results": [vars(v) for v in res]}

    @tool
    async def tv_youtube_play(query: str | None = None, video_id: str | None = None,
                              playlist_id: str | None = None, prefer_live: bool = False) -> dict:
        """Play on YouTube. Give a search `query` (plays the best match; prefer_live for radio/streams),
        or an exact video_id / playlist_id."""
        chosen = None
        if not (video_id or playlist_id):
            if not query:
                raise ValueError("give a query, video_id or playlist_id")
            chosen = youtube.pick(await search(query, 5), prefer_live)
            if not chosen:
                return {"ok": False, "error": f"no YouTube results for {query!r}"}
            video_id = chosen.id
        await tv.open_url(youtube.watch_url(video_id, playlist_id), youtube.YT_PACKAGE)
        return {"ok": True, "playing": vars(chosen) if chosen else {"video_id": video_id, "playlist_id": playlist_id}}

    @tool
    async def tv_type_text(text: str) -> dict:
        """Type ASCII text into the focused search box."""
        await tv.type_text(text)
        return {"ok": True}

    @tool
    async def tv_ui_text() -> dict:
        """List the text currently on screen (read-only). Cheaper than a screenshot when you only need labels."""
        return {"labels": [n.label for n in await tv.ui_nodes() if n.label]}

    @tool
    async def tv_inspect_app(app: str) -> dict:
        """Read-only: which deep-link schemes/hosts/paths an installed app accepts. Used to learn link formats."""
        a = cfg.app(app)
        if not a or not a.package:
            raise ValueError(f"unknown or unconfigured app {app!r}")
        return {"app": a.key, "package": a.package,
                **parse_intent_filters(await tv.sh("dumpsys", "package", a.package), a.package)}

    @mcp.tool()
    async def tv_screenshot() -> Image | dict:
        """Screenshot of the TV (downscaled JPEG). DRM video areas come out black; menus and profile screens are fine."""
        try:
            return Image(data=await tv.screenshot_jpeg(), format="jpeg")
        except TvError as e:
            return {"ok": False, "error": str(e)}

    return mcp
