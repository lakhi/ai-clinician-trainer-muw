"""Both voice models behind one small interface, so that the rest of the app does not care which one is speaking.

GPT-Realtime waits for us: call.py decides when the patient answers and when she stops. GPT-Live decides that by itself.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelResponse,
    RealtimeInputSpeechEndEvent,
    RealtimeInputSpeechStartEvent,
    RealtimeSessionErrorEvent,
    RealtimeTurnCompleteEvent,
    SpeechPart,
    SystemPromptPart,
)
from pydantic_ai.providers.azure import AzureProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.realtime import RealtimeError, RealtimeSession
from pydantic_ai.realtime.azure import AzureRealtimeConnection, AzureRealtimeModel
from pydantic_ai.realtime.codec import RealtimeCodecEvent
from pydantic_ai.realtime.openai import OpenAIRealtimeModelSettings
from pydantic_ai.realtime.openai_live import OpenAILiveModel, OpenAILiveModelSettings

from settings import Azure

log = logging.getLogger(__name__)

RATE = 24_000  # samples a second, 16-bit mono, in both directions
BYTES_PER_SECOND = RATE * 2

ModelName = Literal["realtime", "live"]

LIVE_RULES = """

# How you take turns
Backchannel policy: stay almost silent while the other person speaks.
Interruption policy: keep talking when the other person only makes a small listening sound such as "mhm" or "okay".
Stop at once when they really start to speak.
When they pause in the middle of a thought, wait.
"""

TEXT_MODEL_RULES = """

A voice plays this person in a live conversation and asks you when it does not know how to go on. Reply with exactly
what this person says now, in the language of the conversation, and nothing else."""

BEGIN = "The conversation starts now, and you speak first, as described above."


@dataclass(frozen=True)
class SpeechStarted:
    """The voice model hears someone speak."""


@dataclass(frozen=True)
class SpeechEnded:
    """The voice model thinks that the clinician has finished."""


@dataclass(frozen=True)
class Blocked:
    """A safety filter held back an answer, or ended the whole call."""

    ends_call: bool


@dataclass(frozen=True)
class Failed:
    """The connection to the voice model is gone."""

    reason: str


Event = SpeechStarted | SpeechEnded | Blocked | Failed


@dataclass(frozen=True)
class Said:
    """What the voice model itself wrote down. GPT-Realtime only writes down the patient."""

    who: Literal["clinician", "patient"]
    text: str


class Voice(Protocol):
    """One conversation with a voice model."""

    decides_turns: bool

    async def hear(self, pcm: bytes) -> None:
        """Gives the voice model what the clinician's microphone picked up."""

    def speech(self) -> AsyncIterator[bytes]:
        """The patient's speech. It can arrive much faster than it is spoken."""

    def events(self) -> AsyncIterator[Event]: ...

    async def answer(self) -> None:
        """Lets the patient answer now. Only if the voice model does not decide about turns itself."""

    async def stop(self) -> None:
        """Ends the patient's answer where the clinician stopped listening. Only as above."""

    def written(self) -> list[Said]:
        """The conversation in the voice model's own words. Complete once the connection is closed."""


class AzureVoice:
    def __init__(self, session: RealtimeSession, decides_turns: bool) -> None:
        self.decides_turns = decides_turns
        self._session = session
        self._speech = session.stream_audio()  # from the start, so that her first word is not missed

    async def hear(self, pcm: bytes) -> None:
        await self._session.send_audio(pcm)

    def speech(self) -> AsyncIterator[bytes]:
        return self._speech

    async def answer(self) -> None:
        await self._session.create_response()

    async def stop(self) -> None:
        await self._session.interrupt(played_bytes=self._session.played_audio_bytes)

    async def events(self) -> AsyncIterator[Event]:
        try:
            async for event in self._session:
                match event:
                    case RealtimeInputSpeechStartEvent():
                        yield SpeechStarted()
                    case RealtimeInputSpeechEndEvent():
                        yield SpeechEnded()
                    case RealtimeTurnCompleteEvent() if self._last_answer_was_blocked():
                        yield Blocked(ends_call=False)
                    case RealtimeSessionErrorEvent(code="live_session_content"):
                        yield Blocked(ends_call=True)
                    case RealtimeSessionErrorEvent():
                        log.warning("voice model reports %s (recoverable: %s)", event.code, event.recoverable)
        except RealtimeError as error:
            yield Failed(str(error))
        else:
            yield Failed("the voice model closed the connection")

    def written(self) -> list[Said]:
        parts = (part for message in self._session.new_messages() for part in message.parts)
        return [
            Said("patient" if part.speaker == "assistant" else "clinician", part.transcript.strip())
            for part in parts
            if isinstance(part, SpeechPart) and part.transcript and part.transcript.strip()
        ]

    def _last_answer_was_blocked(self) -> bool:
        messages = self._session.new_messages()
        last = messages[-1] if messages else None
        return isinstance(last, ModelResponse) and last.finish_reason == "content_filter"


@asynccontextmanager
async def open_voice(model: ModelName, patient: str, azure: Azure) -> AsyncIterator[Voice]:
    """Connects to a voice model that plays the described patient. She speaks first."""
    if model == "realtime":
        async with Agent(instructions=patient).realtime(_realtime(azure)).session() as session:
            voice = AzureVoice(session, decides_turns=False)
            await session.send(SystemPromptPart(BEGIN))
            yield voice
    else:
        # The agent's instructions only reach the text model. The voice gets the patient in _live().
        async with Agent(instructions=patient + TEXT_MODEL_RULES).realtime(_live(patient, azure)).session() as session:
            yield AzureVoice(session, decides_turns=True)


class _WithoutAsides(AzureRealtimeConnection):
    """Leaves out what GPT-Realtime-2.1 sometimes says out of role before the patient's answer, for example "This is
    important, let me think about it". Azure marks that part as commentary when it begins."""

    _aside: str | None = None

    def _map_event(self, data: dict[str, Any]) -> RealtimeCodecEvent | None:
        if data.get("type") == "response.output_item.added" and data["item"].get("phase") == "commentary":
            self._aside = data["item"]["id"]
            log.info("left out a sentence that the voice model said out of role")
        if self._aside and data.get("item_id") == self._aside:
            return None
        return super()._map_event(data)


class _Realtime(AzureRealtimeModel):
    _connection_type = _WithoutAsides


def _realtime(azure: Azure) -> AzureRealtimeModel:
    return _Realtime(
        azure.realtime_deployment,
        provider=AzureProvider.for_realtime(azure_endpoint=azure.endpoint, api_key=azure.key),
        settings=OpenAIRealtimeModelSettings(
            openai_voice=azure.voice,
            input_transcription_model=None,  # Azure Speech transcribes the recording after the call
            openai_turn_detection={
                "type": "semantic_vad",
                "eagerness": "low",
                "create_response": False,
                "interrupt_response": False,
            },
        ),
    )


def _live(patient: str, azure: Azure) -> OpenAILiveModel:
    # Pydantic AI 2.85 refuses its Azure provider for GPT-Live, so its OpenAI connection points to our Azure address.
    return OpenAILiveModel(
        azure.live_deployment,
        provider=OpenAIProvider(base_url=f"{azure.endpoint}/openai/v1", api_key=azure.key),
        settings=OpenAILiveModelSettings(
            openai_voice=azure.voice,
            openai_live_instructions=patient + LIVE_RULES + BEGIN,
            openai_live_delegation={"model": azure.text_deployment, "reasoning_effort": "medium"},
        ),
    )
