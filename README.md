# Sarvam Appointment-Booking Voice Assistant

A [LiveKit Agents](https://docs.livekit.io/agents/) voice agent powered
end-to-end by **Sarvam AI** models — **Saarika** STT, **Sarvam** LLM, **Bulbul**
TTS — that books appointments for a configurable business. It detects the
caller's language and keeps to it, drives the caller through collecting every
required field and confirms the booking, is guarded on input and output,
deflects out-of-scope requests, runs an idle-timeout hang-up, is observable in
LangSmith (one trace/turn), and logs per-stage latency.

> **Note on models.** The brief named *Sarvam-M* as the LLM, but Sarvam
> deprecated `sarvam-m` at the API on 2026-07-15; the agent uses its successor
> `sarvam-30b` (override with `SARVAM_LLM_MODEL`). See `DECISIONS.md`.

Status: **M0–M11 built and verified** (see `PROGRESS.md` for the per-criterion
ledger + evidence). **M10's sub-500 ms latency target is not met from a local
dev box** — the per-stage metrics are implemented and the numbers are recorded,
but the network round-trip to Sarvam's cloud is the floor; it needs a
colocated/regional production deployment (details in `PROGRESS.md` → Blockers).
`DECISIONS.md` records the rationale behind non-obvious choices.

## Architecture

Per caller turn (`AppointmentAgent.on_user_turn_completed`, `src/appointment_agent.py`):

1. **Input guardrails** (`guardrails.py`) — prompt-injection / abuse detected
   deterministically *before* any LLM call; a hostile turn is blocked and never
   drives the booking flow.
2. **Language memory** (`languages.py`) — Saarika auto-detects the language; it
   is pinned for the call and Bulbul is retargeted. The reply-language hint is
   injected change-driven (only when the language changes).
3. **Router** (`Route`) — one Sarvam NLU call (cached, `cache.py`) classifies
   the turn (booking / info / out-of-scope) and extracts field values. A turn
   that provides a field or confirms is always in-scope (anti-refusal).
4. **Booking engine** — records slots and finalizes the booking **in code**
   (not via model tool-calls, which Sarvam does unreliably), driven by an
   explicit **state machine** (`call_state.py`,
   GREETING→COLLECTING→CONFIRMING→BOOKED/ENDING).
5. **Reply** — the session LLM phrases the next question from a change-driven
   hint; **output guard** (`guardrails.scrub_output`) strips any leaked internal
   markers and an empty-turn guard prevents dead air, before **Bulbul TTS**.

Cross-cutting: **idle watcher** (`idle.py`, warn→cutoff on silence),
**observability** (`observability.py`, one LangSmith trace/turn), **latency
metrics** (`metrics.py`), **eval harness** (`eval_harness.py`).

## Requirements

- Python 3.10–3.13, [`uv`](https://docs.astral.sh/uv/)
- A Sarvam API key, a LiveKit URL/key/secret (see `.env.example`)
- Optional: `LANGSMITH_API_KEY` + `LANGCHAIN_TRACING_V2=true` for tracing

## Setup

```bash
cp .env.example .env.local   # then fill in SARVAM_API_KEY and LIVEKIT_*
uv sync                      # install dependencies
```

## Run

```bash
uv run src/agent.py --help   # CLI help (no network / no keys)
uv run src/agent.py dev      # run the agent worker locally
```

## Test / lint

```bash
uv run pytest                # scripted smoke tests + (later) eval harness
uv run ruff check src/ tests/
uv run ruff format src/ tests/
```

### Tests (need `SARVAM_API_KEY`; live-API tests skip without it)

`uv run pytest` runs the whole regression suite. Per-milestone files (use `-s`
for readable evidence on the live ones):

| File | Covers |
|------|--------|
| `test_m1_voice_loop.py` | STT←TTS←LLM round trip through all three Sarvam models |
| `test_m2_language.py` | language detection + memory (pins language, incl. Hindi) |
| `test_m3_appointment.py` | slot-filling → complete structured booking record |
| `test_m4_state_machine.py` | call state machine; illegal transitions rejected |
| `test_m5_routing.py` | scope routing; out-of-scope deflection; no contamination |
| `test_m6_guardrails.py` | input injection/abuse blocked pre-LLM; output scrub |
| `test_m7_context_cache.py` | repeated-question cache hit; context ≥4 turns |
| `test_m8_idle.py` | 25 s idle → warning → cutoff; activity resets |
| `test_m9_observability.py` | one LangSmith trace/turn (incl. live cloud check) |
| `test_m10_latency.py` | per-stage latency metrics |
| `test_m11_eval.py` | LLM-as-judge scores good vs bad dialogs |

Reproduce the latency numbers:

```bash
uv run python scripts/measure_latency.py   # per-stage p50 over 10 turns
```

## Configuration

Two configs, both frozen dataclasses:

- **`SarvamConfig`** (`src/config.py`) — the pipeline: model IDs, TTS speaker,
  idle timeouts. A few fields are env-overridable (`AGENT_NAME`,
  `SARVAM_LLM_MODEL`, `SARVAM_TTS_SPEAKER`, …); see `SarvamConfig.from_env`.
- **`ClientConfig`** (`src/client_config.py`) — the domain: "what to ask and
  what to collect". It declares the client, the explicit in-scope `services`,
  and the ordered `SlotField`s to collect.

### Add a client

Write one `ClientConfig` and point the worker at it (currently `SAMPLE_CLIENT`
in `agent.py`):

```python
from client_config import ClientConfig, SlotField

MY_CLIENT = ClientConfig(
    client_name="Acme Physio",
    intro="a physiotherapy clinic",
    services=("sports injury assessment", "back-pain consultation"),
    fields=(
        SlotField("service", "service", "Which service would you like to book?"),
        SlotField("full_name", "full name", "May I have your full name?"),
        SlotField("phone_number", "phone number", "Best number to reach you?"),
        SlotField("preferred_date", "preferred date", "What date suits you?"),
        SlotField("preferred_time", "preferred time", "What time of day?"),
    ),
)
```

The agent collects every `required` field one at a time, reads the summary
back, and finalizes a structured booking record on confirmation. Slot values
are extracted and recorded **deterministically in code** (not via the model's
tool-calling, which Sarvam models do unreliably — see `DECISIONS.md`), so a
booking can never be finalized incomplete. The five field keys above
(`service`, `full_name`, `phone_number`, `preferred_date`, `preferred_time`)
are the ones the extractor understands today.

### Environment variables (`.env.local`)

```
SARVAM_API_KEY                         # required — Saarika/Sarvam/Bulbul
LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET   # required to run a worker
LANGSMITH_API_KEY + LANGCHAIN_TRACING_V2=true        # optional — tracing (M9)
LANGCHAIN_PROJECT=sarvam-assistant                   # optional — trace project
AGENT_NAME / AGENT_ORG_NAME            # optional overrides
SARVAM_LLM_MODEL / SARVAM_STT_MODEL / SARVAM_TTS_MODEL / SARVAM_TTS_SPEAKER
```

Tracing is a no-op unless both `LANGSMITH_API_KEY` and a truthy
`LANGCHAIN_TRACING_V2` are set; when on, each turn is one trace
(`turn` → `extract`) in the LangSmith project. Idle timeouts, guardrail/idle
messages, and model/voice IDs are fields on `SarvamConfig` (`src/config.py`).
