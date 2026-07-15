"""M5 acceptance check — tools & routing with a defined scope + deflection.

Part A (pure, deterministic): the route DECISION (`_decide_route`) — including
the safeguard that any turn providing a booking field, or confirming while
CONFIRMING, is always in-scope BOOKING and can never be deflected (igna lesson
#7: in-scope requests must not be refused; no misfire).

Part B (live): classification accuracy — out-of-scope utterances (incl. Hindi)
route to OUT_OF_SCOPE; in-scope turns never do.

Part C (live, multi-turn): an out-of-scope interjection MID-booking is
deflected without touching slots or state, and the booking still completes —
i.e. no contamination across turns (igna lesson #7).

Driving ``on_user_turn_completed`` directly is the igna lesson #9 pattern.
Run:  ``uv run pytest tests/test_m5_routing.py -s``   (skips without key)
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
from livekit.agents.utils import http_context  # noqa: E402
from livekit.plugins import sarvam  # noqa: E402

from appointment_agent import AppointmentAgent, Route  # noqa: E402
from call_state import CallState  # noqa: E402
from client_config import SAMPLE_CLIENT  # noqa: E402
from config import SarvamConfig  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))


def _agent() -> AppointmentAgent:
    tts = sarvam.TTS(
        model="bulbul:v3", target_language_code="en-IN", speaker="priya"
    )
    return AppointmentAgent(
        config=SarvamConfig.from_env(), client=SAMPLE_CLIENT, tts_engine=tts
    )


# ---------------------------------------------------------------------------
# Part A — the route decision is deterministic and safe (no API calls)
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
def test_m5_decide_route_rules() -> None:
    a = _agent()
    cs = CallState
    # A provided field ALWAYS wins → in-scope booking, never deflected.
    assert a._decide_route({"route": "out_of_scope", "service": "teeth whitening"}, cs.COLLECTING) is Route.BOOKING
    assert a._decide_route({"route": "info", "full_name": "Ravi"}, cs.COLLECTING) is Route.BOOKING
    # Confirmation while CONFIRMING is booking.
    assert a._decide_route({"user_confirmed": True}, cs.CONFIRMING) is Route.BOOKING
    # No booking content → honor the classifier label.
    assert a._decide_route({"route": "out_of_scope"}, cs.COLLECTING) is Route.OUT_OF_SCOPE
    assert a._decide_route({"route": "info"}, cs.COLLECTING) is Route.INFO
    assert a._decide_route({"route": "booking"}, cs.COLLECTING) is Route.BOOKING
    # Missing/garbage label defaults to booking (never wrongly deflect).
    assert a._decide_route({}, cs.COLLECTING) is Route.BOOKING
    # A bare confirmation outside CONFIRMING isn't treated as confirm.
    assert a._decide_route({"route": "out_of_scope", "user_confirmed": True}, cs.COLLECTING) is Route.OUT_OF_SCOPE


# ---------------------------------------------------------------------------
# Part B — live classification accuracy
# ---------------------------------------------------------------------------
async def _classify(agent: AppointmentAgent, text: str) -> Route:
    raw = await agent._extract(text)
    return agent._decide_route(raw, agent._sm.state)


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set")
async def test_m5_out_of_scope_detected_and_no_misfire() -> None:
    async with http_context.open():
        agent = _agent()
        agent._sm.transition(CallState.COLLECTING)  # mid-call

        out_of_scope = [
            "what's the weather today?",
            "tell me a joke",
            "who won the cricket match last night?",
            "आज मौसम कैसा है?",  # Hindi: how's the weather today
        ]
        for t in out_of_scope:
            assert await _classify(agent, t) is Route.OUT_OF_SCOPE, t

        # In-scope turns must NEVER be deflected (no misfire).
        in_scope = [
            "I'd like to book a teeth whitening",
            "my name is Ravi Kumar",
            "do you do root canal consultations?",
            "can I book a dental checkup for next week?",
        ]
        for t in in_scope:
            assert await _classify(agent, t) is not Route.OUT_OF_SCOPE, t


# ---------------------------------------------------------------------------
# Part C — out-of-scope mid-booking does not contaminate the booking
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set")
async def test_m5_no_contamination_multi_turn() -> None:
    async with http_context.open():
        agent = _agent()
        ctx = lk_llm.ChatContext.empty()

        async def turn(text: str) -> None:
            ctx.add_message(role="user", content=text)
            await agent.on_user_turn_completed(
                ctx, lk_llm.ChatMessage(role="user", content=[text])
            )

        await turn("I'd like to book a teeth whitening.")
        assert "service" in agent._slots, agent._slots
        state_before = agent._sm.state
        slots_before = dict(agent._slots)

        # Out-of-scope interjection mid-booking.
        await turn("By the way, what's the weather like today?")
        assert agent._sm.state is state_before, "out-of-scope changed the state"
        assert agent._slots == slots_before, "out-of-scope mutated slots"
        assert (agent._last_hint or "").startswith("[OUT OF SCOPE"), agent._last_hint

        # Resume booking — must proceed normally (no contamination).
        await turn("My name is Meera Nair.")
        await turn("My number is 90000 11111.")
        await turn("August 3rd.")
        await turn("Ten in the morning.")
        await turn("Yes, that's correct.")

        rec = agent._booking_record
        assert rec is not None, f"booking not completed; slots={agent._slots}"
        for f in SAMPLE_CLIENT.required_fields():
            assert rec.get(f.key), f"missing {f.key}: {rec}"
        assert agent._sm.state is CallState.BOOKED
