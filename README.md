# Sarvam Appointment-Booking Voice Assistant

A production-grade [LiveKit Agents](https://docs.livekit.io/agents/) voice agent
powered end-to-end by **Sarvam AI** models — **Saarika** STT, **Sarvam-M** LLM,
**Bulbul** TTS — that acts as a support assistant for appointment booking. It
detects the caller's language and adapts to it, drives the caller through
collecting every field required to book, is guarded on input and output, is
observable in LangSmith, and targets sub-500 ms turn latency.

Status: **under construction** via the loop in `LOOP_PROMPT.md`. See
`PROGRESS.md` for the per-criterion ledger and `DECISIONS.md` for the rationale
behind non-obvious choices.

## Requirements

- Python 3.10–3.13, [`uv`](https://docs.astral.sh/uv/)
- A Sarvam API key, a LiveKit URL/key/secret (see `.env.example`)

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

### Milestone smoke tests (need `SARVAM_API_KEY`; skipped without it)

Each runs against the live Sarvam API with `-s` for readable evidence:

```bash
uv run pytest tests/test_m1_voice_loop.py -s   # STT<-TTS<-LLM round trip
uv run pytest tests/test_m2_language.py -s     # detection + language memory
uv run pytest tests/test_m3_appointment.py -s  # slot-filling -> booking record
```

- **M1** — one round trip through all three Sarvam models (LLM reply → Bulbul
  audio → Saarika transcript).
- **M2** — Saarika auto-detects the caller's language; the agent pins it and
  keeps replying in it even on an ambiguous later turn (evidence incl. Hindi).
- **M3** — a scripted multi-turn dialog fills every required field and emits a
  complete structured booking record.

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
