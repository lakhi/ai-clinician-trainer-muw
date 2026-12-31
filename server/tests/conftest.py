"""Tools for all tests: a clock that jumps, a browser and a storage that only exist in memory."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import numpy as np
import pytest

for name in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_KEY", "PATIENT_FILE"):
    os.environ.pop(name, None)  # tests never reach Azure and never see the real patient
os.environ["TEST_PAGE"] = "1"

from call import Call  # noqa: E402
from fake_voice import tone  # noqa: E402
from voice import BYTES_PER_SECOND  # noqa: E402

PIECE_S = 0.02


class JumpingLoop(asyncio.SelectorEventLoop):
    """Its clock jumps to the next event instead of waiting for it, so a call of 30 minutes takes a moment."""

    def __init__(self) -> None:
        super().__init__()
        self._clock = 0.0
        look = self._selector.select

        def jump(timeout: float | None) -> list:
            ready = look(0)
            if not ready and timeout is None:
                return look(0.01)  # only another thread can wake us
            if not ready:
                self._clock += max(timeout, 0)
            return ready

        self._selector.select = jump

    def time(self) -> float:
        return self._clock

    async def shutdown_default_executor(self, timeout: float | None = None) -> None:  # noqa: ASYNC109
        await super().shutdown_default_executor()  # its time limit would be over at once


@pytest.fixture
def run():
    def run(coroutine: Coroutine[Any, Any, Any]) -> Any:
        with asyncio.Runner(loop_factory=JumpingLoop) as runner:
            return runner.run(coroutine)

    return run


class Memory:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def save(self, name: str, data: bytes) -> None:
        self.files[name] = data

    async def save_file(self, name: str, file: Path) -> None:
        self.files[name] = file.read_bytes()

    async def load(self, name: str) -> bytes:
        return self.files[name]

    async def names(self, start: str = "") -> list[str]:
        return sorted(name for name in self.files if name.startswith(start))

    async def delete(self, name: str) -> None:
        del self.files[name]


class FakeBrowser:
    def __init__(self) -> None:
        self.played = 0.0
        self.told: list[tuple[str, dict[str, object]]] = []

    def play(self, pcm: bytes) -> None:
        self.played += len(pcm) / BYTES_PER_SECOND

    def tell(self, kind: str, **details: object) -> None:
        self.told.append((kind, details))

    def kinds(self) -> list[str]:
        return [str(details.get("what", kind)) for kind, details in self.told]


async def microphone(call: Call, seconds: float, *speech: tuple[float, float]) -> None:
    """Sends audio like a browser that has just connected. `speech` says from when to when the clinician talks."""
    loop = asyncio.get_running_loop()
    began = loop.time()
    for i in range(round(seconds / PIECE_S)):
        at = i * PIECE_S
        talking = any(start <= at < end for start, end in speech)
        call.hear(tone(PIECE_S, 200) if talking else bytes(round(PIECE_S * BYTES_PER_SECOND)), round(at * 1000))
        await asyncio.sleep(max(0.0, began + at + PIECE_S - loop.time()))


def when_loud(samples: np.ndarray, rate: int = 24_000) -> list[tuple[float, float]]:
    """From when to when there is sound, rounded to 0.1 seconds. Pauses under 0.2 seconds do not count."""
    window = rate // 50
    loud = np.abs(samples[: len(samples) // window * window].reshape(-1, window)).mean(axis=1) > 100
    spans: list[list[float]] = []
    for i in np.flatnonzero(loud):
        at = i * window / rate
        if spans and at - spans[-1][1] < 0.2:
            spans[-1][1] = at + window / rate
        else:
            spans.append([at, at + window / rate])
    return [(round(float(a), 1), round(float(b), 1)) for a, b in spans]
