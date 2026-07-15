# PROGRESS — Sarvam Appointment-Booking Voice Assistant

> Loop ledger. Read this first every iteration (see LOOP_PROMPT.md §3–§4).
> A criterion is only `DONE ✅ (verified)` when `evidence` names a command +
> its output, a trace id, or a log line — and `cross-check` names the
> igna-voice lesson (LOOP_PROMPT.md §5b) it was validated against.

**NEXT:** Iteration 7 — do M6 (guardrails both ends: input + output). Input:
abuse / prompt-injection / PII handling on the pre-LLM hook (deterministic,
multilingual-aware — lesson #10). Output: empty-response guard at the TTS
chokepoint that EXCLUDES tool/booking passes (`_tool_invoked_this_turn`) and
intentional-silence turns (`_expect_silent_turn`) — lesson #4. Test the hook
directly (lesson #9). Cross-check #1, #9, #10.
**(Loop paused by operator after M5 for review — do not start M6 until told.)**

---

## Ledger

| # | Criterion | Status | Evidence | Cross-check (§5b) |
|---|-----------|--------|----------|-------------------|
| M0 | Scaffold: uv project, deps, layout, `.env.example`, entrypoint | DONE ✅ (verified) | `uv sync` installed livekit-agents 1.6.5 + livekit-plugins-sarvam 1.6.5; `ruff check src/ tests/` → "All checks passed!"; `uv run src/agent.py --help` → EXIT=0 (console/dev/start commands listed, no import/config error); `config.SarvamConfig.from_env()` imports clean | — (scaffold) |
| M1 | Minimal Sarvam voice loop (Saarika STT → Sarvam LLM → Bulbul TTS) | DONE ✅ (verified) | `uv run pytest tests/test_m1_voice_loop.py` → **1 passed**. Live round trip: LLM sarvam-30b → `"Hi! I'd be happy to help you book an appointment. What time would you prefer for next Monday?"`; Bulbul → 132480 bytes @22050 Hz (~6.0s audio); Saarika transcribed that audio → `"Hi, I'd be happy to help you book an appointment. What time would you prefer for next Monday?"` (round trip closes). APIs verified vs docs before coding + 3 live corrections (see DECISIONS 2026-07-15 M1) | verify APIs vs docs ✅ + lesson #4 (empty-response: found & fixed the thinking-mode empty-reply failure), #9 (proved STT via real audio, not `user_input` injection) |
| M2 | Language detection + adaptation + language memory | DONE ✅ (verified) | `uv run pytest tests/test_m2_language.py` → **1 passed**. Live 2-turn Hindi dialog (hook driven directly per #9): Saarika `language="unknown"` detected **`hi-IN`**; pin→hi-IN, **exactly 1** change-driven hint injected, Bulbul retargeted to hi-IN; turn-1 reply Hindi `"ज़रूर, मैं आपकी मदद कर सकता हूँ। क्या आप डॉक्टर का नाम बता सकते हैं?"`; **ambiguous turn-2 `"11"` → pin PERSISTS hi-IN, no 2nd hint, reply STILL Hindi** `"11 बजे या 11 बजे के बाद?"` | #5 (hint is change-driven, not per-turn — preemptive-gen safe), #1 (language enforced by injected hint + TTS retarget, not a soft always-rule), #9 (tested the hook directly, not via `user_input`) |
| M3 | Appointment domain: client-config schema + full slot-filling + confirm | DONE ✅ (verified) | `uv run pytest tests/test_m3_appointment.py` → **2 passed**, reproduced **3/3 consecutive runs** (full suite `4 passed`). Sample `ClientConfig` (Brightsmile Dental, 5 required fields). Live 6-turn dialog through the real `on_user_turn_completed` hook filled every slot and emitted `{'booking_id':'eb6059ae','client':'Brightsmile Dental','status':'booked','service':'dental checkup','full_name':'Ravi Kumar','phone_number':'98765 43210','preferred_date':'July 20th','preferred_time':'Three in the afternoon'}`; agent read the summary back and finalized on confirmation; no out-of-scope refusal. Part A: incomplete finalize refused; placeholder `"null"`/`"N/A"` values dropped | #1 (slot recording + finalize are **deterministic in code**, not the LLM's flaky tool-calling — measured 1-3/6 tool-call success, so extraction-based recording was chosen), #7 (explicit in-scope services + anti-refusal; multi-turn, no contamination), #9 (drove the hook directly) |
| M4 | Call state machine + coordinating flags | DONE ✅ (verified) | `uv run pytest tests/test_m4_state_machine.py` → **10 passed** (full suite **14 passed**). `CallStateMachine` (GREETING→COLLECTING→CONFIRMING→BOOKED/ENDING) in `src/call_state.py`: legal path + history verified; **6 illegal jumps rejected** (both raise `IllegalTransitionError` AND `try_transition` no-ops) e.g. GREETING→BOOKED, BOOKED→COLLECTING. Integration (extraction stubbed, no API): booking engine drove GREETING→COLLECTING→…→CONFIRMING→BOOKED, `_tool_invoked_this_turn` set each turn. Flags documented in-code + defaults asserted | #3 (explicit enum+adjacency machine, not scattered booleans), #4 (`_tts_playing` set in `tts_node`, cleared on agent_state_changed→listening in agent.py; `last_activity`/`_expect_silent_turn`/`_tool_invoked_this_turn` for idle+empty-response coordination), #11 (no contradictory tool descriptions — function tools removed in M3; confirm/finalize is deterministic in code) |
| M5 | Tools & routing + defined scope + out-of-scope deflection | DONE ✅ (verified) | `uv run pytest tests/test_m5_routing.py` → **3 passed** (contamination test reproduced 2/2; full suite **17 passed**). Deterministic `Route` router (BOOKING/INFO/OUT_OF_SCOPE) folded into the extraction call. Part A: `_decide_route` rules incl. safeguard (field/confirm ⇒ BOOKING, never deflected). Part B live: out-of-scope 4/4 incl. Hindi `"आज मौसम कैसा है?"`→OUT_OF_SCOPE; 4/4 in-scope turns **not** deflected. Part C live: out-of-scope interjection mid-booking → deflected, **state + slots unchanged**, booking still completed (BOOKED) | #7 (scope enumerated in classifier prompt + info handler; **anti-refusal safeguard** = any field/confirmation forces in-scope; multi-turn no-contamination proven — routing is per-turn deterministic, a deflection can't poison later turns) |
| M6 | Guardrails both ends (input + output) | TODO | — | #1, #9, #10 |
| M7 | Context & memory + cache for repeated questions | TODO | — | #8 |
| M8 | 25s inactivity → warning → cutoff | TODO | — | #4 |
| M9 | Fully observable in LangSmith (one trace/turn) | TODO | — | #12 |
| M10 | Sub-500ms turn latency + per-stage metrics | TODO | — | #12, #5 |
| M11 | LLM-as-judge eval harness + regression tests | TODO | — | #9 |
| M12 | Docs current (README + DECISIONS.md) | TODO | — | — |

Status values: `TODO` / `IN-PROGRESS` / `BLOCKED` / `DONE ✅ (verified)`

---

## Iteration log

<!-- Append one short entry per iteration: what was attempted, the CHECK
     result, the cross-check finding, and the decision. Newest at top. -->

### Iteration 6 — M5 (tools & routing + scope + out-of-scope deflection) ✅
- **Attempted:** a deterministic `Route` router (BOOKING/INFO/OUT_OF_SCOPE).
  Route classification folded into the existing extraction call (kept 2 LLM
  calls/turn); dispatch to booking engine / info handler / deflection handler.
- **Key finding / design:** raw classification was 10/12 — the 2 misses were
  booking-flow turns ("my name is …", "yes that's right") mislabeled without
  context. Added a **safeguard**: any turn providing a field or confirming
  while CONFIRMING is forced to BOOKING, so in-scope turns can never be
  deflected. Out-of-scope detection alone was 4/4 (incl. Hindi).
- **CHECK:** 3 M5 tests pass (contamination re-run 2/2; full suite 17 passed).
- **Cross-check:** #7 — scope enumerated explicitly, anti-refusal safeguard,
  multi-turn contamination proven absent (per-turn deterministic routing).
  **Decision** logged in DECISIONS.md (2026-07-15 M5).

### Iteration 5 — M4 (call state machine + coordinating flags) ✅
- **Attempted:** `src/call_state.py` — `CallState` enum + `CallStateMachine`
  (adjacency map, `transition`/`try_transition`/`can`, history). Wired into the
  booking engine (state advances as slots fill/confirm) and coordinating flags
  (`_tts_playing`, `_is_system_message`, `_last_tts_was_model`, `call_ending`,
  `_tool_invoked_this_turn`, `_expect_silent_turn`, `last_activity`) with
  `tts_node` + `agent_state_changed` wiring in agent.py (sets up M8).
- **CHECK:** 10 M4 tests pass — legal path, self-loop/reopen, 6 illegal jumps
  rejected, stubbed-extraction integration drove GREETING→…→BOOKED, flag
  defaults asserted. Full suite 14 passed; agent --help EXIT=0.
- **Cross-check:** #3 (a real state machine, not scattered booleans), #4 (idle
  vs tts-playing flags coordinated), #11 (no contradictory tool descriptions —
  the finalized-booking path is deterministic, function tools were removed in
  M3). **Decision** logged in DECISIONS.md (2026-07-15 M4).

### Iteration 4 — M3 (appointment domain: schema + slot-filling + confirm) ✅
- **Attempted:** `ClientConfig` schema (client, explicit in-scope services,
  ordered fields), a slot-filling engine, and confirmation emitting a
  structured booking record.
- **CHECK / key finding:** the first design used LLM function-tools; measured
  tool-call reliability was **1-3/6** (per-session all-or-nothing — failing
  sessions never call a tool). Model swap (105b 3/5) and prompt hardening (1/6)
  didn't fix it; `tool_choice="required"` 400s on Sarvam. **Redesigned** around
  deterministic JSON extraction (temperature-0, context-aware) + in-code
  finalize → **3/3** complete bookings. Standalone evidence shows the full
  natural dialog + record.
- **Cross-check:** #1 (the hard requirement — a complete booking — is enforced
  in code, not by the model), #6 (measured models head-to-head before choosing
  the mechanism), #7 (explicit scope + anti-refusal, multi-turn no
  contamination), #9 (drove `on_user_turn_completed` directly). **Decision**
  logged in DECISIONS.md (2026-07-15 M3).

