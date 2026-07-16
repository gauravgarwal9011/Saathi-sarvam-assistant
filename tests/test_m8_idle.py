"""M8 acceptance check — 25 s inactivity → warning → cutoff; activity resets.

Timing is injected (a fake clock advanced by the watcher's own polls), so the
state machine is exercised deterministically without real waits. Uses the real
AppointmentAgent so the cutoff genuinely drives ``begin_ending`` → ENDING and
the M4 flags (`_tts_playing`, `last_activity`) gate exactly as in production.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import pytest
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env.local")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from livekit.agents import llm as lk_llm  # noqa: E402
from livekit.plugins import sarvam  # noqa: E402

from appointment_agent import AppointmentAgent  # noqa: E402
from call_state import CallState  # noqa: E402
from client_config import SAMPLE_CLIENT  # noqa: E402
from config import SarvamConfig  # noqa: E402
from idle import IdleWatcher  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))


class _StopLoopError(Exception):
    pass


class FakeClock:
    """Deterministic clock; each injected sleep advances time by `s`."""

    def __init__(self, max_ticks: int = 50) -> None:
        self.t = 0.0
        self.ticks = 0
        self.max_ticks = max_ticks

    def now(self) -> float:
        return self.t

    async def sleep(self, s: float) -> None:
        self.ticks += 1
        if self.ticks > self.max_ticks:
            raise _StopLoopError
        self.t += s
        await asyncio.sleep(0)


def _agent() -> AppointmentAgent:
    tts = sarvam.TTS(
        model="bulbul:v3", target_language_code="en-IN", speaker="priya"
    )
    return AppointmentAgent(
        config=SarvamConfig.from_env(), client=SAMPLE_CLIENT, tts_engine=tts
    )


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
async def test_m8_warns_then_cuts_off() -> None:
    agent = _agent()
    clock = FakeClock()
    agent.last_activity = clock.now()  # 0.0, in clock units
    said: list[str] = []
    disconnects = {"n": 0}

    async def say(t: str) -> None:
        said.append(t)

    async def disconnect() -> None:
        disconnects["n"] += 1

    w = IdleWatcher(
        agent,
        warning_s=15,
        timeout_s=25,
        say=say,
        disconnect=disconnect,
        poll_s=5,
        sleep=clock.sleep,
        now=clock.now,
    )
    await w.run()  # returns when cutoff fires

    # Warning first (~15s), then goodbye + hang-up (~25s), and state ENDING.
    assert said == [
        agent.config.idle_warning_message,
        agent.config.idle_goodbye_message,
    ]
    assert disconnects["n"] == 1
    assert agent.call_ending is True
    assert agent.call_state is CallState.ENDING


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
async def test_m8_no_cutoff_while_agent_speaking() -> None:
    agent = _agent()
    clock = FakeClock(max_ticks=20)
    agent.last_activity = clock.now()
    agent._tts_playing = True  # agent is mid-utterance the whole time
    said: list[str] = []
    disconnects = {"n": 0}

    async def say(t: str) -> None:
        said.append(t)

    async def disconnect() -> None:
        disconnects["n"] += 1

    w = IdleWatcher(
        agent, warning_s=15, timeout_s=25, say=say, disconnect=disconnect,
        poll_s=5, sleep=clock.sleep, now=clock.now,
    )
    with pytest.raises(_StopLoopError):
        await w.run()  # never cuts off → runs until the fake clock stops it

    assert said == [] and disconnects["n"] == 0  # silence-while-speaking ignored
    assert agent.call_state is CallState.GREETING


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
async def test_m8_caller_turn_resets_idle() -> None:
    agent = _agent()
    agent._extract = _noop_extract  # type: ignore[assignment]
    agent.idle_warned = True
    agent.last_activity = time.monotonic() - 100  # stale

    ctx = lk_llm.ChatContext.empty()
    ctx.add_message(role="user", content="hello")
    await agent.on_user_turn_completed(
        ctx, lk_llm.ChatMessage(role="user", content=["hello"])
    )

    # A caller turn clears the pending warning and refreshes the idle clock.
    assert agent.idle_warned is False
    assert time.monotonic() - agent.last_activity < 5


async def _noop_extract(_t: str) -> dict:
    return {}
