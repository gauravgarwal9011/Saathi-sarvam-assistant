"""In-memory cache for repeated per-turn NLU (M7).

Each caller turn costs one extraction/routing LLM round trip (the expensive,
repeatable step). Identical utterances in the same collection context — "what
services do you offer?", "sorry, can you repeat the address?", a caller
repeating themselves — recur often on real calls, so caching the *processed*
extraction result turns the second occurrence into a ~0 ms hit with no LLM call.

igna lesson #8: cache the DEDUPED/PROCESSED value (the parsed dict), never the
raw model text, and CAP the store so it can't grow unbounded. Keys are
normalized (lower-cased, whitespace-collapsed) so phrasing-identical questions
collapse onto one entry; the context tag (which field is being asked) is part
of the key because the same words can extract differently mid-collection.
"""

from __future__ import annotations

import re
from collections import OrderedDict

_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _WS.sub(" ", (text or "").strip().lower())


class TurnCache:
    def __init__(self, max_entries: int = 256) -> None:
        self._max = max_entries
        self._store: OrderedDict[str, dict] = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(text: str, ctx_tag: str) -> str:
        return f"{ctx_tag}|{normalize(text)}"

    def get(self, key: str) -> dict | None:
        hit = self._store.get(key)
        if hit is None:
            self.misses += 1
            return None
        self._store.move_to_end(key)  # LRU: freshen on access
        self.hits += 1
        # Return a copy so callers can mutate (e.g. pop user_confirmed) safely.
        return dict(hit)

    def set(self, key: str, value: dict) -> None:
        self._store[key] = dict(value)
        self._store.move_to_end(key)
        while len(self._store) > self._max:  # cap: evict least-recently-used
            self._store.popitem(last=False)

    def __len__(self) -> int:
        return len(self._store)
