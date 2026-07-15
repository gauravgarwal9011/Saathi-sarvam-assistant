"""Languages supported end-to-end by the Sarvam pipeline.

Saarika STT (auto-detect via ``language="unknown"``) and Bulbul TTS both speak
the same set of Indian languages plus Indian English, addressed by BCP-47
codes. Keeping ONE canonical code set (BCP-47, e.g. ``hi-IN``) across STT
detection, the language pin, and the TTS ``target_language_code`` avoids the
short-code/long-code mapping bugs that plague multilingual pipelines.
"""

from __future__ import annotations

# BCP-47 code -> human-readable name (used in the LLM language hint).
SARVAM_LANGUAGES: dict[str, str] = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "bn-IN": "Bengali",
    "gu-IN": "Gujarati",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "mr-IN": "Marathi",
    "od-IN": "Odia",
    "pa-IN": "Punjabi",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
}


def is_supported(code: str | None) -> bool:
    return bool(code) and code in SARVAM_LANGUAGES


def language_name(code: str) -> str:
    return SARVAM_LANGUAGES.get(code, code)
