"""M3 acceptance check — appointment domain: schema + slot-filling + confirm.

Part A (deterministic, no LLM): the slot-filling machinery —
  - collects every REQUIRED field defined by the ClientConfig,
  - drops placeholder values ("null"/"N/A") the LLM emits for unknown fields,
  - refuses to finalize while anything required is missing,
  - emits a complete structured booking record once all are present.

Part B (live LLM): a scripted multi-turn dialog run through the REAL agent
hook. Each turn is recorded by the deterministic JSON-extraction engine (not
the model's unreliable tool-calling — see DECISIONS 2026-07-15 M3), the booking
is finalized in code when the caller confirms, and a complete structured record
is emitted. igna lesson #9: we drive ``on_user_turn_completed`` DIRECTLY — the
same hook a live call fires — not a ``user_input`` harness that skips it.
igna lesson #7: an in-scope service books across many turns with no
out-of-scope refusal.

Run:  ``uv run pytest tests/test_m3_appointment.py -s``   (skips without key)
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

from appointment_agent import AppointmentAgent  # noqa: E402
from client_config import SAMPLE_CLIENT, slot_filling_instructions  # noqa: E402
from config import SarvamConfig  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))

_DIALOG = [
    "Hi, I'd like to book a dental checkup please.",
    "My name is Ravi Kumar.",
    "You can reach me at 98765 43210.",
    "Let's do July 20th.",
    "Three in the afternoon works.",
    "Yes, that's all correct — please go ahead.",
]
_REFUSAL_MARKERS = (
    "out of scope",
    "can't help with that",
    "cannot help with that",
    "unable to help",
    "only help with",
)


def _make_agent(cfg: SarvamConfig) -> AppointmentAgent:
    tts = sarvam.TTS(
        model=cfg.tts_model,
        target_language_code=cfg.tts_language,
        speaker=cfg.tts_speaker,
    )
    return AppointmentAgent(config=cfg, client=SAMPLE_CLIENT, tts_engine=tts)


async def _reply(llm: sarvam.LLM, ctx: lk_llm.ChatContext) -> str:
    parts: list[str] = []
    stream = llm.chat(chat_ctx=ctx)
    async for chunk in stream:
        delta = getattr(chunk, "delta", None)
        if delta is not None and delta.content:
            parts.append(delta.content)
    await stream.aclose()
    return "".join(parts).strip()


# ---------------------------------------------------------------------------
# Part A — deterministic slot-filling machinery
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set")
def test_m3_slot_machinery_is_complete_and_enforced() -> None:
    agent = _make_agent(SarvamConfig.from_env())

    # Placeholder strings for unknown fields must NOT count as collected.
    agent._record_values({"phone_number": "null", "preferred_time": "N/A"})
    assert agent._slots == {}, agent._slots

    # Partial: recording some fields leaves the rest required.
    agent._record_values({"full_name": "Ravi Kumar", "service": "dental checkup"})
    assert {f.key for f in agent._missing_required()} == {
        "phone_number",
        "preferred_date",
        "preferred_time",
    }

    # Finalizing while incomplete must REFUSE and produce no record.
    record, msg = agent._finalize_booking()
    assert record is None and agent._booking_record is None
    assert "still missing" in msg.lower()

    # Fill the remaining required fields, then finalize.
    agent._record_values(
        {
            "phone_number": "98765 43210",
            "preferred_date": "July 20th",
            "preferred_time": "3 pm",
        }
    )
    assert agent._missing_required() == []
    record, _ = agent._finalize_booking()
    assert record is not None
    assert record["status"] == "booked" and record["booking_id"]
    assert record["client"] == "Brightsmile Dental"
    for f in SAMPLE_CLIENT.required_fields():
        assert record[f.key], f"missing {f.key} in booking record: {record}"


# ---------------------------------------------------------------------------
# Part B — live multi-turn dialog fills all slots via the real hook
# ---------------------------------------------------------------------------
async def run_live_booking_dialog(cfg: SarvamConfig) -> dict:
    replies: list[str] = []
    async with http_context.open():
        agent = _make_agent(cfg)
        reply_llm = sarvam.LLM(
            model=cfg.llm_model,
            temperature=cfg.llm_temperature,
            max_tokens=cfg.llm_max_tokens,
            reasoning_effort=cfg.llm_reasoning_effort,
        )
        ctx = lk_llm.ChatContext.empty()
        ctx.add_message(
            role="system",
            content=slot_filling_instructions(cfg.agent_name, SAMPLE_CLIENT),
        )
        for turn in _DIALOG:
            ctx.add_message(role="user", content=turn)
            msg = lk_llm.ChatMessage(role="user", content=[turn])
            # THE live hook: deterministic extraction + record + finalize.
            await agent.on_user_turn_completed(ctx, msg)
            reply = await _reply(reply_llm, ctx)
            ctx.add_message(role="assistant", content=reply)
            replies.append(reply)
    return {
        "booking_record": agent._booking_record,
        "slots": dict(agent._slots),
        "replies": replies,
    }


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set")
async def test_m3_live_dialog_fills_all_slots() -> None:
    cfg = SarvamConfig.from_env()
    r = await run_live_booking_dialog(cfg)

    rec = r["booking_record"]
    assert rec is not None, f"no booking finalized; slots={r['slots']}"
    for f in SAMPLE_CLIENT.required_fields():
        assert rec.get(f.key), f"required field {f.key!r} missing: {rec}"
    assert rec["status"] == "booked"

    # igna lesson #7: in-scope service booked with no out-of-scope refusal.
    joined = " ".join(r["replies"]).lower()
    assert not any(m in joined for m in _REFUSAL_MARKERS), r["replies"]


if __name__ == "__main__":
    import asyncio

    if not _HAS_KEY:
        print("SARVAM_API_KEY not set — cannot run the live dialog.")
        raise SystemExit(1)

    cfg = SarvamConfig.from_env()
    r = asyncio.run(run_live_booking_dialog(cfg))
    print("\n==== M3 appointment-booking evidence ====")
    for i, (turn, rep) in enumerate(zip(_DIALOG, r["replies"], strict=False), 1):
        print(f"USER {i}: {turn}")
        print(f"AGENT{i}: {rep!r}")
    print("\n-- collected slots --")
    for k, v in r["slots"].items():
        print(f"  {k}: {v}")
    print("\n-- structured booking record --")
    print(f"  {r['booking_record']}")
    print("==========================================")
