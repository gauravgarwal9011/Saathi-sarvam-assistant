"""M7 acceptance check — context/memory across turns + repeated-question cache.

Part A (pure): the cache dedupes by normalized key and is size-capped (LRU) —
igna lesson #8 (store the processed value, cap the store).

Part B (integration, extraction spied — no API): a repeated question in the
same context is served from cache (hit logged, LLM NOT re-called), and the
booking context/memory (collected slots) is retained across ≥4 turns.
"""

from __future__ import annotations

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
from cache import TurnCache, normalize  # noqa: E402
from client_config import SAMPLE_CLIENT  # noqa: E402
from config import SarvamConfig  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))


# ---------------------------------------------------------------------------
# Part A — cache mechanics (pure)
# ---------------------------------------------------------------------------
def test_m7_cache_dedupe_and_cap() -> None:
    c = TurnCache(max_entries=3)
    # Normalization: casing/whitespace collapse to one key.
    assert normalize("  What  Services? ") == "what services?"
    k1 = c.key("What  services?", "collecting:service")
    k2 = c.key("what services?", "collecting:service")
    assert k1 == k2
    assert c.get(k1) is None  # miss
    c.set(k1, {"route": "info"})
    assert c.get(k2) == {"route": "info"}  # hit (deduped key)
    assert c.hits == 1 and c.misses == 1

    # Cap + LRU eviction.
    for i in range(5):
        c.set(c.key(f"q{i}", "t"), {"n": i})
    assert len(c) == 3  # capped
    # Returned dict is a copy — mutating it must not corrupt the cache.
    c.set("x", {"a": 1})
    got = c.get("x")
    got["a"] = 999
    assert c.get("x") == {"a": 1}


# ---------------------------------------------------------------------------
# Part B — cache hit skips the LLM; context retained across ≥4 turns
# ---------------------------------------------------------------------------
def _agent() -> AppointmentAgent:
    tts = sarvam.TTS(
        model="bulbul:v3", target_language_code="en-IN", speaker="priya"
    )
    return AppointmentAgent(
        config=SarvamConfig.from_env(), client=SAMPLE_CLIENT, tts_engine=tts
    )


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
async def test_m7_repeated_question_cached_and_context_retained() -> None:
    agent = _agent()
    llm_calls = {"n": 0}

    # Isolate ONLY the network step; the real _extract cache wrapper still runs.
    async def slow_extract_llm(_text: str) -> dict:
        llm_calls["n"] += 1
        await _sleep_ms(40)
        return {"route": "info"}

    agent._extract_llm = slow_extract_llm  # type: ignore[assignment]

    q = "what services do you offer?"
    ctx = lk_llm.ChatContext.empty()

    async def turn(text: str) -> None:
        ctx.add_message(role="user", content=text)
        await agent.on_user_turn_completed(
            ctx, lk_llm.ChatMessage(role="user", content=[text])
        )

    t0 = time.monotonic()
    await turn(q)
    first_ms = (time.monotonic() - t0) * 1000
    assert llm_calls["n"] == 1 and agent._cache.misses == 1

    t1 = time.monotonic()
    await turn(q)  # same question, same context → cache hit
    second_ms = (time.monotonic() - t1) * 1000
    assert llm_calls["n"] == 1, "repeated question re-called the LLM"
    assert agent._cache.hits == 1
    assert second_ms < first_ms  # served faster from cache

    # Context/memory retained across ≥4 turns: fill slots over several turns,
    # then confirm all earlier values are still present at turn 5.
    agent2 = _agent()
    scripted = [
        {"service": "teeth whitening"},
        {"full_name": "Asha Rao"},
        {"phone_number": "90000 22222"},
        {"preferred_date": "Aug 5th"},
    ]
    calls = {"n": 0}

    async def fake_extract(_t: str) -> dict:
        d = scripted[calls["n"]]
        calls["n"] += 1
        return dict(d)

    agent2._extract = fake_extract  # type: ignore[assignment]
    ctx2 = lk_llm.ChatContext.empty()
    for text in ["whitening", "Asha Rao", "90000 22222", "Aug 5th"]:
        ctx2.add_message(role="user", content=text)
        await agent2.on_user_turn_completed(
            ctx2, lk_llm.ChatMessage(role="user", content=[text])
        )
    # After 4 turns, every earlier slot is still remembered.
    assert agent2._slots == {
        "service": "teeth whitening",
        "full_name": "Asha Rao",
        "phone_number": "90000 22222",
        "preferred_date": "Aug 5th",
    }


async def _sleep_ms(ms: float) -> None:
    import asyncio

    await asyncio.sleep(ms / 1000)
