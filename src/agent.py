"""Sarvam appointment-booking voice agent — LiveKit entrypoint.

Minimal Sarvam voice loop (M1): Saarika STT -> Sarvam-M LLM -> Bulbul TTS,
assembled as a LiveKit ``AgentSession``. The AgentServer/prewarm/rtc_session
structure mirrors the sibling igna-voice project (a per-call agent instance,
VAD loaded in prewarm, config as a frozen dataclass).

Run locally:  ``uv run src/agent.py dev``   (needs LIVEKIT_* + SARVAM_API_KEY)
Import/CLI:   ``uv run src/agent.py --help`` (no network, no keys needed)
"""

from __future__ import annotations

import time

from dotenv import load_dotenv

# Env must load before any module that reads it at import time (e.g. plugin
# API-key lookup). Local dev only — in LiveKit Cloud env vars come from the
# deployment. Missing file is a no-op.
load_dotenv(".env.local")

import asyncio

from livekit import api as lk_api
from livekit.agents import (
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    cli,
)
from livekit.plugins import sarvam, silero
from loguru import logger

from appointment_agent import AppointmentAgent
from client_config import SAMPLE_CLIENT
from config import SarvamConfig
from idle import IdleWatcher

config = SarvamConfig.from_env()
client = SAMPLE_CLIENT

server = AgentServer()


def prewarm(proc: JobProcess) -> None:
    """Load the Silero VAD once per worker subprocess (reused across calls)."""
    proc.userdata["vad"] = silero.VAD.load()


server.setup_fnc = prewarm


def build_pipeline(vad) -> tuple[AgentSession, sarvam.TTS]:
    """Assemble the Sarvam STT -> LLM -> TTS pipeline.

    Returns the AgentSession and the Bulbul TTS instance, because the agent
    retargets that TTS's language per pin change (M2). Factored out so tests
    build the identical pipeline the live worker uses, not a drifting copy.
    """
    tts = sarvam.TTS(
        model=config.tts_model,
        target_language_code=config.tts_language,
        speaker=config.tts_speaker,
    )
    session = AgentSession(
        stt=sarvam.STT(model=config.stt_model, language=config.stt_language),
        llm=sarvam.LLM(
            model=config.llm_model,
            temperature=config.llm_temperature,
            max_tokens=config.llm_max_tokens,
            reasoning_effort=config.llm_reasoning_effort,
        ),
        tts=tts,
        vad=vad,
    )
    return session, tts


@server.rtc_session(agent_name="sarvam-assistant")
async def entrypoint(ctx: JobContext) -> None:
    ctx.log_context_fields = {"room": ctx.room.name}

    session, tts = build_pipeline(ctx.proc.userdata["vad"])

    await ctx.connect()
    logger.info(
        f"[session] connected room={ctx.room.name!r} "
        f"stt={config.stt_model!r} llm={config.llm_model!r} tts={config.tts_model!r}"
    )

    agent = AppointmentAgent(config=config, client=client, tts_engine=tts)
    await session.start(agent=agent, room=ctx.room)
    agent._session = session  # lets the empty-response guard say a clarification

    # Clear _tts_playing when playback truly finishes (not at frame-gen time),
    # and reset the idle clock when the agent stops speaking on a model turn.
    # This is the coordinating-flag wiring the idle watcher (M8) relies on.
    def _on_agent_state_changed(ev) -> None:
        if getattr(ev, "new_state", None) == "listening":
            agent._tts_playing = False
            if agent._last_tts_was_model:
                agent.last_activity = time.monotonic()

    session.on("agent_state_changed", _on_agent_state_changed)

    # A single opening utterance (igna-voice lesson #9/latency: one greeting
    # TTS turn, not several). Marked as a system message so it is not counted
    # as a model turn by the flags above. Call state stays GREETING until the
    # first caller turn (handled in on_user_turn_completed).
    agent._is_system_message = True
    await session.say(
        f"Hello, this is {config.agent_name} from {client.client_name}. "
        "How can I help you book an appointment today?"
    )
    agent._is_system_message = False
    agent.last_activity = time.monotonic()

    # M8: idle watcher — warn on silence, then hang up (remove SIP/participants
    # and disconnect the room). Started after the greeting so the caller gets a
    # full idle window to respond.
    async def _say_system(text: str) -> None:
        agent._is_system_message = True
        try:
            await session.say(text)
        except Exception as e:
            logger.warning(f"[idle] say failed: {e}")

    async def _disconnect() -> None:
        for p in list(ctx.room.remote_participants.values()):
            try:
                await ctx.api.room.remove_participant(
                    lk_api.RoomParticipantIdentity(
                        room=ctx.room.name, identity=p.identity
                    )
                )
            except Exception as e:
                logger.warning(f"[idle] remove participant failed: {e}")
        await ctx.room.disconnect()

    watcher = IdleWatcher(
        agent,
        warning_s=config.idle_warning_seconds,
        timeout_s=config.idle_timeout_seconds,
        say=_say_system,
        disconnect=_disconnect,
    )
    agent._bg_tasks.add(asyncio.create_task(watcher.run()))


if __name__ == "__main__":
    cli.run_app(server)
