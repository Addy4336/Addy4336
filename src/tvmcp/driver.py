"""Low-level TV control: keys, volume, power, apps, deep links, screen reading."""
from __future__ import annotations

import asyncio
import io
import re
from typing import Awaitable, Callable

from . import ui
from .adb import Adb, AdbError
from .config import Config

KEYCODES = {
    "up": 19, "down": 20, "left": 21, "right": 22, "select": 23, "enter": 66,
    "back": 4, "home": 3, "menu": 82, "search": 84, "tv_input": 178,
    "play_pause": 85, "play": 126, "pause": 127, "stop": 86, "next": 87, "previous": 88,
    "rewind": 89, "fast_forward": 90, "volume_up": 24, "volume_down": 25, "mute": 164,
    "wakeup": 224, "sleep": 223,
}
STREAM_MUSIC = "3"
UI_DUMP_PATH = "/sdcard/tvmcp_ui.xml"


class TvError(RuntimeError):
    pass


class Tv:
    def __init__(self, adb: Adb, cfg: Config, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        self.adb, self.cfg, self.sleep = adb, cfg, sleep

    async def sh(self, *args: str) -> str:
        try:
            return await self.adb.shell(*args)
        except AdbError as e:
            raise TvError(str(e)) from e

    # ---- keys -------------------------------------------------------------
    async def key(self, names: list[str], delay: float = 0.2) -> None:
        for n in names:
            if n not in KEYCODES:
                raise TvError(f"unknown key {n!r}; allowed: {', '.join(sorted(KEYCODES))}")
        for i, n in enumerate(names):
            await self.sh("input", "keyevent", str(KEYCODES[n]))
            if i < len(names) - 1:
                await self.sleep(delay)

    async def type_text(self, text: str) -> None:
        if not text.isascii():
            raise TvError("`input text` only supports ASCII; use the on-screen keyboard for other scripts")
        await self.sh("input", "text", text.replace(" ", "%s"))

    # ---- power ------------------------------------------------------------
    async def awake(self) -> bool:
        out = await self.sh("dumpsys", "power")
        m = re.search(r"mWakefulness=(\w+)", out)
        return bool(m and m.group(1) == "Awake")

    async def power(self, action: str) -> dict:
        await self.key(["wakeup" if action == "on" else "sleep"])
        await self.sleep(1.0)
        return {"power": "awake" if await self.awake() else "asleep"}

    # ---- volume -----------------------------------------------------------
    async def volume_info(self) -> dict | None:
        try:
            out = await self.sh("cmd", "media_session", "volume", "--stream", STREAM_MUSIC, "--get")
        except TvError:
            return None
        m = re.search(r"(\d+)\s+in range\s+\[(\d+)\.\.(\d+)\]", out)
        if not m:
            return None
        level, lo, hi = (int(g) for g in m.groups())
        return {"level": level, "max": hi, "percent": round(100 * level / hi) if hi else 0}

    def _cap_level(self, vmax: int) -> int:
        return int(vmax * self.cfg.max_volume_percent / 100)

    async def set_volume(self, percent: int) -> dict:
        info = await self.volume_info()
        if info is None:
            raise TvError("can't read volume on this TV (HDMI-CEC/ARC soundbar?); use volume up/down")
        percent = max(0, min(100, percent))
        target = min(round(percent / 100 * info["max"]), self._cap_level(info["max"]))
        await self.sh("cmd", "media_session", "volume", "--stream", STREAM_MUSIC, "--set", str(target))
        now = await self.volume_info() or info
        if now["level"] != target:  # --set ignored: walk there with key presses
            diff = target - now["level"]
            await self.key(["volume_up" if diff > 0 else "volume_down"] * min(abs(diff), 40), delay=0.1)
            now = await self.volume_info() or now
        return {**now, "capped": target < round(percent / 100 * info["max"])}

    async def step_volume(self, direction: str, steps: int) -> dict:
        steps = max(1, min(steps, self.cfg.max_step))
        info = await self.volume_info()
        if direction == "up" and info:
            steps = min(steps, max(0, self._cap_level(info["max"]) - info["level"]))
        if steps:
            await self.key([f"volume_{direction}"] * steps, delay=0.1)
        return await self.volume_info() or {"note": "volume level unreadable"}

    async def mute(self, muted: bool) -> dict:
        try:
            await self.sh("cmd", "media_session", "volume", "--stream", STREAM_MUSIC,
                          "--adj", "mute" if muted else "unmute")
        except TvError:
            await self.key(["mute"])  # toggles; best effort
        return {"muted_requested": muted}

    # ---- apps & links -----------------------------------------------------
    async def foreground(self) -> str | None:
        out = await self.sh("dumpsys", "window")
        m = re.search(r"mCurrentFocus=Window\{[^}]*?\s([\w.]+)/", out)
        return m.group(1) if m else None

    async def open_package(self, package: str) -> None:
        if not package:
            raise TvError("no package configured for this app - run `tv-mcp probe` and fill it in")
        out = await self.sh("monkey", "-p", package, "-c", "android.intent.category.LEANBACK_LAUNCHER", "1")
        if "No activities found" in out or "monkey aborted" in out:
            raise TvError(f"{package} is not installed or has no TV launcher activity")

    async def open_url(self, url: str, package: str | None = None) -> None:
        args = ["am", "start", "-a", "android.intent.action.VIEW", "-d", url]
        if package:
            args.append(package)
        out = await self.sh(*args)
        if "Error" in out:
            raise TvError(f"TV could not open that link: {out.splitlines()[-1]}")

    # ---- reading the screen ----------------------------------------------
    async def ui_nodes(self) -> list[ui.Node]:
        await self.sh("uiautomator", "dump", UI_DUMP_PATH)
        return ui.parse_hierarchy(await self.sh("cat", UI_DUMP_PATH))

    async def screenshot_jpeg(self, max_width: int = 1280) -> bytes:
        from PIL import Image

        try:
            raw = await self.adb.exec_out("screencap", "-p")
        except AdbError as e:
            raise TvError(str(e)) from e
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        if img.width > max_width:
            img = img.resize((max_width, round(img.height * max_width / img.width)))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        return buf.getvalue()

    async def playback(self) -> dict | None:
        try:
            out = await self.sh("dumpsys", "media_session")
        except TvError:
            return None
        m = re.search(r"PlaybackState \{state=(\d+)", out)
        if not m:
            return None
        names = {0: "none", 1: "stopped", 2: "paused", 3: "playing", 6: "buffering"}
        title = re.search(r"description=([^\n,]+)", out)
        return {"state": names.get(int(m.group(1)), m.group(1)),
                "title": title.group(1).strip() if title else None}

    async def status(self) -> dict:
        try:
            awake = await self.awake()
        except TvError as e:
            return {"power": "unreachable", "error": str(e),
                    "hint": "TV may be in standby with network debugging off, or the IP changed"}
        pkg = await self.foreground() if awake else None
        app = next((a.key for a in self.cfg.apps.values() if a.package == pkg), None)
        return {"power": "awake" if awake else "asleep", "package": pkg, "app": app,
                "volume": await self.volume_info() if awake else None,
                "playback": await self.playback() if awake else None}
