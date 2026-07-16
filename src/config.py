"""Frozen-dataclass config for the Sarvam appointment-booking voice agent.

Idiom mirrors the sibling ``igna-voice`` project: one frozen dataclass,
env-driven defaults, nothing read at module import time. The dataclass is
instantiated once in ``agent.py`` (module level, for the worker) and can be
re-instantiated per call once client configs land (M3).

Model IDs and voices here were verified against the current LiveKit Sarvam
plugin (livekit-plugins-sarvam 1.6.5) and Sarvam API docs on 2026-07-15 — see
DECISIONS.md. Do not change them from memory; re-verify against docs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env(key: str, default: str) -> str:
    val = os.environ.get(key)
    return val if val else default


@dataclass(frozen=True)
class SarvamConfig:
    org_name: str = "Acme Clinic"
    agent_name: str = "Saathi"

    # --- Sarvam STT (Saarika) ---
    # saarika:v2.5 is the current transcription model. language="unknown" asks
    # Saarika to auto-detect the caller's language per turn and report it as a
    # BCP-47 code (verified live 2026-07-15: Hindi audio -> "hi-IN"). The agent
    # pins the detected language (M2 language memory).
    stt_model: str = "saarika:v2.5"
    stt_language: str = "unknown"

    # --- Sarvam LLM ---
    # The mission names "Sarvam-M", but the live Sarvam API deprecated it on
    # 2026-07-15 ("Model 'sarvam-m' has been deprecated. Please use one of the
    # available models instead: sarvam-30b, sarvam-105b." — captured in
    # DECISIONS.md). sarvam-30b is Sarvam's current general model (64K context)
    # and the plugin default; sarvam-105b (128K) is the larger tier. We pin the
    # current successor to Sarvam-M. Override via SARVAM_LLM_MODEL.
    llm_model: str = "sarvam-30b"
    llm_temperature: float = 0.3
    llm_max_tokens: int = 300
    # Sarvam chat models default to thinking mode ("low"), which burns the whole
    # completion-token budget on reasoning and emits an EMPTY reply (verified
    # live 2026-07-15: completion_tokens=301, delta=None). Passing
    # reasoning_effort=None disables thinking — required for a low-latency voice
    # turn (M10) and to get any reply at all. See DECISIONS.md.
    llm_reasoning_effort: str | None = None

    # --- Sarvam TTS (Bulbul) ---
    tts_model: str = "bulbul:v3"
    tts_language: str = "en-IN"
    # Must be a bulbul:v3-compatible speaker — the plugin rejects v2-only names
    # like "anushka" for v3 (verified live 2026-07-15). v3 speakers include
    # shubh, ritu, pooja, priya, neha, ... Override via SARVAM_TTS_SPEAKER.
    tts_speaker: str = "priya"

    # --- Guardrail messages (M6) ---
    # Empty-model-turn fallback spoken deterministically (English, like idle
    # messages — routing it through the LLM risks another empty response).
    clarify_message: str = "Sorry, I didn't quite catch that. Could you please repeat?"

    # --- Idle handling (M8) ---
    # Mission: end the call after 25 s of inactivity. Warn first, then cut off.
    idle_warning_seconds: int = 15
    idle_timeout_seconds: int = 25
    # Spoken deterministically (English, like the clarify fallback).
    idle_warning_message: str = "Are you still there? I'm happy to keep helping if you are."
    idle_goodbye_message: str = "It seems you've stepped away, so I'll end the call now. Goodbye!"

    @classmethod
    def from_env(cls) -> SarvamConfig:
        """Build a config, letting a few fields be overridden by env vars.

        Kept intentionally small for M0/M1; client-config-driven overrides
        arrive with the appointment domain work (M3).
        """
        return cls(
            org_name=_env("AGENT_ORG_NAME", cls.org_name),
            agent_name=_env("AGENT_NAME", cls.agent_name),
            llm_model=_env("SARVAM_LLM_MODEL", cls.llm_model),
            stt_model=_env("SARVAM_STT_MODEL", cls.stt_model),
            tts_model=_env("SARVAM_TTS_MODEL", cls.tts_model),
            tts_speaker=_env("SARVAM_TTS_SPEAKER", cls.tts_speaker),
        )

    def system_prompt(self) -> str:
        """Minimal instructions for the M1 loop.

        Deliberately factual, not prescriptive — igna-voice lesson #1 (soft
        prompt rules bend under pressure). Real slot-filling / confirmation
        enforcement is tool-driven and arrives in M3.
        """
        return (
            f"You are {self.agent_name}, a friendly voice assistant for "
            f"{self.org_name}. You help callers book appointments. Keep replies "
            "short and natural for speech — one or two sentences. Ask for one "
            "piece of information at a time. Reply in the same language the "
            "caller is speaking."
        )
