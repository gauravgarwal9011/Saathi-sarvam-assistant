"""M4 acceptance check — call state machine + coordinating flags.

Part A (pure, no key/network): the state machine drives the legal path
GREETING→COLLECTING→CONFIRMING→BOOKED→ENDING, and every illegal jump is
rejected.

Part B (agent integration, no API calls): with slot extraction stubbed, the
booking engine advances the call state exactly as the caller progresses —
GREETING→COLLECTING→CONFIRMING→BOOKED — and the coordinating flags behave.
Driving ``on_user_turn_completed`` directly is the igna lesson #9 pattern.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env.local")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from livekit.agents import llm as lk_llm  # noqa: E402
from livekit.plugins import sarvam  # noqa: E402

from appointment_agent import AppointmentAgent  # noqa: E402
from call_state import CallState, CallStateMachine, IllegalTransitionError  # noqa: E402
from client_config import SAMPLE_CLIENT  # noqa: E402
from config import SarvamConfig  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))


# ---------------------------------------------------------------------------
# Part A — pure state machine (always runs)
# ---------------------------------------------------------------------------
def test_m4_legal_path_and_history() -> None:
    sm = CallStateMachine()
    assert sm.state is CallState.GREETING
    for to in (
        CallState.COLLECTING,
        CallState.CONFIRMING,
        CallState.BOOKED,
        CallState.ENDING,
    ):
        assert sm.transition(to) is to
    assert sm.history == [
        CallState.GREETING,
        CallState.COLLECTING,
        CallState.CONFIRMING,
        CallState.BOOKED,
        CallState.ENDING,
    ]


def test_m4_confirming_can_reopen_and_selfloop() -> None:
    sm = CallStateMachine()
    sm.transition(CallState.COLLECTING)
    sm.transition(CallState.CONFIRMING)
    assert sm.transition(CallState.CONFIRMING) is CallState.CONFIRMING  # re-read
    assert sm.transition(CallState.COLLECTING) is CallState.COLLECTING  # reopened


@pytest.mark.parametrize(
    "start,bad",
    [
        (CallState.GREETING, CallState.CONFIRMING),  # nothing collected yet
        (CallState.GREETING, CallState.BOOKED),  # can't book from greeting
        (CallState.COLLECTING, CallState.BOOKED),  # must confirm first
        (CallState.BOOKED, CallState.COLLECTING),  # can't reopen a booking
        (CallState.BOOKED, CallState.CONFIRMING),
        (CallState.BOOKED, CallState.GREETING),
    ],
)
def test_m4_illegal_transitions_rejected(
    start: CallState, bad: CallState
) -> None:
    sm = CallStateMachine(initial=start)
    assert sm.can(bad) is False
    with pytest.raises(IllegalTransitionError):
        sm.transition(bad)
    assert sm.state is start  # unchanged
    assert sm.try_transition(bad) is False  # hot-path variant: no-op, no raise


# ---------------------------------------------------------------------------
# Part B — booking engine drives the state (extraction stubbed, no API calls)
# ---------------------------------------------------------------------------
def _agent() -> AppointmentAgent:
    tts = sarvam.TTS(
        model="bulbul:v3", target_language_code="en-IN", speaker="priya"
    )
    return AppointmentAgent(
        config=SarvamConfig.from_env(), client=SAMPLE_CLIENT, tts_engine=tts
    )


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
async def test_m4_booking_engine_drives_state() -> None:
    agent = _agent()

    # Scripted extractions per turn — no LLM/network involved.
    scripted: list[dict] = [
        {"service": "dental checkup"},
        {"full_name": "Ravi Kumar"},
        {"phone_number": "98765 43210"},
        {"preferred_date": "July 20th"},
        {"preferred_time": "3 pm"},
        {"user_confirmed": True},
    ]
    calls = {"n": 0}

    async def fake_extract(_user_text: str) -> dict:
        d = scripted[calls["n"]]
        calls["n"] += 1
        return dict(d)

    agent._extract = fake_extract  # type: ignore[assignment]

    assert agent.call_state is CallState.GREETING
    seen: list[CallState] = []
    ctx = lk_llm.ChatContext.empty()
    for text in ["book a dental checkup", "Ravi Kumar", "98765 43210",
                 "July 20th", "3 pm", "yes that's right"]:
        ctx.add_message(role="user", content=text)
        msg = lk_llm.ChatMessage(role="user", content=[text])
        await agent.on_user_turn_completed(ctx, msg)
        seen.append(agent.call_state)
        # Each processed turn ran a deterministic booking step.
        assert agent._tool_invoked_this_turn is True

    # COLLECTING while gathering, CONFIRMING once full, BOOKED after confirm.
    assert seen[0] is CallState.COLLECTING
    assert CallState.CONFIRMING in seen
    assert seen[-1] is CallState.BOOKED
    assert agent._booking_record is not None
    assert agent._booking_record["status"] == "booked"


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
def test_m4_flag_defaults_documented() -> None:
    agent = _agent()
    # The coordinating flags exist with safe defaults (documented in-code).
    assert agent._tts_playing is False
    assert agent._is_system_message is False
    assert agent.call_ending is False
    assert agent._tool_invoked_this_turn is False
    assert agent._expect_silent_turn is False
    assert isinstance(agent.last_activity, float)
