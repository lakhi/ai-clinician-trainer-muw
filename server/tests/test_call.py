"""How a call behaves: who speaks when, what a "mhm" does, breaks, the time limit and the safety filter."""

import asyncio
import io

import pytest
import soundfile
from conftest import FakeBrowser, Memory, microphone, when_loud

from call import Call, Rules
from fake_voice import FakeVoice
from recorder import Recorder
from voice import Blocked, Failed, SpeechEnded, SpeechStarted


def scene(run, voice_options=None, rules=None, act=None):
    """Runs a call and returns it with everything around it. `act(call, browser, voice)` plays the clinician."""
    memory = Memory()

    async def play():
        voice, browser, recorder = FakeVoice(**(voice_options or {})), FakeBrowser(), Recorder(memory, "call")
        call = Call("call", voice, recorder, rules)
        call.attach(browser)
        running = asyncio.create_task(call.run())
        await act(call, browser, voice)
        call.end("complete")
        await running
        await recorder.finish(call.length)
        samples, _ = soundfile.read(io.BytesIO(memory.files["call/recording.flac"]), dtype="int16")
        return call, browser, voice, when_loud(samples[:, 0]), when_loud(samples[:, 1])

    return run(play())


def test_patient_speaks_first_and_then_answers(run):
    async def act(call, browser, voice):
        await microphone(call, 8, (2, 4))

    _, browser, voice, clinician, patient = scene(run, act=act)
    assert clinician == [(2.0, 4.0)]
    assert patient[0] == pytest.approx((0.15, 0.55), abs=0.06)  # "Hallo"
    assert patient[1] == (4.6, 6.7)  # half a second until the voice model is sure, then the short delay in the browser
    assert voice.answers == 1
    assert browser.played == pytest.approx(2.4)


def test_mhm_does_not_stop_her(run):
    async def act(call, browser, voice):
        await microphone(call, 9, (2, 4), (5.5, 5.8))

    _, browser, voice, _, patient = scene(run, {"answer_s": 3.0}, act=act)
    assert voice.stops == 0
    assert voice.answers == 1  # and it gets no answer of its own
    assert patient[1] == (4.6, 7.7)
    assert "mhm" in browser.kinds()


def test_real_interruption_stops_her(run):
    async def act(call, browser, voice):
        await microphone(call, 12, (2, 4), (5.5, 7.5))

    _, browser, voice, _, patient = scene(run, {"answer_s": 3.0}, act=act)
    assert patient[1] == (4.6, 6.1)  # 0.6 seconds after the clinician began
    assert voice.stops == 1
    assert "stop" in browser.kinds()
    assert patient[2][0] == pytest.approx(8.1, abs=0.1)  # then she answers what was said
    assert voice.answers == 2


def test_short_question_at_the_end_of_her_answer_is_not_a_mhm(run):
    async def act(call, browser, voice):
        await microphone(call, 11, (2, 4), (6.5, 7.0))  # she speaks until 6.7

    _, _, voice, _, patient = scene(run, act=act)
    assert voice.answers == 2
    assert len(patient) == 3


def test_answer_is_dropped_if_the_clinician_goes_on(run):
    async def act(call, browser, voice):
        await microphone(call, 12, (2, 4), (5.0, 7.0))

    _, _, voice, _, patient = scene(run, {"thinks_s": 1.5}, act=act)
    assert voice.stops == 1
    assert len(patient) == 2  # "Hallo" and one answer, to everything together
    assert patient[1][0] > 8.5


def test_stop_that_came_too_early_for_the_voice_model(run):
    async def act(call, browser, voice):
        await microphone(call, 12, (2, 4), (5.0, 7.0))

    _, _, voice, _, patient = scene(run, {"thinks_s": 1.0, "deaf_stops": 1}, act=act)
    assert voice.stops > 1
    assert len(patient) == 2  # the clinician never hears the answer that should not exist
    assert patient[1][0] > 8


