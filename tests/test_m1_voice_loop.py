"""M1 acceptance check — minimal Sarvam voice loop through LiveKit.

Exercises all three Sarvam models via their LiveKit plugin APIs in one real
round trip against the live Sarvam API:

    Sarvam LLM (sarvam-30b, the Sarvam-M successor)  -> reply text
    Bulbul     (TTS)                                 -> synthesized audio bytes
    Saarika    (STT)                                 -> transcript of those bytes

This proves the STT/LLM/TTS pipeline is wired correctly end-to-end. It does not
require a LiveKit room — it drives the plugin classes directly, which IS the
LiveKit integration surface (the same classes `agent.py` hands to
`AgentSession`).

Note (igna-voice lesson #9): a harness that injects `user_input` into an
`AgentSession` bypasses the STT path entirely. To actually prove STT works we
synthesize real audio with Bulbul and feed those bytes to Saarika.

Run for evidence:  ``uv run pytest tests/test_m1_voice_loop.py -s``
Skips automatically when ``SARVAM_API_KEY`` is not set.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv

# Load local secrets and make src/ importable when run directly or under pytest.
load_dotenv(Path(__file__).resolve().parent.parent / ".env.local")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from livekit import rtc  # noqa: E402
from livekit.agents import llm as lk_llm  # noqa: E402
from livekit.agents.utils import http_context  # noqa: E402
from livekit.plugins import sarvam  # noqa: E402

from config import SarvamConfig  # noqa: E402

_HAS_KEY = bool(os.environ.get("SARVAM_API_KEY"))
_USER_TURN = "Hi, I would like to book an appointment for next Monday."


async def run_voice_loop(cfg: SarvamConfig) -> dict:
    """Run one STT<-TTS<-LLM round trip and return captured evidence.

    The Sarvam TTS/STT plugins fetch a shared aiohttp session from the agent
    job context; outside a worker we open one explicitly (as the plugin's own
    error message directs), so the pipeline runs identically to production.
    """
    async with http_context.open():
        return await _run_voice_loop(cfg)


async def _run_voice_loop(cfg: SarvamConfig) -> dict:
    result: dict = {"user_turn": _USER_TURN}

    # 1) LLM — Sarvam-M produces a reply to the user's turn.
    llm = sarvam.LLM(
        model=cfg.llm_model,
        temperature=cfg.llm_temperature,
        max_tokens=cfg.llm_max_tokens,
        reasoning_effort=cfg.llm_reasoning_effort,
    )
    chat_ctx = lk_llm.ChatContext.empty()
    chat_ctx.add_message(role="system", content=cfg.system_prompt())
    chat_ctx.add_message(role="user", content=_USER_TURN)
    reply_parts: list[str] = []
    stream = llm.chat(chat_ctx=chat_ctx)
    async for chunk in stream:
        delta = getattr(chunk, "delta", None)
        if delta is not None and delta.content:
            reply_parts.append(delta.content)
    await stream.aclose()
    reply = "".join(reply_parts).strip()
    result["llm_reply"] = reply

    # 2) TTS — Bulbul synthesizes the reply to audio frames.
    tts = sarvam.TTS(
        model=cfg.tts_model,
        target_language_code=cfg.tts_language,
        speaker=cfg.tts_speaker,
    )
    frames: list[rtc.AudioFrame] = []
    async for ev in tts.synthesize(reply or "Sure, I can help with that."):
        frames.append(ev.frame)
    await tts.aclose()
    audio = rtc.combine_audio_frames(frames)
    result["tts_audio_bytes"] = len(audio.data)
    result["tts_sample_rate"] = audio.sample_rate
    result["tts_duration_s"] = round(
        audio.samples_per_channel / audio.sample_rate, 2
    )

    # 3) STT — Saarika transcribes the synthesized audio back to text.
    stt = sarvam.STT(model=cfg.stt_model, language=cfg.stt_language)
    event = await stt.recognize(audio)
    transcript = event.alternatives[0].text.strip() if event.alternatives else ""
    await stt.aclose()
    result["stt_transcript"] = transcript

    return result


@pytest.mark.skipif(not _HAS_KEY, reason="SARVAM_API_KEY not set")
async def test_m1_sarvam_voice_loop() -> None:
    cfg = SarvamConfig.from_env()
    r = await run_voice_loop(cfg)

    # LLM produced a non-empty reply.
    assert r["llm_reply"], "Sarvam-M returned an empty reply"
    # TTS produced real audio bytes.
    assert r["tts_audio_bytes"] > 1000, f"Bulbul produced too little audio: {r}"
    # STT produced a non-empty transcript of that audio.
    assert r["stt_transcript"], "Saarika returned an empty transcript"


if __name__ == "__main__":
    import asyncio

    if not _HAS_KEY:
        print("SARVAM_API_KEY not set — cannot run the live loop.")
        raise SystemExit(1)

    cfg = SarvamConfig.from_env()
    r = asyncio.run(run_voice_loop(cfg))
    print("\n==== M1 Sarvam voice-loop evidence ====")
    print(f"[STT model] {cfg.stt_model}   [LLM model] {cfg.llm_model}   "
          f"[TTS model] {cfg.tts_model}")
    print(f"USER  (input)      : {r['user_turn']!r}")
    print(f"LLM   ({cfg.llm_model:<11}): {r['llm_reply']!r}")
    print(f"TTS   (Bulbul)     : {r['tts_audio_bytes']} bytes, "
          f"{r['tts_sample_rate']} Hz, ~{r['tts_duration_s']}s of audio")
    print(f"STT   (Saarika)    : {r['stt_transcript']!r}")
    print("=======================================")
