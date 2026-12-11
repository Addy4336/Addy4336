import pytest

from tvmcp.adb import SubprocessAdb
from tvmcp.driver import TvError


async def test_adb_quotes_every_argument(monkeypatch):
    adb = SubprocessAdb("1.2.3.4:5555")
    seen = {}

    async def fake_exec(argv, timeout):
        seen["argv"] = argv
        return 0, b"ok\n", ""

    monkeypatch.setattr(adb, "_exec", fake_exec)
    await adb.shell("input", "text", "a b; reboot")
    # the device shell receives ONE string in which the metacharacters are quoted
    assert seen["argv"][-1] == "input text 'a b; reboot'"


async def test_status_awake(tv, fake):
    s = await tv.status()
    assert s["power"] == "awake" and s["volume"]["level"] == 7
    assert s["package"] == "com.google.android.tvlauncher"


async def test_power_off_then_on(tv):
    assert (await tv.power("off"))["power"] == "asleep"
    assert (await tv.power("on"))["power"] == "awake"


async def test_volume_cap_on_set(tv, fake):
    out = await tv.set_volume(100)  # cap is 60% of 15 = 9
    assert fake.volume == 9 and out["capped"] is True


async def test_volume_up_stops_at_cap(tv, fake):
    fake.volume = 8
    await tv.step_volume("up", 5)
    assert fake.volume == 9


async def test_volume_set_falls_back_to_keys_when_set_ignored(tv, fake, monkeypatch):
    orig = fake._dispatch

    def ignore_set(a):
        return "" if "--set" in a else orig(a)

    monkeypatch.setattr(fake, "_dispatch", ignore_set)
    await tv.set_volume(40)  # 6 of 15
    assert fake.volume == 6


async def test_unknown_key_rejected(tv):
    with pytest.raises(TvError):
        await tv.key(["format_disk"])


async def test_open_missing_app_is_error(tv, fake):
    fake.packages.remove("com.netflix.ninja")
    with pytest.raises(TvError):
        await tv.open_package("com.netflix.ninja")


async def test_non_ascii_text_rejected(tv):
    with pytest.raises(TvError):
        await tv.type_text("पंचायत")


async def test_screenshot_is_downscaled_jpeg(tv):
    data = await tv.screenshot_jpeg()
    assert data[:2] == b"\xff\xd8"
