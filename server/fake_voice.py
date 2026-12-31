"""Stands in for a voice model: listens for loudness and answers with a soft tone. Needs no Azure and costs nothing."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import numpy as np

from voice import BYTES_PER_SECOND, RATE, Event, Said, SpeechEnded, SpeechStarted

LOUD, PAUSE_S = 200, 0.5


def tone(seconds: float, hertz: float = 330) -> bytes:
    t = np.arange(round(seconds * RATE)) / RATE
    return (np.sin(2 * np.pi * hertz * t) * 3000).astype(np.int16).tobytes()


class FakeVoice:
    """With `decides_turns` it behaves like GPT-Live: it answers by itself, at speaking pace, and can be spoken over."""

    def __init__(
        self, decides_turns: bool = False, answer_s: float = 2.0, thinks_s: float = 0.0, deaf_stops: int = 0
    ) -> None:
        self.decides_turns = decides_turns
        self.heard_s = 0.0
        self.answers = 0
        self.stops = 0
        self._answer_s = answer_s
        self._thinks_s = thinks_s
        self._deaf_stops = deaf_stops  # Azure ignores a stop that arrives before the answer exists
        self._answers_at: float | None = None
        self._speech: asyncio.Queue[bytes] = asyncio.Queue()
        self._events: asyncio.Queue[Event] = asyncio.Queue()
        self._to_say = b""
        self._spoken_s = 0.0
        self._quiet_s: float | None = None  # None while nobody speaks
        self._say(tone(0.4))

    def report(self, event: Event) -> None:
        self._events.put_nowait(event)

    async def hear(self, pcm: bytes) -> None:
        length = len(pcm) / BYTES_PER_SECOND
        self.heard_s += length
        loud = np.abs(np.frombuffer(pcm, np.int16)).mean() > LOUD if pcm else False
        if loud:
            if self._quiet_s is None:
                self._spoken_s = 0.0
                self.report(SpeechStarted())
            self._quiet_s = 0.0
            self._spoken_s += length
            if self.decides_turns and self._spoken_s > 0.6:
                self._to_say = b""
        elif self._quiet_s is not None:
            self._quiet_s += length
            if self._quiet_s >= PAUSE_S:
                self._quiet_s = None
                self.report(SpeechEnded())
                if self.decides_turns and not self._to_say:
                    await self.answer()
        if self._answers_at is not None and self.heard_s >= self._answers_at:
            self._answers_at = None
            self._say(tone(self._answer_s))
        if self.decides_turns and self._to_say:
            now, self._to_say = self._to_say[: len(pcm)], self._to_say[len(pcm) :]
            self._speech.put_nowait(now)

    async def speech(self) -> AsyncIterator[bytes]:
        while True:
            yield await self._speech.get()

    async def events(self) -> AsyncIterator[Event]:
        while True:
            yield await self._events.get()

    async def answer(self) -> None:
        self.answers += 1
        self._answers_at = self.heard_s + self._thinks_s

    async def stop(self) -> None:
        self.stops += 1
        if self.stops <= self._deaf_stops:
            return
        self._answers_at = None
        while not self._speech.empty():
            self._speech.get_nowait()

    def written(self) -> list[Said]:
        return [Said("patient", "(tone)")] * (1 + self.answers)

    def _say(self, pcm: bytes) -> None:
        if self.decides_turns:
            self._to_say = pcm
        else:  # like GPT-Realtime, all at once
            for start in range(0, len(pcm), 9600):
                self._speech.put_nowait(pcm[start : start + 9600])
