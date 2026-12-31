"""One running call: our server between the browser and the voice model.

The patient's speech is played out at speaking pace, so the call always knows what the clinician has heard so far. That
keeps interruptions exact, puts both sides of the recording on one timeline and makes both voice models look alike.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import dataclass
from typing import Literal, Protocol

import numpy as np

from recorder import Recorder
from voice import BYTES_PER_SECOND, Blocked, Failed, SpeechEnded, SpeechStarted, Voice

log = logging.getLogger(__name__)

Status = Literal["complete", "stopped", "blocked"]

PIECE = 960  # 20 ms of audio
START_DELAY_S = 0.15  # a new answer waits this long in the browser, so that small network delays stay inaudible
AHEAD_S = 0.4  # the browser never gets more than this in advance
LOUD = 200  # loudness from which a piece counts as speech, on a scale up to 32767
ONSET_S = 0.3  # the voice model reports speech a little after it began
FILL_AFTER_S = 0.2  # without audio from the browser for this long, the voice model hears silence
SAVE_EVERY_S = 5.0
LAST_SENTENCE_S = 5.0  # at the time limit, the patient may finish her sentence


@dataclass(frozen=True)
class Rules:
    """How a call behaves. All times are in seconds."""

    interrupt_after: float = 0.6
    """Whoever speaks this long over the patient interrupts her. Anything shorter is a "mhm"."""
    patience: float = 0.0
    """How much longer the patient waits before she answers."""
    limit: float = 30 * 60
    note_before_end: float = 5 * 60
    wait_for_return: float = 2 * 60
    """How long the patient stays on the line after the browser is gone."""


class Browser(Protocol):
    """What a call needs from the connection to the browser. Neither method waits."""

    def play(self, pcm: bytes) -> None: ...

    def tell(self, kind: str, **details: object) -> None: ...


@dataclass
class Turn:
    """What the clinician is saying right now. Only used when we decide about turns ourselves."""

    began_over_patient: bool
    over_patient: float
    """Seconds of speech while the patient was speaking as well."""
    last_sound: float
    interrupted: bool = False


def loudness(pcm: bytes) -> float:
    samples = np.frombuffer(pcm, np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0


class Call:
    def __init__(self, call_id: str, voice: Voice, recorder: Recorder, rules: Rules | None = None) -> None:
        self.id = call_id
        self.status: Status | None = None
        self.length = 0.0
        self.blocked_answers = 0
        self._voice, self._recorder, self._rules = voice, recorder, rules or Rules()
        self._loop = asyncio.get_running_loop()
        self._began = self._loop.time()
        self._over = asyncio.Event()
        self._microphone: asyncio.Queue[bytes] = asyncio.Queue()
        self._browser: Browser | None = None
        self._browser_since = 0.0
        self._browser_was_heard = False
        self._gone_since: float | None = 0.0
        self._speaks_until = 0.0
        self._cuts = 0
        self._answer_requested = False
        self._may_speak = True  # her greeting needs no request
        self._answering_later: asyncio.Task[None] | None = None
        self._turn: Turn | None = None
        self._sounds: deque[tuple[float, float]] = deque()

    # --- For the connection to the browser ---------------------------------------------------------------------------

    def now(self) -> float:
        return self._loop.time() - self._began

    def attach(self, browser: Browser) -> None:
        """A browser starts the call, or comes back to it."""
        self._browser, self._browser_since, self._gone_since = browser, self.now(), None
        self._browser_was_heard = False
        browser.tell("connected", call=self.id, seconds_left=round(self._rules.limit - self.now()))

    def detach(self, browser: Browser) -> None:
        if self._browser is browser:
            self._browser, self._gone_since = None, self.now()

    def tell(self, kind: str, **details: object) -> None:
        if self._browser:
            self._browser.tell(kind, **details)

    def hear(self, pcm: bytes, at_ms: int) -> None:
        """Audio from the microphone, recorded `at_ms` milliseconds after this browser connected."""
        if self.status is not None:
            return
        self._recorder.clinician(pcm, self._browser_since + at_ms / 1000, continues=self._browser_was_heard)
        self._browser_was_heard = True
        self._microphone.put_nowait(pcm)

    def end(self, status: Status) -> None:
        if self.status is None:
            self.status = status
            self._over.set()

    async def run(self) -> Status:
        """Runs until somebody or something ends the call, and returns how it ended."""
        jobs = [self._pass_on_microphone(), self._play_speech(), self._follow_events(), self._watch_clock()]
        tasks = [asyncio.create_task(job) for job in jobs]
        over = asyncio.create_task(self._over.wait())
        try:
            done, _ = await asyncio.wait([*tasks, over], return_when=asyncio.FIRST_COMPLETED)
            for task in done - {over}:
                if error := task.exception():
                    log.error("call %s broke", self.id, exc_info=error)
        finally:
            self.end("stopped")
            self.length = self.now()
            tasks += [over, *([self._answering_later] if self._answering_later else [])]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        assert self.status is not None
        self.tell("over", status=self.status)
        return self.status

    # --- The four jobs that run side by side -------------------------------------------------------------------------

    async def _pass_on_microphone(self) -> None:
        """Gives the voice model a steady stream: the microphone, or silence while the browser is late or gone."""
        passed_on = self.now()
        while True:
            try:
                pcm = await asyncio.wait_for(self._microphone.get(), FILL_AFTER_S)
            except TimeoutError:
                missing = self.now() - passed_on
                if missing <= 0:
                    continue
                pcm = bytes(round(missing * BYTES_PER_SECOND / 2) * 2)
            passed_on += len(pcm) / BYTES_PER_SECOND
            await self._voice.hear(pcm)
            if not self._voice.decides_turns:
                await self._watch_for_interruption(pcm)

    async def _play_speech(self) -> None:
        async for chunk in self._voice.speech():
            if not self._may_speak:  # she was stopped before this answer existed, so the voice model missed it
                await self._voice.stop()
                continue
            cuts = self._cuts
            for start in range(0, len(chunk), PIECE):
                if cuts != self._cuts:
                    break  # interrupted: nobody hears the rest
                piece = chunk[start : start + PIECE]
                if not self.speaking:
                    log.debug("%7.2f  patient speaks", self.now())
                    self._speaks_until = self.now() + START_DELAY_S
                    self._answer_requested = False
                self._recorder.patient(piece, self._speaks_until)
                if self._browser:
                    self._browser.play(piece)
                self._speaks_until += len(piece) / BYTES_PER_SECOND
                await asyncio.sleep(max(0.0, self._speaks_until - AHEAD_S - self.now()))

    async def _follow_events(self) -> None:
        async for event in self._voice.events():
            log.debug("%7.2f  %s", self.now(), event)
            match event:
                case SpeechStarted() if not self._voice.decides_turns:
                    await self._clinician_starts()
                case SpeechEnded() if not self._voice.decides_turns:
                    await self._clinician_finishes()
                case Blocked(ends_call=ends_call):
                    self.blocked_answers += 1
                    self._answer_requested = False
                    self.tell("blocked")
                    if ends_call:
                        self.end("blocked")
                case Failed(reason=reason):
                    log.error("call %s lost the voice model: %s", self.id, reason)
                    self.end("stopped")

    async def _watch_clock(self) -> None:
        rules, noted, saved = self._rules, False, 0.0
        while True:
            await asyncio.sleep(0.5)
            now = self.now()
            left = rules.limit - now
            if left <= rules.note_before_end and not noted:
                noted = True
                self.tell("ending_soon", seconds_left=round(left))
            if left <= 0 and (not self.speaking or left <= -LAST_SENTENCE_S):
                self.end("complete")
            if self._gone_since is not None and now - self._gone_since >= rules.wait_for_return:
                self.end("stopped")
            if now - saved >= SAVE_EVERY_S:
                saved = now
                await self._recorder.save(now)

    # --- Taking turns, only for GPT-Realtime -------------------------------------------------------------------------

    @property
    def speaking(self) -> bool:
        """Whether the clinician hears the patient right now."""
        return self.now() < self._speaks_until

    async def _clinician_starts(self) -> None:
        now = self.now()
        just_said = sum(length for at, length in self._sounds if now - at <= ONSET_S)
        self._turn = Turn(self.speaking, over_patient=just_said if self.speaking else 0.0, last_sound=now)
        if self._answering_later:
            self._answering_later.cancel()
            self._answering_later = None
        if self._answer_requested:
            await self._silence_patient()  # the answer she was about to give no longer fits

    async def _clinician_finishes(self) -> None:
        turn, self._turn = self._turn, None
        if turn and turn.began_over_patient and not turn.interrupted and self._speaks_until >= turn.last_sound:
            self.tell("turn", what="mhm", spoken=round(turn.over_patient, 2))
        elif self._rules.patience > 0:
            self._answering_later = asyncio.create_task(self._answer(after=self._rules.patience))
        else:
            await self._answer()

    async def _answer(self, after: float = 0.0) -> None:
        await asyncio.sleep(after)
        self._answer_requested = self._may_speak = True
        await self._voice.answer()

    async def _watch_for_interruption(self, pcm: bytes) -> None:
        now, length = self.now(), len(pcm) / BYTES_PER_SECOND
        while self._sounds and now - self._sounds[0][0] > ONSET_S:
            self._sounds.popleft()
        if loudness(pcm) < LOUD:
            return
        self._sounds.append((now, length))
        if turn := self._turn:
            turn.last_sound = now
            if self.speaking:
                turn.over_patient += length
                if turn.over_patient >= self._rules.interrupt_after:
                    turn.interrupted = True
                    self.tell("turn", what="interruption", spoken=round(turn.over_patient, 2))
                    await self._silence_patient()

    async def _silence_patient(self) -> None:
        """She falls silent at once. What nobody has heard yet is thrown away, in the recording as well."""
        log.debug("%7.2f  patient falls silent", self.now())
        self._cuts += 1
        self._answer_requested = self._may_speak = False
        self._speaks_until = min(self._speaks_until, self.now())
        self._recorder.cut_patient(self._speaks_until)
        self.tell("stop")
        await self._voice.stop()
