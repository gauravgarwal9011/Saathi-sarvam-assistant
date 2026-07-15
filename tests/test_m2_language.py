"""M2 acceptance check — language detection + adaptation + language memory.

Proves, against the live Sarvam API:
  1. Saarika (language="unknown") DETECTS an Indic language from real audio.
  2. The agent PINS it and injects a single change-driven reply-language hint
     and retargets Bulbul (igna lesson #5 — not a per-turn injection).
  3. Turn in Hindi -> reply in Hindi.
  4. A later AMBIGUOUS turn (Saarika reports nothing new) still replies in
     Hindi because the pin persists (language memory) — no second hint fires.

igna lesson #9: a harness that injects `user_input` into an AgentSession
bypasses `on_user_turn_completed`, so the language hook would never run. We
therefore drive the hook DIRECTLY (as the lesson prescribes) on a shared,
growing ChatContext — the same object a real turn mutates.

Run:  ``uv run pytest tests/test_m2_language.py -s``   (skips without key)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env.local")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from livekit import rtc  # noqa: E402
from livekit.agents import llm as lk_llm  # noqa: E402
from livekit.agents.utils import http_context  # noqa: E402
from livekit.plugins import sarvam  # noqa: E402

from appointment_agent import AppointmentAgent  # noqa: E402
from client_config import SAMPLE_CLIENT  # noqa: E402
from config import SarvamConfig  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))
_HINDI_TURN1 = "मुझे अगले सोमवार को डॉक्टर से अपॉइंटमेंट बुक करना है।"
# Ambiguous 2nd turn: a bare time, language-undetectable by design.
_AMBIGUOUS_TURN2 = "11"


def _has_devanagari(text: str) -> bool:
    return any("ऀ" <= ch <= "ॿ" for ch in text)


async def _llm_reply(llm: sarvam.LLM, ctx: lk_llm.ChatContext) -> str:
    parts: list[str] = []
    stream = llm.chat(chat_ctx=ctx)
    async for chunk in stream:
        delta = getattr(chunk, "delta", None)
        if delta is not None and delta.content:
            parts.append(delta.content)
    await stream.aclose()
    return "".join(parts).strip()


async def run_language_memory_dialog(cfg: SarvamConfig) -> dict:
    """Two-turn Hindi dialog exercising detection + pin persistence."""
    r: dict = {}
    async with http_context.open():
        tts = sarvam.TTS(
            model=cfg.tts_model,
            target_language_code=cfg.tts_language,
            speaker=cfg.tts_speaker,
        )
        llm = sarvam.LLM(
            model=cfg.llm_model,
            temperature=cfg.llm_temperature,
            max_tokens=cfg.llm_max_tokens,
            reasoning_effort=cfg.llm_reasoning_effort,
        )
        agent = AppointmentAgent(config=cfg, client=SAMPLE_CLIENT, tts_engine=tts)

        # --- (1) real detection: synthesize Hindi, transcribe with unknown ---
        frames: list[rtc.AudioFrame] = []
        async for ev in tts.synthesize(_HINDI_TURN1):
            frames.append(ev.frame)
        audio = rtc.combine_audio_frames(frames)
        stt = sarvam.STT(model=cfg.stt_model, language=cfg.stt_language)
        det = await stt.recognize(audio)
        await stt.aclose()
        detected = det.alternatives[0].language if det.alternatives else None
        r["detected_language"] = detected

        ctx = lk_llm.ChatContext.empty()
        ctx.add_message(role="system", content=cfg.system_prompt())

        def _hint_count() -> int:
            return sum(
                1
                for m in ctx.items
                if getattr(m, "role", None) == "system"
                and "Respond ONLY" in (m.text_content or "")
            )

        # --- Turn 1 (Hindi): stt_node would set _detected_language ---
        agent._detected_language = detected  # what stt_node captures
        msg1 = lk_llm.ChatMessage(role="user", content=[det.alternatives[0].text])
        ctx.add_message(role="user", content=det.alternatives[0].text)
        await agent.on_user_turn_completed(ctx, msg1)
        r["pin_after_turn1"] = agent._pinned_language
        r["hints_after_turn1"] = _hint_count()
        r["tts_lang_after_turn1"] = tts._opts.target_language_code
        reply1 = await _llm_reply(llm, ctx)
        ctx.add_message(role="assistant", content=reply1)
        r["reply1"] = reply1

        # --- Turn 2 (ambiguous): Saarika reports nothing supported/new, so
        #     _detected_language is unchanged -> pin must persist (memory) ---
        msg2 = lk_llm.ChatMessage(role="user", content=[_AMBIGUOUS_TURN2])
        ctx.add_message(role="user", content=_AMBIGUOUS_TURN2)
        await agent.on_user_turn_completed(ctx, msg2)
        r["pin_after_turn2"] = agent._pinned_language
        r["hints_after_turn2"] = _hint_count()
        reply2 = await _llm_reply(llm, ctx)
        r["reply2"] = reply2

        await tts.aclose()
    return r


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set")
async def test_m2_language_detection_and_memory() -> None:
    cfg = SarvamConfig.from_env()
    r = await run_language_memory_dialog(cfg)

    # (1) Saarika auto-detected Hindi.
    assert r["detected_language"] == "hi-IN", r
    # (2) pin set to Hindi; exactly ONE hint injected; Bulbul retargeted.
    assert r["pin_after_turn1"] == "hi-IN", r
    assert r["hints_after_turn1"] == 1, r
    assert r["tts_lang_after_turn1"] == "hi-IN", r
    # (3) reply to the Hindi turn is in Hindi.
    assert _has_devanagari(r["reply1"]), r
    # (4) ambiguous 2nd turn: pin PERSISTS, NO second hint, reply STILL Hindi.
    assert r["pin_after_turn2"] == "hi-IN", r
    assert r["hints_after_turn2"] == 1, r  # change-driven: not re-injected
    assert _has_devanagari(r["reply2"]), r


if __name__ == "__main__":
    import asyncio

    if not _HAS_KEY:
        print("SARVAM_API_KEY not set — cannot run the live dialog.")
        raise SystemExit(1)

    cfg = SarvamConfig.from_env()
    r = asyncio.run(run_language_memory_dialog(cfg))
    print("\n==== M2 language-memory evidence ====")
    print(f"Saarika detected (unknown->) : {r['detected_language']!r}")
    print(f"pin after turn 1             : {r['pin_after_turn1']!r}  "
          f"(hints={r['hints_after_turn1']}, tts={r['tts_lang_after_turn1']!r})")
    print(f"TURN 1 reply (Hindi in)      : {r['reply1']!r}")
    print(f"pin after turn 2 (ambiguous) : {r['pin_after_turn2']!r}  "
          f"(hints={r['hints_after_turn2']})  <- memory persists, no re-hint")
    print(f"TURN 2 reply ('{_AMBIGUOUS_TURN2}' in)     : {r['reply2']!r}")
    print("=====================================")
