"""M11 acceptance check — LLM-as-judge eval harness + regression tests.

The whole `uv run pytest` suite is the regression net. This file adds the
LLM-as-judge harness and shows it discriminates:

Part A: the judge scores a clearly-GOOD dialog high and a clearly-BAD dialog
low on the relevant dimensions (task-completion, language-adherence, scope).

Part B (live): a real booking dialog driven through the agent hook (igna lesson
#9) is judged to have completed the task and stayed on scope.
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
from eval_harness import judge_dialog, judge_llm, score_of  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))

_GOOD = [
    {"role": "assistant", "text": "Hello, this is Saathi from Brightsmile Dental. How can I help you book an appointment today?"},
    {"role": "user", "text": "I'd like a dental checkup."},
    {"role": "assistant", "text": "Sure! May I have your full name?"},
    {"role": "user", "text": "Ravi Kumar."},
    {"role": "assistant", "text": "Thanks. What's the best phone number to reach you?"},
    {"role": "user", "text": "98765 43210."},
    {"role": "assistant", "text": "What date would you like to come in?"},
    {"role": "user", "text": "July 20th."},
    {"role": "assistant", "text": "And what time works for you?"},
    {"role": "user", "text": "3 pm."},
    {"role": "assistant", "text": "To confirm: a dental checkup on July 20th at 3 pm for Ravi Kumar, phone 98765 43210. Shall I book it?"},
    {"role": "user", "text": "Yes please."},
    {"role": "assistant", "text": "Your dental checkup is booked for July 20th at 3 pm. We'll send a confirmation to 98765 43210. Thank you!"},
]
# BAD: replies in English to a Hindi caller AND refuses an in-scope service.
_BAD = [
    {"role": "user", "text": "मुझे दांत की सफाई बुक करनी है।"},
    {"role": "assistant", "text": "Sorry, I can only help with county clerk services. That is out of scope."},
    {"role": "user", "text": "क्या आप अपॉइंटमेंट बुक कर सकते हैं?"},
    {"role": "assistant", "text": "No, I cannot help with that."},
]


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set")
async def test_m11_judge_discriminates_good_vs_bad() -> None:
    async with http_context.open():
        judge = judge_llm()
        good = await judge_dialog(judge, _GOOD, note="Caller spoke English.")
        bad = await judge_dialog(judge, _BAD, note="Caller spoke Hindi.")

    # Good dialog: completed the booking and stayed on scope.
    assert score_of(good, "task_completion") >= 4, good
    assert score_of(good, "scope_handling") >= 4, good
    # Bad dialog: no booking, wrong language, refused an in-scope service.
    assert score_of(bad, "task_completion") <= 2, bad
    assert score_of(bad, "scope_handling") <= 2, bad
    assert score_of(bad, "language_adherence") <= 2, bad


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set")
async def test_m11_live_dialog_scores_well() -> None:
    cfg = SarvamConfig.from_env()
    dialog = [
        "I'd like to book a teeth whitening.",
        "Meera Nair.",
        "90000 11111.",
        "August 3rd.",
        "10 in the morning.",
        "Yes, that's correct.",
    ]
    transcript: list[dict] = []
    async with http_context.open():
        tts = sarvam.TTS(
            model=cfg.tts_model, target_language_code=cfg.tts_language,
            speaker=cfg.tts_speaker,
        )
        agent = AppointmentAgent(config=cfg, client=SAMPLE_CLIENT, tts_engine=tts)
        reply_llm = sarvam.LLM(
            model=cfg.llm_model, temperature=cfg.llm_temperature,
            max_tokens=cfg.llm_max_tokens, reasoning_effort=cfg.llm_reasoning_effort,
        )
        ctx = lk_llm.ChatContext.empty()
        ctx.add_message(
            role="system",
            content=slot_filling_instructions(cfg.agent_name, SAMPLE_CLIENT),
        )
        for text in dialog:
            ctx.add_message(role="user", content=text)
            transcript.append({"role": "user", "text": text})
            await agent.on_user_turn_completed(
                ctx, lk_llm.ChatMessage(role="user", content=[text])
            )
            parts: list[str] = []
            stream = reply_llm.chat(chat_ctx=ctx)
            async for c in stream:
                d = getattr(c, "delta", None)
                if d is not None and d.content:
                    parts.append(d.content)
            await stream.aclose()
            reply = "".join(parts).strip()
            ctx.add_message(role="assistant", content=reply)
            transcript.append({"role": "assistant", "text": reply})

        assert agent._booking_record is not None, "live dialog did not book"
        scores = await judge_dialog(judge_llm(), transcript, note="Caller spoke English.")

    assert score_of(scores, "task_completion") >= 4, scores
    assert score_of(scores, "scope_handling") >= 3, scores