### Iteration 3 — M2 (language detection + adaptation + memory) ✅
- **Attempted:** Saarika `language="unknown"` auto-detect; a pinned language
  that persists (memory); change-driven reply hint + in-place Bulbul retarget.
- **CHECK:** live 2-turn Hindi dialog (hook driven directly): detected `hi-IN`,
  1 hint, pin persisted through an ambiguous `"11"` turn, both replies Hindi.
- **Cross-check:** #5 (change-driven, preemptive-gen safe), #1 (hint + TTS
  retarget, not a soft always-rule). **Decision** logged in DECISIONS.md.

### Iteration 2 — M1 (minimal Sarvam voice loop) ✅
- **Attempted:** scripted smoke test exercising all three Sarvam plugins in one
  round trip (LLM reply → Bulbul TTS audio → Saarika STT transcript), plus
  wiring the identical pipeline into `agent.py::build_session`.
- **CHECK:** `tests/test_m1_voice_loop.py` — 1 passed; standalone run printed
  the transcript/reply/byte-count evidence in the M1 ledger row.
- **3 live-API corrections** (running beat reasoning — LOOP_PROMPT §6/§9.1):
  (a) `sarvam-m` → HTTP 400 *deprecated* → switched to `sarvam-30b`;
  (b) `anushka` speaker incompatible with bulbul:v3 → `priya`;
  (c) thinking-on emptied the reply (`completion_tokens=301, delta=None`) →
  `reasoning_effort=None` disables it (reply non-empty, 16 tokens).
