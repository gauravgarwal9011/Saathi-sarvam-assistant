# PROGRESS — Sarvam Appointment-Booking Voice Assistant

> Loop ledger. Read this first every iteration (see LOOP_PROMPT.md §3–§4).
> A criterion is only `DONE ✅ (verified)` when `evidence` names a command +
> its output, a trace id, or a log line — and `cross-check` names the
> igna-voice lesson (LOOP_PROMPT.md §5b) it was validated against.

**NEXT:** All ledger criteria addressed. **M0–M9, M11, M12 are DONE ✅
(verified); M10 is BLOCKED** on a colocated/regional deployment for the
sub-500 ms latency target (per-stage metrics delivered + numbers recorded — see
Blockers). Remaining work is operator-side: deploy (`lk agent create` — needs
`livekit.toml`/`Dockerfile`, not yet generated) and a real live-call pass to
validate the pieces verified so far via direct-hook tests (M2–M9).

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
| M6 | Guardrails both ends (input + output) | DONE ✅ (verified) | `uv run pytest tests/test_m6_guardrails.py` → **5 passed** (full suite **22 passed**, ruff clean, `--help` EXIT=0). INPUT (pre-LLM, `src/guardrails.py`): injection 4/4 + abuse 4/4 (incl. Hindi `"तुम कमीने हो"`) detected, benign booking turns 0 false-positives; via hook the adversarial suite was **blocked before the extractor ran** (spy extractor calls=0, slots `{}`, state stayed GREETING, 4 abuse strikes, guard hint emitted), then a benign turn proceeded (extractor ran, →COLLECTING). OUTPUT: `scrub_output` stripped a seeded leaked `[BOOKING …]` marker; empty-model-turn guard `should_clarify` catches blank output but excludes tool/silent/system/ending passes; PII redaction for logs verified | #1 (deterministic detect + TTS-chokepoint scrub, not soft prompt rules), #9 (drove the hook directly; extractor stubbed), #10 (**hit the trap live** — Python `\b` failed on Devanagari `कमीने`; fixed with Latin-boundary + non-Latin-substring matching, documented that regex is best-effort and the LLM persona is the multilingual backstop) |
| M7 | Context & memory + cache for repeated questions | DONE ✅ (verified) | `uv run pytest tests/test_m7_context_cache.py` → **2 passed**. `src/cache.py` `TurnCache`: normalized-key dedupe (`"  What  Services? "`→`"what services?"`), LRU size-cap (max 3 → len 3 after 5 inserts), returns copies. Integration (LLM step spied): repeated question same context → **cache hit, `_extract_llm` NOT re-called** (`llm_calls==1`, `hits==1`), 2nd turn faster than 1st. Context/memory retained ≥4 turns: after 4 turns all earlier slots present `{service,full_name,phone_number,preferred_date}` | #8 (cache the **processed** dict not raw text; **size-capped** LRU; keyed by normalized text + collection-context tag) |
| M8 | 25s inactivity → warning → cutoff | DONE ✅ (verified) | `uv run pytest tests/test_m8_idle.py` → **3 passed**. `src/idle.py` `IdleWatcher` (injected clock). Timed run (warning=15s, timeout=25s, poll=5s): warning spoken at ~15s, then goodbye + `disconnect()` at ~25s, `call_ending=True`, state→ENDING. Gating: with `_tts_playing=True` the whole time, **no warning/cutoff** (silence-while-speaking ignored, #4). Reset: a caller turn (`on_user_turn_completed`) clears `idle_warned` and refreshes `last_activity` | #4 (idle check gated by `_tts_playing`; `last_activity` reset on caller speech + when agent finishes speaking) |
| M9 | Fully observable in LangSmith (one trace/turn) | DONE ✅ (verified) | `uv run pytest tests/test_m9_observability.py` → **4 passed incl. a live cloud check**. `src/observability.py`: enable predicate (key + `LANGCHAIN_TRACING_V2`), no-op when disabled. Agent opens **exactly one** root `turn` span per turn (spied: 1 call), with the NLU call nested as an `extract` child. **Cloud-verified:** built a turn→extract trace via the same helpers, `Client.read_run(id)` returned the root (`run_type=chain`, `name=turn`) and the child (`name=extract`, `parent_run_id==root`). Defensive wrapper → tracing can never break a turn; background-batched (#12 zero added latency) | #12 (one trace/turn, per-step outputs: route/state/language/slots; export off the call path) |
| M10 | Sub-500ms turn latency + per-stage metrics | BLOCKED (metrics ✅; sub-500ms infra-bound) | **Metrics DONE:** `uv run pytest tests/test_m10_latency.py` → **2 passed** (`TurnMetrics`/`LatencyStats` p50/p95; 10 agent turns each log per-stage guard/lang/route + total). **Measured** (`scripts/measure_latency.py`, n=10, WSL→Sarvam cloud): extract LLM p50 **314ms**, Bulbul TTS TTFB **streaming 452ms vs batch 1209ms**, best-case 1-LLM+streaming-TTS path p50 **772ms**; current 2-LLM+batch path ~1847ms. **Sub-500ms p50 NOT met here** — TTS TTFB dominates and network RTT to Sarvam's cloud is the floor. See Blockers | #12 (measured from logs, not assumed; streaming TTS is the 1209→452ms win), #5 |
| M11 | LLM-as-judge eval harness + regression tests | DONE ✅ (verified) | `uv run pytest` → **35 passed** (full regression net across M1–M11). `src/eval_harness.py` scores a transcript 1-5 on task_completion / language_adherence / scope_handling / guardrails via a Sarvam judge. `tests/test_m11_eval.py` → **2 passed**: judge **discriminates** a GOOD English booking (task_completion & scope ≥4) from a BAD dialog (Hindi caller answered in English + in-scope service refused → task/scope/language ≤2); live dialog driven through the real hook booked + judged task_completion ≥4 | #9 (evals drive the real `on_user_turn_completed` hook, not a `user_input` harness that skips it) |
| M12 | Docs current (README + DECISIONS.md) | DONE ✅ (verified) | README rewritten to current state: architecture (per-turn flow + all modules), full test table (M1–M11), env-var reference, observability + honest latency note, and a copy-paste "Add a client" `ClientConfig`. Corrected the Sarvam-M→sarvam-30b note. DECISIONS.md has an entry per milestone (M0–M11) with the *why*. A fresh reader can `cp .env.example .env.local` → `uv sync` → `uv run src/agent.py dev` and add a client from the README alone | — |

Status values: `TODO` / `IN-PROGRESS` / `BLOCKED` / `DONE ✅ (verified)`

---

## Iteration log

<!-- Append one short entry per iteration: what was attempted, the CHECK
     result, the cross-check finding, and the decision. Newest at top. -->

### Iteration 12 — M12 (docs current) ✅
- Rewrote README (architecture, full test table, env vars, latency note,
  add-a-client). DECISIONS.md has a per-milestone entry. No prior-art risk.

### Iteration 11 — M11 (LLM-as-judge eval harness) ✅
- `eval_harness.py` + `test_m11_eval.py`: judge discriminates good vs bad
  dialogs; live dialog judged task-complete. Full suite 35 passed. Cross-check
  #9 (evals drive the real hook). Decision in DECISIONS.md.

### Iteration 10 — M10 (latency metrics; sub-500ms BLOCKED) ✅/⛔
- `metrics.py` per-stage timing + p50/p95; `scripts/measure_latency.py`.
  Measured: extract 314ms, TTS TTFB stream 452ms/batch 1209ms, best path 772ms.
  Sub-500ms not reachable from this dev box (TTS TTFB + Sarvam RTT) → BLOCKED
  with unblock path recorded. Measured, not assumed (#12, #5).

### Iteration 9 — M9 (LangSmith observability) ✅
- `observability.py` one trace/turn (turn→extract), defensive no-op wrappers,
  disabled-by-default in tests via conftest. Cloud-verified via `read_run`.
  Cross-check #12. Decision in DECISIONS.md.

### Iteration 8 — M8 (idle watcher) ✅
- `idle.py` `IdleWatcher` (injected clock): 15s warning → 25s cutoff → ENDING;
  gated by `_tts_playing`; caller turn resets. Cross-check #4. Decision logged.

### Iteration 7b — M7 (context + cache) ✅
- `cache.py` `TurnCache` (normalized-key dedupe, LRU cap); `_extract` split into
  cache wrapper + `_extract_llm`. Repeated question → hit (no LLM); context
  retained ≥4 turns. Cross-check #8. Decision logged.

### Iteration 7 — M6 (guardrails both ends) ✅
- **Attempted:** `src/guardrails.py` — input (prompt-injection, abuse, PII
  redaction) + output (leaked-marker scrub, empty-response guard, PII report).
  Input guard runs pre-LLM in `on_user_turn_completed`; output scrub + empty
  guard wired into `tts_node` (fallback via `session.say`).
- **CHECK:** 5 M6 tests pass; full suite 22 passed. Adversarial suite blocked
  before the (stubbed/spied) extractor ran; seeded leaked marker scrubbed.
- **Lesson #10 hit live:** Python `\b` word boundaries failed on Devanagari
  (`कमीने` unmatched while `मादरचोद` matched) — split Latin (boundary) vs
  non-Latin (substring) matching; documented regex as best-effort with the LLM
  persona as the multilingual backstop.
- **Cross-check:** #1 (deterministic filter at the chokepoint), #9 (hook driven
  directly), #10 (script-generalization trap encountered + fixed). **Decision**
  logged in DECISIONS.md (2026-07-16 M6).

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

- **M10 sub-500ms p50** — the per-stage metrics are implemented, tested, and
  logged, but the **sub-500 ms end-of-utterance → first-TTS-byte p50 target is
  not reachable from this WSL dev box against Sarvam's cloud.** Measured
  (n=10): extract LLM 314ms, Bulbul streaming TTS TTFB 452ms → best-case
  ~772ms p50; the network RTT to Sarvam is the floor and TTS TTFB dominates.
  **What would unblock it:** a colocated / same-region production deployment
  (LiveKit workers near Sarvam's region), the streaming TTS path (already used
  by the live agent — 452ms vs 1209ms batch), and collapsing the on-path LLM
  calls (extraction + reply) toward one. Re-measure there before closing.
  igna hit sub-second the same way (colocated LiveKit Inference).
