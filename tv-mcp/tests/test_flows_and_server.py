import pytest

from tvmcp import youtube
from tvmcp.probe import parse_intent_filters
from tvmcp.server import build_server


async def test_play_title_passes_profile_gate_and_refires_link(flows, fake):
    out = await flows.play_title("panchayat s4e1", who="Priya")
    assert fake.selected == "Priya"
    assert out["status"] == "playing"
    assert fake.now_playing == "https://app.primevideo.com/detail?gti=X1"
    assert out["profile_gate"]["status"] == "selected"


async def test_play_title_without_refire_reports_not_playing(flows, fake, cfg):
    cfg.apps["prime"].profiles.refire_link = False
    out = await flows.play_title("panchayat s4e1", who="Priya")
    assert out["status"] == "launched" and "screenshot" in out["note"]


async def test_play_title_no_gate_when_app_goes_straight_in(flows, fake):
    fake.gated_packages = set()
    out = await flows.play_title("panchayat season 4 episode 1")
    assert out["status"] == "playing" and out["profile_gate"] is None


async def test_unknown_title_is_not_guessed(flows):
    assert (await flows.play_title("some random film"))["status"] == "not_in_library"


async def test_open_app_with_profile(flows, fake):
    out = await flows.open_app("prime video", "adi")
    assert fake.selected == "Aditya" and out["profile_gate"]["status"] == "selected"


def test_youtube_links_validated():
    assert youtube.watch_url("dQw4w9WgXcQ").endswith("v=dQw4w9WgXcQ")
    with pytest.raises(ValueError):
        youtube.watch_url("x; reboot")


def test_pick_prefers_live():
    vs = [youtube.Video("a" * 11, "song", "c", 200, False), youtube.Video("b" * 11, "radio", "c", None, True)]
    assert youtube.pick(vs, prefer_live=True).title == "radio"
    assert youtube.pick(vs).title == "song"


def test_intent_filter_parsing():
    dump = ('  abc com.x.app/.Main filter def\n    Action: "android.intent.action.VIEW"\n'
            '    Scheme: "https"\n    Authority: "www.x.com": -1\n    Path: "PatternMatcher{PREFIX: /title/}"\n'
            '  zzz com.other/.Main filter q\n    Scheme: "other"\n')
    got = parse_intent_filters(dump, "com.x.app")
    assert got["schemes"] == ["https"] and got["hosts"] == ["www.x.com"]


async def _server(tv, cfg, library):
    async def fake_search(q, n):
        return [youtube.Video("jfKfPfyJRdk", "lofi radio", "chan", None, True)]
    return build_server(tv, cfg, library, search=fake_search)


async def test_server_exposes_only_the_intended_tools(tv, cfg, library):
    names = {t.name for t in await (await _server(tv, cfg, library)).list_tools()}
    assert {"tv_status", "tv_power", "tv_volume", "tv_key", "tv_open_app", "tv_play_title",
            "tv_youtube_play", "tv_screenshot", "tv_select_profile"} <= names
    assert not any("shell" in n for n in names)


async def test_server_youtube_play_end_to_end(tv, cfg, library, fake):
    mcp = await _server(tv, cfg, library)
    res = await mcp.call_tool("tv_youtube_play", {"query": "lo-fi", "prefer_live": True})
    assert "lofi radio" in str(res)
    assert fake.foreground == "com.google.android.youtube.tv"
    assert fake.now_playing == "https://www.youtube.com/watch?v=jfKfPfyJRdk"


async def test_server_rejects_bad_key_and_reports_errors_not_crashes(tv, cfg, library):
    mcp = await _server(tv, cfg, library)
    with pytest.raises(Exception):
        await mcp.call_tool("tv_key", {"keys": ["format_disk"]})
    res = await mcp.call_tool("tv_open_app", {"app": "no-such-app"})
    assert "unknown app" in str(res)


async def test_server_screenshot_returns_image(tv, cfg, library):
    res = await (await _server(tv, cfg, library)).call_tool("tv_screenshot", {})
    assert "image" in str(res).lower()
