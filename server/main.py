"""The web server: carries audio between browsers and running calls, and delivers the pages."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Response, WebSocket
from fastapi.staticfiles import StaticFiles

from call import Call, Rules
from fake_voice import FakeVoice
from recorder import Recorder, join_pieces
from settings import HERE, settings
from storage import Folder, Storage
from voice import ModelName, Voice, open_voice

log = logging.getLogger(__name__)
if settings().test_page:
    logging.basicConfig(format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("call").setLevel(logging.DEBUG)

OUTBOX = 500  # messages that may wait for a slow browser, about 10 seconds of audio
LARGEST_PIECE = 48_000  # one second of audio

calls: dict[str, Call] = {}
running: set[asyncio.Task[None]] = set()
storage: Storage = Folder(settings().recordings)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await rescue_recordings()
    yield
    for call in list(calls.values()):
        call.end("stopped")
    if running:
        await asyncio.wait(running, timeout=25)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


async def rescue_recordings() -> None:
    """Completes recordings whose server stopped in the middle of a call."""
    for call_id in {name.split("/")[0] for name in await storage.names() if "/pieces/" in name}:
        length = await join_pieces(storage, call_id)
        log.warning("rescued the recording of call %s, %.0f s", call_id, length)
        if not await storage.names(f"{call_id}/call.json"):
            await storage.save(f"{call_id}/call.json", json.dumps({"status": "stopped", "length_s": length}).encode())


class Socket:
    """The connection to one browser. Sending never holds up the call: a browser that is too slow is dropped."""

    def __init__(self, websocket: WebSocket) -> None:
        self._websocket = websocket
        self._outbox: asyncio.Queue[bytes | str | None] = asyncio.Queue(OUTBOX)
        self._closing: asyncio.Task[None] | None = None

    def play(self, pcm: bytes) -> None:
        self._put(pcm)

    def tell(self, kind: str, **details: object) -> None:
        self._put(json.dumps({"type": kind, **details}))

    def finish(self) -> None:
        self._put(None)

    async def deliver(self) -> None:
        while (message := await self._outbox.get()) is not None:
            if isinstance(message, bytes):
                await self._websocket.send_bytes(message)
            else:
                await self._websocket.send_text(message)

    def _put(self, message: bytes | str | None) -> None:
        if not self._outbox.full():
            self._outbox.put_nowait(message)
        elif self._closing is None:
            self._closing = asyncio.create_task(self._websocket.close(1013))


@app.websocket("/ws/call")
async def talk(websocket: WebSocket) -> None:
    """Text messages control the call. Binary ones are audio: 4 bytes with the time in ms, then 16-bit mono."""
    if not from_our_page(websocket):
        await websocket.close(1008)
        return
    await websocket.accept()
    socket = Socket(websocket)
    delivering = asyncio.create_task(socket.deliver())
    call: Call | None = None
    try:
        call = await enter(await websocket.receive_json(), socket)
        if call:
            await listen(websocket, call)
    except Exception:
        log.exception("connection to a browser broke")
    finally:
        if call:
            call.detach(socket)
        socket.finish()
        await asyncio.wait([delivering], timeout=2)
        delivering.cancel()


async def enter(request: dict[str, Any], socket: Socket) -> Call | None:
    """Starts a call, or returns to one after a break."""
    if request.get("type") == "continue":
        call = calls.get(str(request.get("call")))
        if call is None:
            socket.tell("gone")
            return None
    else:
        model: ModelName = "live" if request.get("model") == "live" else "realtime"
        call = await start_call(model, rules_from(request))
        if call is None:
            socket.tell("failed")
            return None
    call.attach(socket)
    return call


async def listen(websocket: WebSocket, call: Call) -> None:
    while (message := await websocket.receive())["type"] != "websocket.disconnect":
        if audio := message.get("bytes"):
            if len(audio) % 2 == 0 and 4 < len(audio) <= LARGEST_PIECE + 4:
                call.hear(audio[4:], int.from_bytes(audio[:4], "little"))
        elif json.loads(message.get("text") or "{}").get("type") == "end":
            call.end("complete")


def from_our_page(websocket: WebSocket) -> bool:
    """Other websites that a visitor has open must not start calls. Programs send no origin and may."""
    origin = websocket.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == websocket.headers.get("host")


def rules_from(request: dict[str, Any]) -> Rules:
    """The test page may try out other values for taking turns."""
    if not settings().test_page:
        return Rules()
    interrupt_after, patience = (float(request.get(key, 0)) for key in ("interrupt_after", "patience"))
    return Rules(interrupt_after=min(max(interrupt_after or 0.6, 0.2), 2), patience=min(max(patience, 0), 3))


async def start_call(model: ModelName, rules: Rules) -> Call | None:
    """Connects to the voice model in a task of its own, which keeps running when the browser is gone."""
    ready: asyncio.Future[Call] = asyncio.get_running_loop().create_future()
    task = asyncio.create_task(run_call(model, rules, ready))
    running.add(task)
    task.add_done_callback(running.discard)
    try:
        return await ready
    except Exception:
        log.exception("could not start a call with %s", model)
        return None


async def run_call(model: ModelName, rules: Rules, ready: asyncio.Future[Call]) -> None:
    began = datetime.now(UTC)
    call_id = f"{began:%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    patient = await asyncio.to_thread(settings().patient_file.read_text, "utf-8")
    recorder = Recorder(storage, call_id)
    try:
        async with voice_for(model, patient) as voice:
            call = calls[call_id] = Call(call_id, voice, recorder, rules)
            ready.set_result(call)
            await call.run()
    except Exception as error:
        if not ready.done():
            ready.set_exception(error)
            return
        log.exception("call %s broke", call_id)
    finally:
        calls.pop(call_id, None)
    length = await recorder.finish(call.length)
    details = {
        "model": model,
        "began": began.isoformat(timespec="seconds"),
        "length_s": round(length, 1),
        "status": call.status or "stopped",
        "blocked_answers": call.blocked_answers,
        "patient_version": hashlib.sha256(patient.encode()).hexdigest()[:12],
        "written_by_voice_model": [asdict(said) for said in voice.written()],
    }
    await storage.save(f"{call_id}/call.json", json.dumps(details, ensure_ascii=False, indent=1).encode())
    call.tell("saved", length_s=round(length, 1))


@asynccontextmanager
async def voice_for(model: ModelName, patient: str) -> AsyncIterator[Voice]:
    if azure := settings().azure:
        async with open_voice(model, patient, azure) as voice:
            yield voice
    else:
        yield FakeVoice(decides_turns=model == "live")


@app.get("/health")
async def health() -> dict[str, int]:
    """Also tells whether a new version can be deployed: only when no call is running."""
    return {"running_calls": len(calls)}


if settings().test_page:

    @app.get("/test/recordings")
    async def list_recordings() -> list[dict[str, Any]]:
        names = [name for name in await storage.names() if name.endswith("/call.json")]
        return [{"call": name.split("/")[0], **json.loads(await storage.load(name))} for name in reversed(names)]

    @app.get("/test/recordings/{call_id}")
    async def recording(call_id: str) -> Response:
        if f"{call_id}/recording.flac" not in await storage.names(call_id):
            raise HTTPException(404)
        return Response(await storage.load(f"{call_id}/recording.flac"), media_type="audio/flac")

    app.mount("/", StaticFiles(directory=HERE / "testpage", html=True))
