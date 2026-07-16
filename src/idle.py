"""Idle watcher (M8) — warn on silence, then cut the call off.

Mirrors igna's idle watcher and depends on the M4 coordinating flags:
  - ``last_activity`` — reset on caller speech and when the agent finishes
    speaking; the idle clock measures ``now - last_activity``.
  - ``_tts_playing`` — while the agent is speaking, the check is SKIPPED so a
    long TTS answer is never mistaken for caller silence (igna lesson #4).
  - ``call_ending`` — once set (by cutoff or an end intent) the watcher stops.

Timing (``now``/``sleep``) is injected so the state machine can be tested
deterministically without wall-clock waits.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from loguru import logger


class IdleWatcher:
    def __init__(
        self,
        agent,
        *,
        warning_s: float,
        timeout_s: float,
        say: Callable[[str], Awaitable[None]],
        disconnect: Callable[[], Awaitable[None]],
        poll_s: float = 5.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self.agent = agent
        self.warning_s = warning_s
        self.timeout_s = timeout_s
        self.say = say
        self.disconnect = disconnect
        self.poll_s = poll_s
        self._sleep = sleep
        self._now = now

    async def run(self) -> None:
        try:
            while True:
                await self._sleep(self.poll_s)
                a = self.agent
                if a.call_ending:
                    return
                # Don't count silence while the agent is still speaking (#4).
                if a._tts_playing:
                    continue
                elapsed = self._now() - a.last_activity
                if elapsed >= self.timeout_s:
                    logger.info(f"[idle] {elapsed:.0f}s → cutoff")
                    a.begin_ending()  # → CallState.ENDING, call_ending=True
                    await self.say(a.config.idle_goodbye_message)
                    await self.disconnect()
                    return
                if elapsed >= self.warning_s and not a.idle_warned:
                    a.idle_warned = True
                    logger.info(f"[idle] {elapsed:.0f}s → warning")
                    await self.say(a.config.idle_warning_message)
        except asyncio.CancelledError:
            pass
