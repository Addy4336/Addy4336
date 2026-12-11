"""`tv-mcp probe`: ask the real TV what it supports, so deep links and packages come from facts.

Run it once with the TV on, then use the report to fill in config.yaml / library.yaml.
It only reads (getprop, pm list, dumpsys, uiautomator dump, screencap); it presses nothing.
"""
from __future__ import annotations

import re

from .config import Config
from .driver import Tv, TvError

STREAMING_HINTS = ("hotstar", "jio", "netflix", "amazon", "primevideo", "youtube", "sonyliv", "zee5", "spotify")


def parse_intent_filters(dump: str, package: str) -> dict:
    """Collect deep-link schemes/hosts/paths from `dumpsys package` filter blocks of one package."""
    schemes, hosts, paths = set(), set(), set()
    in_block = False
    for line in dump.splitlines():
        if package + "/" in line and "filter" in line:
            in_block = True
            continue
        if in_block:
            s = line.strip()
            if m := re.match(r'Scheme: "([^"]+)"', s):
                schemes.add(m.group(1))
            elif m := re.match(r'Authority: "([^"]+)"', s):
                hosts.add(m.group(1))
            elif m := re.match(r'Path: "(.+)"', s):
                paths.add(m.group(1))
            elif not re.match(r"(Action|Category|Scheme|Authority|Path|mPriority|AutoVerify|StaticType)", s):
                in_block = False
    return {"schemes": sorted(schemes), "hosts": sorted(hosts), "paths": sorted(paths)}


async def probe(tv: Tv, cfg: Config) -> dict:
    report: dict = {"addr": cfg.addr, "checks": {}}
    ok = report["checks"]

    async def attempt(name, coro):
        try:
            ok[name] = {"ok": True, "value": await coro}
        except Exception as e:  # report every failure, never stop
            ok[name] = {"ok": False, "error": str(e)}

    async def prop(k):
        return await tv.sh("getprop", k)

    for k in ("ro.product.manufacturer", "ro.product.model", "ro.build.version.release", "ro.build.version.sdk"):
        await attempt(k, prop(k))
    await attempt("awake", tv.awake())
    await attempt("volume", tv.volume_info())
    await attempt("foreground", tv.foreground())
    await attempt("playback", tv.playback())
    await attempt("ui_dump", _ui_labels(tv))
    await attempt("screenshot", _shot_size(tv))

    try:
        pkgs = [p.removeprefix("package:") for p in (await tv.sh("pm", "list", "packages", "-3")).splitlines()]
    except TvError as e:
        report["error"] = str(e)
        return report
    report["streaming_packages"] = sorted(p for p in pkgs if any(h in p.lower() for h in STREAMING_HINTS))
    report["apps"] = {}
    for key, app in cfg.apps.items():
        pkg = app.package
        entry = {"configured_package": pkg, "installed": pkg in pkgs}
        if pkg in pkgs:
            entry["deep_links"] = parse_intent_filters(await tv.sh("dumpsys", "package", pkg), pkg)
        report["apps"][key] = entry
    return report


async def _ui_labels(tv: Tv):
    return [n.label for n in await tv.ui_nodes() if n.label][:20]


async def _shot_size(tv: Tv):
    return len(await tv.screenshot_jpeg())
