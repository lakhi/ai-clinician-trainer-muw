"""The way from a browser to a call and back, with the fake voice and in real time."""

import json
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import main
from fake_voice import tone
from storage import Folder


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "storage", Folder(tmp_path))
    with TestClient(main.app) as client:
        yield client


def receive_until(socket, kind: str) -> tuple[dict, int]:
    """Waits for a message from the server. Also returns how many bytes of audio came before it."""
    audio = 0
    while True:
        message = socket.receive()
        if data := message.get("bytes"):
            audio += len(data)
        elif (told := json.loads(message["text"]))["type"] == kind:
            return told, audio


def send_audio(socket, pieces: int) -> None:
    for i in range(pieces):
        socket.send_bytes((i * 20).to_bytes(4, "little") + tone(0.02))


def test_a_whole_call(client, tmp_path):
    with client.websocket_connect("/ws/call") as socket:
        socket.send_json({"type": "start", "model": "realtime"})
        connected, _ = receive_until(socket, "connected")
        assert connected["seconds_left"] == 1800
        assert client.get("/health").json() == {"running_calls": 1}
        send_audio(socket, 20)
        time.sleep(0.6)
        socket.send_json({"type": "end"})
        over, heard = receive_until(socket, "over")
        assert over["status"] == "complete"
        assert heard > 0  # the greeting
        saved, _ = receive_until(socket, "saved")
        assert saved["length_s"] >= 0.6
    assert client.get("/health").json() == {"running_calls": 0}

    files = [path.name for path in (tmp_path / connected["call"]).iterdir() if path.is_file()]
    assert sorted(files) == ["call.json", "recording.flac"]
    [listed] = client.get("/test/recordings").json()
    assert (listed["model"], listed["status"], len(listed["patient_version"])) == ("realtime", "complete", 12)
    assert {"who": "patient", "text": "(tone)"} in listed["written_by_voice_model"]
    assert client.get(f"/test/recordings/{connected['call']}").content.startswith(b"fLaC")


def test_coming_back_after_a_break(client):
    with client.websocket_connect("/ws/call") as socket:
        socket.send_json({"type": "start", "model": "live"})
        first, _ = receive_until(socket, "connected")
    with client.websocket_connect("/ws/call") as socket:
        socket.send_json({"type": "continue", "call": first["call"]})
        second, _ = receive_until(socket, "connected")
        assert second["call"] == first["call"]
        socket.send_json({"type": "end"})
        receive_until(socket, "saved")


def test_coming_back_too_late(client):
    with client.websocket_connect("/ws/call") as socket:
        socket.send_json({"type": "continue", "call": "20261230-120000-abcdef"})
        receive_until(socket, "gone")


def test_other_websites_cannot_start_calls(client):
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws/call", headers={"origin": "https://example.org"}),
    ):
        pass


def test_broken_audio_is_ignored(client):
    with client.websocket_connect("/ws/call") as socket:
        socket.send_json({"type": "start"})
        receive_until(socket, "connected")
        for broken in (b"", b"abc", b"\0" * 7, b"\0" * 200_000):
            socket.send_bytes(broken)
        socket.send_json({"type": "end"})
        assert receive_until(socket, "over")[0]["status"] == "complete"


def test_failed_start_is_reported(client, monkeypatch):
    monkeypatch.setattr(main, "voice_for", lambda model, patient: 1 / 0)
    with client.websocket_connect("/ws/call") as socket:
        socket.send_json({"type": "start"})
        receive_until(socket, "failed")


def test_recording_is_rescued_after_a_crash(tmp_path, monkeypatch):
    (tmp_path / "old/pieces").mkdir(parents=True)
    (tmp_path / "old/pieces/00001.pcm").write_bytes(tone(1) + tone(1))  # two sides, one second
    monkeypatch.setattr(main, "storage", Folder(tmp_path))
    with TestClient(main.app) as client:
        [listed] = client.get("/test/recordings").json()
    assert (listed["call"], listed["status"], listed["length_s"]) == ("old", "stopped", 1.0)
    assert not list((tmp_path / "old/pieces").iterdir())
