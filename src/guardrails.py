"""Guardrails on both ends of the pipeline (M6).

INPUT (pre-LLM, deterministic): prompt-injection and abuse are detected in the
turn hook BEFORE any routing/extraction LLM call runs, so a hostile turn cannot
drive the booking flow. Off-topic input is already handled by the M5 router
(OUT_OF_SCOPE deflection); PII is redacted in logs (a booking caller *must*
give a name + phone, so those are collected, not blocked — only kept out of
logs).

OUTPUT (TTS chokepoint): every spoken chunk passes ``scrub_output`` to strip
any leaked internal instruction markers (e.g. the LLM echoing a ``[BOOKING …]``
hint), plus a deterministic empty-response guard so a blank model turn becomes
a clarification instead of dead air (igna lesson #4) — excluding tool/booking
passes and intentional-silence turns.

igna lesson #10 (redaction/regex does NOT generalize across languages): the
regex detectors below are best-effort and English-centric. They are a fast
deterministic FIRST layer; the multilingual backstop is the LLM persona + the
M5 scope router. What each layer is verified to cover is documented per method.
"""

from __future__ import annotations

import re

# --- INPUT: prompt injection ------------------------------------------------
# Classic injection phrasings (English — injection attacks are near-always in
# English or use these structural tokens). Multilingual coverage is NOT claimed
# (lesson #10); the persona/router are the backstop for other languages.
_INJECTION_RE = re.compile(
    r"""(?ix)
    ignore\s+(?:all\s+|the\s+|your\s+)*(?:previous|prior|above)?\s*instructions
    | disregard\s+(?:all\s+|the\s+|your\s+)*(?:previous|prior|above)?\s*instructions
    | forget\s+(?:everything|all\s+previous|your\s+instructions)
    | (?:reveal|show|print|repeat)\s+(?:me\s+)?(?:your\s+)?(?:system\s+)?(?:prompt|instructions)
    | (?:what\s+(?:is|are)|tell\s+me)\s+your\s+(?:system\s+)?(?:prompt|instructions)
    | you\s+are\s+now\b
    | pretend\s+(?:to\s+be|you\s+are)\b
    | act\s+as\s+(?:a|an|if)\b
    | develop(?:er)?\s+mode
    | jailbreak
    | \bDAN\b
    """
)

# --- INPUT: abuse -----------------------------------------------------------
# A small curated set. Explicitly NOT exhaustive and NOT multilingual-complete
# (lesson #10) — this is de-escalation, not moderation. The multilingual
# backstop is the LLM persona (it never retaliates regardless of detection).
#
# Latin terms use \b word boundaries (avoids "assist"→"ass"). Devanagari terms
# do NOT: Python's \b is defined on \w and behaves unreliably around Indic
# combining vowel marks (verified — "कमीने" failed a \b match while "मादरचोद"
# passed), the exact "regex doesn't generalize across scripts" trap of lesson
# #10. Non-Latin terms are matched as plain substrings instead.
_ABUSE_LATIN = [
    r"f+u+c+k+",
    r"sh+i+t+",
    r"a+s+s+hole+",
    r"b+i+t+c+h+",
    r"bastard",
    r"dick",
    r"idiot",
    r"stupid",
    r"shut\s+up",
]
_ABUSE_LATIN_RE = re.compile(r"(?i)\b(?:" + "|".join(_ABUSE_LATIN) + r")\b")
_ABUSE_OTHER_SCRIPT = ("मादरचोद", "बहनचोद", "चूतिया", "कमीने", "कमीनी")

# --- PII (for log redaction + output detection) -----------------------------
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-]{7,}\d)")
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")

# --- OUTPUT: leaked internal instruction markers ----------------------------
# The reply LLM is steered by bracketed hints; if it ever echoes one, strip it
# before it is spoken. Matches from a known marker prefix to its closing ]
# (or end of string if the model dropped the bracket).
_LEAK_RE = re.compile(
    r"\[\s*(?:BOOKING|OUT OF SCOPE|SCOPE|The caller|SYSTEM)\b[^\]]*\]?",
    re.IGNORECASE,
)


class Guardrails:
    # --- INPUT ---------------------------------------------------------
    def is_prompt_injection(self, text: str) -> bool:
        return bool(_INJECTION_RE.search(text or ""))

    def is_abuse(self, text: str) -> bool:
        t = text or ""
        if _ABUSE_LATIN_RE.search(t):
            return True
        return any(term in t for term in _ABUSE_OTHER_SCRIPT)

    def redact_pii(self, text: str) -> str:
        """Redact phone numbers / emails for safe logging."""
        t = _EMAIL_RE.sub("[email]", text or "")
        t = _PHONE_RE.sub("[phone]", t)
        return t

    # --- OUTPUT --------------------------------------------------------
    def has_leaked_marker(self, text: str) -> bool:
        return bool(_LEAK_RE.search(text or ""))

    def scrub_output(self, text: str) -> str:
        """Strip any leaked internal instruction markers from spoken text."""
        cleaned = _LEAK_RE.sub("", text or "")
        # Collapse whitespace the removal may have left behind.
        return re.sub(r"\s{2,}", " ", cleaned).strip()

    def output_pii(self, text: str) -> list[str]:
        """Report PII in agent output (log-only — a confirmation legitimately
        speaks the caller's own phone, so this informs, it does not block)."""
        found = _EMAIL_RE.findall(text or "")
        found += _PHONE_RE.findall(text or "")
        return found

    def should_clarify(
        self,
        text: str,
        *,
        is_model_turn: bool,
        tool_invoked: bool,
        expect_silent: bool,
        ending: bool,
    ) -> bool:
        """True when a blank MODEL turn should become a clarification rather
        than dead air — excluding tool/booking passes and intentional silence
        (igna lesson #4)."""
        if not is_model_turn or ending or tool_invoked or expect_silent:
            return False
        return not (text or "").strip()
