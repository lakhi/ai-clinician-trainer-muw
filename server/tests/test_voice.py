"""GPT-Realtime through the real library, with a small server that behaves like Azure."""

import asyncio
import base64
import json

from websockets.asyncio.server import ServerConnection, serve

import voice
from settings import Azure
from voice import Said, open_voice

ASIDE, ANSWER = b"\x01\x00" * 480, b"\x02\x00" * 480


def sound(item: str, pcm: bytes) -> dict:
    return {"type": "response.output_audio.delta", "item_id": item, "delta": base64.b64encode(pcm).decode()}


def text(item: str, words: str) -> dict:
    return {"type": "response.output_audio_transcript.delta", "item_id": item, "delta": words}


def part(event: str, item: str, phase: str) -> dict:
    message = {"id": item, "type": "message", "role": "assistant", "status": "completed", "phase": phase, "content": []}
    return {"type": f"response.output_item.{event}", "item": message}


# As Azure sent it on 31-Dec-2026: the last sound of the aside comes after the answer has begun.
AN_ANSWER_WITH_AN_ASIDE = [
    part("added", "aside", "commentary"),
    text("aside", "This is important, "),
    sound("aside", ASIDE),
    text("aside", "let me think."),
    part("added", "answer", "final_answer"),
    text("answer", "Since this morning."),
    sound("aside", ASIDE),
    sound("answer", ANSWER),
    text("aside", " Now I answer."),
    part("done", "aside", "commentary"),
    sound("answer", ANSWER),
    {"type": "response.output_audio_transcript.done", "item_id": "answer", "transcript": "Since this morning."},
    part("done", "answer", "final_answer"),
]


async def like_azure(websocket: ServerConnection) -> None:
    async def send(**event: object) -> None:
        await websocket.send(json.dumps({"event_id": "event", **event}))

    await send(type="session.created", session={"type": "realtime", "id": "session"})
    async for message in websocket:
        match json.loads(message)["type"]:
            case "session.update":
                await send(type="session.updated", session={"type": "realtime", "id": "session"})
            case "response.create":
                response = {"id": "response", "object": "realtime.response", "status": "in_progress", "output": []}
                await send(type="response.created", response=response)
                for event in AN_ANSWER_WITH_AN_ASIDE:
                    await send(response_id="response", output_index=0, content_index=0, **event)
                await send(type="response.done", response={**response, "status": "completed"})


def test_only_the_patient_is_heard(monkeypatch):
    async def play() -> tuple[bytes, list[Said]]:
        async with serve(like_azure, "127.0.0.1", 0) as server:
            here = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            monkeypatch.setattr(
                voice._Realtime, "_realtime_ws_base", lambda _: here
            )  # it only knows addresses of Azure
            async with open_voice("realtime", "You are Mia.", Azure("https://azure.invalid", "none")) as patient:
                heard = bytearray()
                async with asyncio.timeout(5):
                    async for chunk in patient.speech():
                        heard += chunk
                        if len(heard) >= 2 * len(ANSWER):
                            break
                await asyncio.sleep(0.1)
            return bytes(heard), patient.written()

    heard, written = asyncio.run(play())
    assert heard == ANSWER * 2
    assert written == [Said("patient", "Since this morning.")]
