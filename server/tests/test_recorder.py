"""The recording is the critical data: both sides, in the right place, and nothing lost."""

import io

import numpy as np
import pytest
import soundfile
from conftest import Memory, when_loud

from fake_voice import tone
from recorder import Recorder, join_pieces


def recording(memory: Memory) -> np.ndarray:
    samples, rate = soundfile.read(io.BytesIO(memory.files["call/recording.flac"]), dtype="int16")
    assert rate == 24_000
    return samples


def test_both_sides_on_one_timeline(run):
    memory = Memory()

    async def scene():
        recorder = Recorder(memory, "call")
        recorder.clinician(tone(1), 2.0)
        recorder.patient(tone(1.5), 4.0)
        recorder.clinician(tone(1), 6.0)
        return await recorder.finish(10.0)

    assert run(scene()) == 10.0
    samples = recording(memory)
    assert when_loud(samples[:, 0]) == [(2.0, 3.0), (6.0, 7.0)]
    assert when_loud(samples[:, 1]) == [(4.0, 5.5)]
    assert list(memory.files) == ["call/recording.flac"]  # the pieces are gone


def test_small_delays_leave_no_gaps(run):
    memory = Memory()

    async def scene():
        recorder = Recorder(memory, "call")
        for i in range(50):  # every other piece arrives 80 ms late
            recorder.clinician(tone(0.02), i * 0.02 + (0.08 if i % 2 else 0))
        await recorder.finish(3.0)

    run(scene())
    assert when_loud(recording(memory)[:, 0]) == [(0.0, 1.0)]


def test_start_of_a_sentence_is_exact(run):
    memory = Memory()

    async def scene():
        recorder = Recorder(memory, "call")
        recorder.clinician(tone(1), 0.2, continues=False)
        recorder.patient(tone(0.5), 0.15)
        recorder.patient(tone(0.5), 0.8)
        await recorder.finish(2.0)

    run(scene())
    clinician, patient = recording(memory).T
    assert np.flatnonzero(clinician)[0] == pytest.approx(0.2 * 24_000, abs=2)
    assert np.flatnonzero(patient)[0] == pytest.approx(0.15 * 24_000, abs=2)
    assert not patient[round(0.66 * 24_000) : round(0.79 * 24_000)].any()


def test_interruption_takes_back_what_nobody_heard(run):
    memory = Memory()

    async def scene():
        recorder = Recorder(memory, "call")
        recorder.patient(tone(3), 1.0)
        recorder.cut_patient(2.5)
        recorder.patient(tone(1), 4.0)
        await recorder.finish(6.0)

    run(scene())
    assert when_loud(recording(memory)[:, 1]) == [(1.0, 2.5), (4.0, 5.0)]


def test_audio_that_is_far_too_late_does_not_shift_the_rest(run):
    memory = Memory()

    async def scene():
        recorder = Recorder(memory, "call")
        await recorder.save(20.0)  # everything before second 15 is fixed now
        recorder.clinician(tone(3), 13.0)  # one second of it can still be used
        recorder.clinician(tone(1), 18.0)
        await recorder.finish(22.0)

    run(scene())
    assert when_loud(recording(memory)[:, 0]) == [(15.0, 16.0), (18.0, 19.0)]


def test_crash_loses_only_the_last_seconds(run):
    memory = Memory()

    async def scene():
        recorder = Recorder(memory, "call")
        for second in range(60):
            recorder.clinician(tone(0.5), second)
            if second % 5 == 0:
                await recorder.save(second)
        # The server crashes here: finish() is never called.
        return await join_pieces(memory, "call")

    assert run(scene()) == 50.0
    assert len(when_loud(recording(memory)[:, 0])) == 50


def test_pieces_stay_if_the_file_cannot_be_written(run, monkeypatch):
    memory = Memory()

    async def scene():
        recorder = Recorder(memory, "call")
        recorder.clinician(tone(1), 0.0)
        monkeypatch.setattr(soundfile, "info", lambda file: type("Info", (), {"frames": 1}))
        with pytest.raises(OSError, match="incomplete"):
            await recorder.finish(2.0)

    run(scene())
    assert list(memory.files) == ["call/pieces/00001.pcm"]