- **Cross-check:** lesson #4 (empty-response dead air) — the thinking-mode
  empty reply is exactly that failure class; found & fixed at the source
  (disable reasoning) rather than papering with a TTS guard. Lesson #9 — STT
  proven with real synthesized audio, not a `user_input` injection that skips
  the STT path. **Decision:** logged in DECISIONS.md (2026-07-15 M1).

### Iteration 1 — M0 (scaffold) ✅
- **Attempted:** `uv` project (`pyproject.toml`, `[tool.uv] package=false`),
  `src/` layout (`config.py` frozen dataclass, `agent.py` AgentServer
  entrypoint wiring `sarvam.STT/LLM/TTS` into an `AgentSession`), README,
  DECISIONS, `.gitignore`.
- **LEARN (pre-code):** verified the LiveKit Sarvam plugin + Sarvam model IDs
  against current docs/source (plugin 1.6.5) — recorded in DECISIONS.md before
  writing any Sarvam call (LOOP_PROMPT §5, guardrail #3).
- **CHECK:** `uv sync` OK; `ruff check` clean; `uv run src/agent.py --help`
  EXIT=0; config import OK. All recorded in the M0 ledger row.
- **Cross-check:** scaffold — no matching igna-voice failure mode (no prior-art
  risk).

### Iteration 0 — bootstrap
- Created LOOP_PROMPT.md, PROGRESS.md, .env.example.
- Loop not yet started. First real iteration begins at NEXT above.

---

## Blockers awaiting the user

<!-- Move a criterion here (and mark BLOCKED above) when only the user can
     unblock it: missing API keys, paid seats, cloud credentials, or a Sarvam
     capability that does not exist. State exactly what is needed. -->

- _(none yet — populate if M1/M9 hit missing SARVAM_API_KEY / LANGSMITH_API_KEY)_