def test_she_yields_if_she_starts_over_the_clinician(run):
    async def act(call, browser, voice):
        voice.report(SpeechStarted())  # the voice model thinks the clinician is done although they go on
        asyncio.get_running_loop().call_later(3, voice.report, SpeechEnded())
        asyncio.get_running_loop().call_later(3.01, voice.report, SpeechStarted())
        await microphone(call, 10, (2, 6))

    _, browser, voice, _, patient = scene(run, {"answer_s": 3.0}, act=act)
    assert "interruption" in browser.kinds()
    assert patient[1][1] < 4.0


def test_patience_waits_for_the_second_half(run):
    async def act(call, browser, voice):
        await microphone(call, 12, (2, 4), (5.0, 7.0))

    _, _, voice, _, patient = scene(run, rules=Rules(patience=1.0), act=act)
    assert voice.answers == 1
    assert patient[1][0] == pytest.approx(8.6, abs=0.1)


def test_gpt_live_decides_about_turns_itself(run):
    async def act(call, browser, voice):
        await microphone(call, 12, (2, 4), (5.2, 5.5), (6.0, 7.5))

    _, browser, voice, _, patient = scene(run, {"decides_turns": True, "answer_s": 4.0}, act=act)
    assert voice.stops == 0
    assert patient[1][1] == pytest.approx(6.7, abs=0.2)  # not at the "mhm", but at the real interruption
    assert "stop" not in browser.kinds()


def test_time_limit(run):
    async def act(call, browser, voice):
        while call.status is None:
            await asyncio.sleep(1)
            if call.now() > 24 * 60 and "early" not in seen:
                seen["early"] = list(browser.kinds())

    seen = {}
    call, browser, *_ = scene(run, act=act)
    assert "ending_soon" not in seen["early"]
    assert ("ending_soon", {"seconds_left": 300}) in browser.told
    assert call.status == "complete"
    assert call.length == pytest.approx(30 * 60, abs=1)


def test_short_break_continues_the_call(run):
    async def act(call, browser, voice):
        await microphone(call, 6, (2, 4))
        call.detach(browser)
        await asyncio.sleep(100)
        assert voice.heard_s == pytest.approx(call.now(), abs=0.5)  # she heard silence meanwhile
        call.attach(second := FakeBrowser())
        assert second.told[0][1]["seconds_left"] == pytest.approx(30 * 60 - 106, abs=1)
        await microphone(call, 6, (2, 4))

    call, _, voice, clinician, _ = scene(run, act=act)
    assert call.status == "complete"
    assert clinician == [(2.0, 4.0), (108.0, 110.0)]  # one recording, the second part in the right place
    assert voice.answers == 2


def test_long_break_ends_the_call(run):
    async def act(call, browser, voice):
        await microphone(call, 5, (2, 4))
        call.detach(browser)
        await asyncio.sleep(125)

    call, *_ = scene(run, act=act)
    assert call.status == "stopped"
    assert call.length == pytest.approx(125, abs=1)


def test_late_answer_of_an_old_browser_does_not_end_the_new_one(run):
    async def act(call, browser, voice):
        call.attach(FakeBrowser())
        call.detach(browser)
        await asyncio.sleep(200)

    call, *_ = scene(run, act=act)
    assert call.status == "complete"


def test_filter_blocks_one_answer(run):
    async def act(call, browser, voice):
        voice.report(Blocked(ends_call=False))
        await microphone(call, 6, (2, 4))

    call, browser, voice, *_ = scene(run, act=act)
    assert "blocked" in browser.kinds()
    assert call.blocked_answers == 1
    assert (call.status, voice.answers) == ("complete", 1)  # the call goes on


@pytest.mark.parametrize(("event", "status"), [(Blocked(ends_call=True), "blocked"), (Failed("gone"), "stopped")])
def test_voice_model_ends_the_call(run, event, status):
    async def act(call, browser, voice):
        await microphone(call, 5, (2, 4))
        voice.report(event)
        await asyncio.sleep(5)

    call, _, _, clinician, _ = scene(run, act=act)
    assert call.status == status
    assert clinician == [(2.0, 4.0)]  # what was said is kept
