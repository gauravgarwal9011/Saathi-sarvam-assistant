"""M10 acceptance check — per-stage latency metrics.

Part A (pure): TurnMetrics times stages + LatencyStats computes p50/p95.
Part B (integration): ≥10 agent turns record per-stage samples (guard/lang/
route + total), proving the per-stage timing is captured every turn.

The sub-500 ms p50 TARGET is a measured, environment-dependent number recorded
in PROGRESS.md via scripts/measure_latency.py (not asserted here — from this
WSL→Sarvam-cloud dev box it is network-bound; see PROGRESS/DECISIONS).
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
from client_config import SAMPLE_CLIENT  # noqa: E402
from config import SarvamConfig  # noqa: E402
from metrics import LatencyStats, TurnMetrics  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))


def test_m10_turn_metrics_and_stats() -> None:
    m = TurnMetrics()
    with m.stage("guard"):
        pass
    m.add("route", 100.0)
    m.add("lang", 50.0)
    assert m.total_ms() == pytest.approx(150.0 + m.stages["guard"], abs=1)

    stats = LatencyStats()
    for ms in (100, 200, 300, 400, 500):
        mm = TurnMetrics()
        mm.add("route", float(ms))
        stats.record(mm)
    assert stats.p50("route") == 300
    assert stats.p95("route") == 500
    assert stats.summary()["total"]["n"] == 5


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set (agent ctor)")
async def test_m10_per_stage_timings_logged_each_turn() -> None:
    tts = sarvam.TTS(
        model="bulbul:v3", target_language_code="en-IN", speaker="priya"
    )
    agent = AppointmentAgent(
        config=SarvamConfig.from_env(), client=SAMPLE_CLIENT, tts_engine=tts
    )

    async def fast_extract(_t: str) -> dict:
        return {"route": "info"}

    agent._extract = fast_extract  # type: ignore[assignment]

    ctx = lk_llm.ChatContext.empty()
    for i in range(10):
        text = f"what services do you offer {i}?"
        ctx.add_message(role="user", content=text)
        await agent.on_user_turn_completed(
            ctx, lk_llm.ChatMessage(role="user", content=[text])
        )

    summary = agent._latency.summary()
    assert summary["total"]["n"] == 10  # every turn measured
    for stage in ("guard", "lang", "route"):
        assert stage in summary, summary
        assert summary[stage]["p50"] >= 0
