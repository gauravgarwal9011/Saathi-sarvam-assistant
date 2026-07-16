"""M9 acceptance check — LangSmith observability, one trace per turn.

Part A (pure): the enable predicate + no-op-when-disabled contract.
Part B (agent): with tracing enabled, an agent turn opens exactly one root
`turn` span (spied — deterministic, no cloud dependency).
Part C (cloud): a turn span with a nested `extract` child, built with the SAME
observability helpers the agent uses, actually LANDS in LangSmith — verified by
reading the runs back by id (nested child → parent).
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

import appointment_agent  # noqa: E402
import observability  # noqa: E402
from appointment_agent import AppointmentAgent  # noqa: E402
from client_config import SAMPLE_CLIENT  # noqa: E402
from config import SarvamConfig  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))
_HAS_LS = bool(os.environ.get("LANGSMITH_API_KEY"))


# ---------------------------------------------------------------------------
# Part A — enable predicate + no-op contract
# ---------------------------------------------------------------------------
def test_m9_enable_predicate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGSMITH_API_KEY", "x")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    assert observability.tracing_enabled() is True
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    assert observability.tracing_enabled() is False
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    assert observability.tracing_enabled() is False


def test_m9_span_is_noop_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    with observability.turn_trace({"user_text": "hi"}) as rt:
        assert rt is None  # disabled → no span object, no crash
    observability.set_outputs(None, {"x": 1})  # tolerates a None handle


# ---------------------------------------------------------------------------
# Part B — an agent turn opens exactly one root `turn` span (spied)
# ---------------------------------------------------------------------------
def _agent() -> AppointmentAgent:
    tts = sarvam.TTS(
        model="bulbul:v3", target_language_code="en-IN", speaker="priya"
    )
    return AppointmentAgent(
        config=SarvamConfig.from_env(), client=SAMPLE_CLIENT, tts_engine=tts
    )


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
async def test_m9_agent_turn_opens_one_turn_span(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _agent()

    async def stub_extract(_t: str) -> dict:
        return {"route": "info"}

    agent._extract = stub_extract  # type: ignore[assignment]

    calls: list[dict] = []
    real = observability.turn_trace

    def spy(inputs: dict):
        calls.append(inputs)
        return real(inputs)

    monkeypatch.setattr(appointment_agent, "turn_trace", spy)

    ctx = lk_llm.ChatContext.empty()
    ctx.add_message(role="user", content="what services do you offer?")
    await agent.on_user_turn_completed(
        ctx, lk_llm.ChatMessage(role="user", content=["what services do you offer?"])
    )
    assert len(calls) == 1  # exactly one trace opened for the turn
    assert "user_text" in calls[0]


# ---------------------------------------------------------------------------
# Part C — a nested turn→extract trace actually lands in LangSmith
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not _HAS_LS, reason="LANGSMITH_API_KEY not set")
def test_m9_trace_lands_in_langsmith(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    from langsmith import Client

    root_id = child_id = None
    with observability.turn_trace({"user_text": "book a dental checkup"}) as rt:
        assert rt is not None
        root_id = str(rt.id)
        with observability.child_trace(
            "extract", "llm", {"text": "book a dental checkup"}
        ) as child:
            child_id = str(child.id)
            observability.set_outputs(child, {"raw": {"route": "booking"}})
        observability.set_outputs(rt, {"route": "booking", "call_state": "collecting"})

    client = Client()
    client.flush()

    # LangSmith ingestion is eventually consistent — poll read_run by id.
    root = _poll_run(client, root_id)
    assert root is not None, "root turn run never appeared in LangSmith"
    assert root.run_type == "chain" and root.name == "turn"
    child = _poll_run(client, child_id)
    assert child is not None and child.name == "extract"
    assert str(child.parent_run_id) == root_id  # nested under the turn


def _poll_run(client, run_id: str, timeout_s: float = 25.0):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            return client.read_run(run_id)
        except Exception:
            time.sleep(2)
    return None
