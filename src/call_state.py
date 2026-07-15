"""Call state machine (M4).

A voice call moves through a small set of phases. Making them explicit — and
rejecting illegal jumps — stops the class of bug where the agent "decides" it
is done early or re-opens a finalized booking (igna lesson #3: a real state
machine, not scattered booleans; lesson #1: the agent, not the LLM, owns
"which phase are we in?").

Phases::

    GREETING ──▶ COLLECTING ──▶ CONFIRMING ──▶ BOOKED ──▶ ENDING
                    ▲               │
                    └───────────────┘   (caller corrects at confirmation)

Legal transitions (everything else raises ``IllegalTransitionError``):
  - GREETING    → COLLECTING (first substantive turn), ENDING (caller hangs up)
  - COLLECTING  → COLLECTING (still gathering), CONFIRMING (all required in),
                  ENDING
  - CONFIRMING  → CONFIRMING (re-read after a tweak), COLLECTING (caller reopens
                  a field), BOOKED (caller confirms), ENDING
  - BOOKED      → ENDING only  (a finalized booking is never re-opened)
  - ENDING      → COLLECTING (caller re-engages before hangup), ENDING

The coordinating *flags* that ride alongside the state (tts-playing, ending,
tool-invoked, …) are documented on ``AppointmentAgent`` — the state machine
owns only the phase.
"""

from __future__ import annotations

from enum import Enum

from loguru import logger


class CallState(str, Enum):
    GREETING = "greeting"
    COLLECTING = "collecting"
    CONFIRMING = "confirming"
    BOOKED = "booked"
    ENDING = "ending"


# Adjacency map of allowed transitions (self-loops listed where meaningful).
_ALLOWED: dict[CallState, set[CallState]] = {
    CallState.GREETING: {CallState.COLLECTING, CallState.ENDING},
    CallState.COLLECTING: {
        CallState.COLLECTING,
        CallState.CONFIRMING,
        CallState.ENDING,
    },
    CallState.CONFIRMING: {
        CallState.CONFIRMING,
        CallState.COLLECTING,
        CallState.BOOKED,
        CallState.ENDING,
    },
    CallState.BOOKED: {CallState.ENDING},
    CallState.ENDING: {CallState.COLLECTING, CallState.ENDING},
}


class IllegalTransitionError(RuntimeError):
    """Raised when a transition not in ``_ALLOWED`` is attempted."""


class CallStateMachine:
    def __init__(self, initial: CallState = CallState.GREETING) -> None:
        self._state = initial
        self.history: list[CallState] = [initial]

    @property
    def state(self) -> CallState:
        return self._state

    def can(self, to: CallState) -> bool:
        return to in _ALLOWED[self._state]

    def transition(self, to: CallState) -> CallState:
        """Move to ``to`` or raise ``IllegalTransitionError``."""
        if to not in _ALLOWED[self._state]:
            raise IllegalTransitionError(
                f"illegal call-state transition: {self._state.value} -> {to.value}"
            )
        if to != self._state:
            logger.info(f"[state] {self._state.value} -> {to.value}")
        self._state = to
        self.history.append(to)
        return self._state

    def try_transition(self, to: CallState) -> bool:
        """Transition if legal (return True); otherwise log + return False.

        Used on the hot path where an illegal transition should be a no-op, not
        a crash that drops the call.
        """
        if not self.can(to):
            logger.warning(
                f"[state] refused illegal transition: {self._state.value} -> {to.value}"
            )
            return False
        self.transition(to)
        return True
