"""Records a call: both sides on one timeline, the clinician left and the patient right.

Only the last seconds are kept in memory. Everything older is saved in pieces, so a crash costs seconds, not the call.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import numpy as np
import soundfile

from storage import Storage
from voice import BYTES_PER_SECOND, RATE

CHANGEABLE_S = 5.0
"""Younger audio is not saved yet: some arrives late, and an interruption takes some of the patient's back."""

JITTER_S = 0.25
"""Audio from the microphone arrives a little early or late. Up to this much, it simply continues the previous piece."""

EXACT_S = 0.005
"""The same for audio whose place is known exactly."""


def _position(seconds: float) -> int:
    """The place in a track that belongs to a time, in bytes and always between two samples."""
    return max(0, round(seconds * RATE)) * 2


class Track:
    """One side of the call, without the part that is already saved."""

    def __init__(self) -> None:
        self.begin = 0
        self.audio = bytearray()

    @property
    def end(self) -> int:
        return self.begin + len(self.audio)

    def add(self, pcm: bytes, at_s: float, tolerance_s: float) -> None:
        gap = _position(at_s) - self.end
        if gap > _position(tolerance_s):
            self.audio.extend(bytes(gap))
        elif gap < -_position(tolerance_s):
            pcm = pcm[-gap:]  # this time is already filled
        self.audio.extend(pcm)

    def cut(self, at_s: float) -> None:
        del self.audio[max(0, _position(at_s) - self.begin) :]

    def take(self, until: int) -> bytes:
        """Removes everything before `until` and returns it, with silence where nothing was said."""
        length = max(0, until - self.begin)
        taken = bytes(self.audio[:length]).ljust(length, b"\0")
        del self.audio[:length]
        self.begin += length
        return taken


class Recorder:
    def __init__(self, storage: Storage, call_id: str) -> None:
        self._storage, self._call_id = storage, call_id
        self._clinician, self._patient = Track(), Track()
        self._pieces = 0
        self._saving = asyncio.Lock()

    def clinician(self, pcm: bytes, at_s: float, continues: bool = True) -> None:
        """`continues` is false for the first piece after a browser has connected."""
        self._clinician.add(pcm, at_s, JITTER_S if continues else EXACT_S)

    def patient(self, pcm: bytes, at_s: float) -> None:
        self._patient.add(pcm, at_s, EXACT_S)

    def cut_patient(self, at_s: float) -> None:
        """Forgets what the patient would have said after this moment. Nobody heard it."""
        self._patient.cut(at_s)

    async def save(self, now_s: float) -> None:
        """Saves everything that can no longer change."""
        await self._save_until(_position(now_s - CHANGEABLE_S))

    async def finish(self, length_s: float) -> float:
        """Saves the rest and turns the pieces into one lossless file. Returns its length in seconds."""
        await self._save_until(_position(length_s))
        return await join_pieces(self._storage, self._call_id)

    async def _save_until(self, until: int) -> None:
        async with self._saving:
            left, right = (np.frombuffer(track.take(until), np.int16) for track in (self._clinician, self._patient))
            if left.size:
                self._pieces += 1
                both = np.column_stack((left, right)).tobytes()
                await self._storage.save(f"{self._call_id}/pieces/{self._pieces:05}.pcm", both)


async def join_pieces(storage: Storage, call_id: str) -> float:
    """Builds `recording.flac` from the saved pieces. Also rescues a call whose server crashed."""
    names = await storage.names(f"{call_id}/pieces/")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "recording.flac"
        samples = 0
        with soundfile.SoundFile(file, "w", samplerate=RATE, channels=2, format="FLAC", subtype="PCM_16") as recording:
            for name in names:
                piece = np.frombuffer(await storage.load(name), np.int16).reshape(-1, 2)
                await asyncio.to_thread(recording.write, piece)
                samples += len(piece)
        if soundfile.info(file).frames != samples:
            raise OSError(f"recording {call_id} is incomplete, its pieces are kept")
        await storage.save_file(f"{call_id}/recording.flac", file)
    for name in names:
        await storage.delete(name)
    return samples * 2 / BYTES_PER_SECOND
