"""Push-to-talk gate.

The TV's own audio loops back into the room mic, so an always-open mic hears the show and the
agent's own voice. In push-to-talk mode this processor drops microphone audio until you press
Enter, then closes again when your turn ends (or after `max_open` seconds).
"""
from __future__ import annotations

import asyncio
import sys

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    Frame,
    InputAudioRawFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

CLOSE_ON = (UserStoppedSpeakingFrame, BotStartedSpeakingFrame)


class PushToTalkGate(FrameProcessor):
    def __init__(self, *, always_open: bool = False, max_open: float = 15.0, **kwargs):
        super().__init__(**kwargs)
        self.always_open = always_open
        self.max_open = max_open
        self._open = False
        self._timer: asyncio.TimerHandle | None = None

    @property
    def is_open(self) -> bool:
        return self.always_open or self._open

    def open(self) -> None:
        self._open = True
        if self._timer:
            self._timer.cancel()
        self._timer = asyncio.get_running_loop().call_later(self.max_open, self.close)

    def close(self) -> None:
        self._open = False
        if self._timer:
            self._timer.cancel()
            self._timer = None

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame) and not self.is_open:
            return  # mic closed: drop the audio
        if isinstance(frame, CLOSE_ON):
            self.close()
        await self.push_frame(frame, direction)


async def listen_for_enter(gate: PushToTalkGate) -> None:
    """Open the gate every time Enter is pressed (stdin is read in a thread)."""
    print("Push-to-talk: press Enter, then speak.  Ctrl+C to quit.", file=sys.stderr)
    while True:
        line = await asyncio.to_thread(sys.stdin.readline)
        if line == "":  # stdin closed
            return
        gate.open()
        print("listening...", file=sys.stderr)
