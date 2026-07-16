"""LangSmith observability (M9) — one trace per caller turn.

Each turn opens a root ``turn`` run (inputs: the caller text; outputs: route,
call state, slots filled, booked?). The per-turn NLU LLM call nests under it as
a child ``extract`` run via LangSmith's context propagation, so a turn is one
trace with the model call inside it.

Design constraints (igna lesson #12 — observability must never add call latency
or risk a call): LangSmith batches span export on a background thread, and every
entry point here is wrapped so a tracing failure degrades to a no-op and can
never break a turn. Tracing is a no-op unless BOTH ``LANGSMITH_API_KEY`` is set
and ``LANGCHAIN_TRACING_V2`` is truthy.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any

from loguru import logger

try:
    from langsmith import trace as _ls_trace
except Exception:  # langsmith not installed → tracing always off
    _ls_trace = None


def tracing_enabled() -> bool:
    return bool(os.environ.get("LANGSMITH_API_KEY")) and os.environ.get(
        "LANGCHAIN_TRACING_V2", ""
    ).lower() in ("1", "true", "yes") and _ls_trace is not None


def _project() -> str:
    return os.environ.get("LANGCHAIN_PROJECT", "sarvam-assistant")


@contextmanager
def _span(name: str, run_type: str, inputs: dict, project: str | None):
    """A LangSmith span that never lets tracing break the caller."""
    if not tracing_enabled():
        yield None
        return
    kwargs: dict[str, Any] = {"name": name, "run_type": run_type, "inputs": inputs}
    if project:
        kwargs["project_name"] = project
    try:
        cm = _ls_trace(**kwargs)
        rt = cm.__enter__()
    except Exception as e:  # setup failed → degrade to no-op
        logger.warning(f"[trace] span setup failed ({name}): {e}")
        yield None
        return
    exc: BaseException | None = None
    try:
        yield rt
    except BaseException as e:  # propagate the CALLER's error, but still close
        exc = e
        raise
    finally:
        try:
            cm.__exit__(
                type(exc) if exc else None,
                exc,
                exc.__traceback__ if exc else None,
            )
        except Exception as e2:
            logger.warning(f"[trace] span teardown failed ({name}): {e2}")


def turn_trace(inputs: dict):
    """Root span for one caller turn (project-scoped)."""
    return _span("turn", "chain", inputs, _project())


def child_trace(name: str, run_type: str, inputs: dict):
    """A child span (nests under the active turn via context propagation)."""
    return _span(name, run_type, inputs, None)


def set_outputs(rt, outputs: dict) -> None:
    """Attach outputs to a span handle if tracing is active."""
    if rt is None:
        return
    try:
        rt.end(outputs=outputs)
    except Exception as e:
        logger.warning(f"[trace] set_outputs failed: {e}")
