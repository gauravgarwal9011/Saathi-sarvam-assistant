"""Reproducible per-stage latency measurement (M10).

Measures, against the live Sarvam API, the two costs on the turn's critical
path — the NLU/extraction LLM call and Bulbul TTS time-to-first-audio-byte
(streaming vs batch) — over N turns and prints p50s.

Run:  uv run python scripts/measure_latency.py
Needs SARVAM_API_KEY. Numbers vary with network distance to Sarvam's cloud;
recorded results are in PROGRESS.md (M10 row).
"""

from __future__ import annotations

import asyncio
import contextlib
import statistics
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env.local")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from livekit.agents import llm as lk_llm  # noqa: E402
from livekit.agents.utils import http_context  # noqa: E402
from livekit.plugins import sarvam  # noqa: E402

from config import SarvamConfig  # noqa: E402

_INPUTS = [
    "I'd like to book a dental checkup",
    "my name is Ravi Kumar",
    "98765 43210",
    "next Monday",
    "3 pm",
    "yes that's correct",
    "actually make it teeth whitening",
    "my number is 90000 11111",
    "August 5th",
    "ten in the morning",
]
_REPLY = "Sure, may I have your name please?"


async def _llm_ttft(llm: sarvam.LLM, text: str) -> float:
    ctx = lk_llm.ChatContext.empty()
    ctx.add_message(role="user", content=text)
    t = time.monotonic()
    stream = llm.chat(chat_ctx=ctx)
    async for c in stream:
        d = getattr(c, "delta", None)
        if d and d.content:
            break
    await stream.aclose()
    return (time.monotonic() - t) * 1000


async def _tts_stream_ttfb(tts: sarvam.TTS) -> float:
    t = time.monotonic()
    st = tts.stream()
    st.push_text(_REPLY)
    st.flush()
    st.end_input()
    async for _ in st:
        break
    await st.aclose()
    return (time.monotonic() - t) * 1000


async def main() -> None:
    cfg = SarvamConfig.from_env()
    p = statistics.median
    async with http_context.open():
        llm = sarvam.LLM(
            model=cfg.llm_model, temperature=0.0, max_tokens=120,
            reasoning_effort=cfg.llm_reasoning_effort,
        )
        tts = sarvam.TTS(
            model=cfg.tts_model, target_language_code=cfg.tts_language,
            speaker=cfg.tts_speaker,
        )
        with contextlib.suppress(Exception):
            tts.prewarm()
        await _tts_stream_ttfb(tts)  # warm the WS connection

        extract, tts_ttfb = [], []
        for text in _INPUTS:
            extract.append(await _llm_ttft(llm, text))
            tts_ttfb.append(await _tts_stream_ttfb(tts))

    on_path = [e + z for e, z in zip(extract, tts_ttfb, strict=True)]
    print(f"n={len(_INPUTS)}")
    print(f"extract LLM      p50={p(extract):.0f}ms")
    print(f"TTS TTFB stream  p50={p(tts_ttfb):.0f}ms")
    print(f"1-LLM + TTS path p50={p(on_path):.0f}ms")


if __name__ == "__main__":
    asyncio.run(main())
