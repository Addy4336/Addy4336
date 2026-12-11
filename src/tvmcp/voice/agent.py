"""Build and run the Pipecat pipeline."""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from typing import Any

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.services.kokoro.tts import KokoroTTSService
from pipecat.services.whisper.stt import WhisperSTTService
from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams

from .bridge import DEFAULT_EXCLUDE, register_tools
from .gate import PushToTalkGate, listen_for_enter

SYSTEM_PROMPT = """You are the voice of a living-room TV remote. The user talks to you from the sofa.

Rules:
- To do anything on the TV, call a tool. Never claim you did something you did not call a tool for.
- Reply in ONE short spoken sentence. No lists, no markdown, no emojis. Say what happened, not how.
- If a tool returns ok=false or an error, say so briefly and offer one fix.
- Volume: use small steps unless a level is asked for. Do not turn the TV off unless asked.
- Music or background sounds ("lo-fi", "jazz radio"): use tv_youtube_play with prefer_live=true.
- Shows and episodes: use tv_play_title. If it says not_in_library, say you don't have that saved.
- {person}"""


@dataclass
class VoiceOptions:
    llm: str = "ollama:qwen2.5:7b-instruct"   # provider:model
    stt_model: str = "small"                   # whisper size; multilingual copes with Hindi/English mixes
    voice: str = "af_heart"                    # Kokoro voice
    open_mic: bool = False                     # default is push-to-talk
    person: str | None = None                  # whose profile to use by default
    base_url: str = "http://localhost:11434/v1"


def build_llm(spec: str, base_url: str):
    provider, _, model = spec.partition(":")
    if provider == "ollama":
        from pipecat.services.ollama.llm import OLLamaLLMService
        return OLLamaLLMService(base_url=base_url, settings=OLLamaLLMService.Settings(model=model))
    if provider == "anthropic":
        from pipecat.services.anthropic.llm import AnthropicLLMService
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise SystemExit("ANTHROPIC_API_KEY is not set (or use --llm ollama:<model> for a free local model)")
        return AnthropicLLMService(api_key=key, settings=AnthropicLLMService.Settings(model=model))
    raise SystemExit(f"unknown LLM provider {provider!r}; use ollama:<model> or anthropic:<model>")


def system_prompt(person: str | None) -> str:
    line = (f"The person speaking is {person}. Use profile '{person}' for apps and titles unless they name someone else."
            if person else "If no profile is named, leave it out and the default is used.")
    return SYSTEM_PROMPT.format(person=line)


async def build_task(server: Any, opts: VoiceOptions, *, transport=None, stt=None, tts=None,
                     llm=None) -> tuple[PipelineWorker, PushToTalkGate]:
    """Wire the pipeline. Any piece can be injected (tests do); by default the real local ones are built,
    which downloads the Whisper and Kokoro models on first use."""
    transport = transport or LocalAudioTransport(
        LocalAudioTransportParams(audio_in_enabled=True, audio_out_enabled=True))
    stt = stt or WhisperSTTService(settings=WhisperSTTService.Settings(model=opts.stt_model))
    tts = tts or KokoroTTSService(settings=KokoroTTSService.Settings(voice=opts.voice))
    llm = llm or build_llm(opts.llm, opts.base_url)

    tools = await register_tools(server, llm, DEFAULT_EXCLUDE)
    context = LLMContext([{"role": "system", "content": system_prompt(opts.person)}], tools=tools)
    pair = LLMContextAggregatorPair(
        context, user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()))
    gate = PushToTalkGate(always_open=opts.open_mic)

    pipeline = Pipeline([transport.input(), gate, stt, pair.user(), llm, tts, transport.output(), pair.assistant()])
    return PipelineWorker(pipeline, params=PipelineParams()), gate


async def run(server: Any, opts: VoiceOptions) -> None:
    task, gate = await build_task(server, opts)
    listener = None if opts.open_mic else asyncio.create_task(listen_for_enter(gate))
    try:
        await PipelineRunner().run(task)
    finally:
        if listener:
            listener.cancel()
