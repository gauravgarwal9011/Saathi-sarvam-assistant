"""Shared test setup.

Turn LangSmith tracing OFF by default so the many agent-turn tests (M2-M8)
don't create runs on every turn. The M9 tests re-enable it explicitly.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _tracing_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
