"""Voice wiring tests. No audio hardware or model downloads: services are stubs."""
from types import SimpleNamespace

import pytest

pytest.importorskip("pipecat")

from pipecat.frames.frames import InputAudioRawFrame, TextFrame
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.tests.utils import run_test

from tvmcp.server import build_server
from tvmcp.voice import bridge
from tvmcp.voice.agent import VoiceOptions, build_task, system_prompt
from tvmcp.voice.gate import PushToTalkGate


class StubLLM(FrameProcessor):
    def __init__(self):
        super().__init__()
        self.handlers = {}

    def register_function(self, name, handler, **kw):
        self.handlers[name] = handler


class Pass(FrameProcessor):
    pass


class StubTransport:
    def input(self):
        return Pass()

    def output(self):
        return Pass()


async def _server(tv, cfg, library):
    return build_server(tv, cfg, library)


async def test_schemas_are_simplified_for_small_models(tv, cfg, library):
    tools = {t.name: t for t in await (await _server(tv, cfg, library)).list_tools()}
    vol = bridge.to_function_schema(tools["tv_volume"])
    assert vol.properties["action"]["enum"] == ["set", "up", "down", "mute", "unmute"]
    assert vol.required == ["action"]
    app = bridge.to_function_schema(tools["tv_open_app"])
    assert app.properties["profile"] == {"type": "string"}          # `str | None` collapsed, title dropped
    keys = bridge.to_function_schema(tools["tv_key"])
    assert keys.properties["keys"]["type"] == "array" and "enum" in keys.properties["keys"]["items"]


async def test_register_skips_screenshot_and_handlers_drive_the_tv(tv, cfg, library, fake):
    server = await _server(tv, cfg, library)
    llm = StubLLM()
    schema = await bridge.register_tools(server, llm)
    assert "tv_screenshot" not in llm.handlers and "tv_status" in llm.handlers
    assert len(schema.standard_tools) == len(llm.handlers)

    got = {}

    async def cb(result, **kw):
        got["r"] = result

    await llm.handlers["tv_power"](SimpleNamespace(arguments={"action": "off"}, result_callback=cb))
    assert fake.awake is False and "asleep" in got["r"]


async def test_handler_turns_bad_arguments_into_an_error_the_model_can_read(tv, cfg, library):
    llm = StubLLM()
    await bridge.register_tools(await _server(tv, cfg, library), llm)
    got = {}

    async def cb(result, **kw):
        got["r"] = result

    await llm.handlers["tv_key"](SimpleNamespace(arguments={"keys": ["format_disk"]}, result_callback=cb))
    assert '"ok": false' in got["r"]


async def test_gate_drops_audio_until_opened_and_passes_text():
    audio = InputAudioRawFrame(audio=b"\0" * 320, sample_rate=16000, num_channels=1)
    closed = PushToTalkGate()
    down, _ = await run_test(closed, frames_to_send=[audio, TextFrame("hi")], expected_down_frames=[TextFrame])
    assert [type(f) for f in down] == [TextFrame]

    opened = PushToTalkGate(always_open=True)
    down, _ = await run_test(opened, frames_to_send=[audio], expected_down_frames=[InputAudioRawFrame])
    assert len(down) == 1


async def test_gate_open_close_cycle():
    g = PushToTalkGate(max_open=5)
    assert not g.is_open
    g.open()
    assert g.is_open
    g.close()
    assert not g.is_open


async def test_pipeline_builds_with_stubs(tv, cfg, library):
    task, gate = await build_task(await _server(tv, cfg, library), VoiceOptions(),
                                  transport=StubTransport(), stt=Pass(), tts=Pass(), llm=StubLLM())
    assert task is not None and isinstance(gate, PushToTalkGate)


def test_person_goes_into_the_prompt():
    assert "Aditya" in system_prompt("Aditya") and "default is used" in system_prompt(None)
