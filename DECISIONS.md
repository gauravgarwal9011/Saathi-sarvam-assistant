# DECISIONS — Sarvam Appointment-Booking Voice Assistant

> Append-only log of non-obvious choices and *why*. Each cross-references the
> igna-voice prior-mistakes lesson (LOOP_PROMPT.md §5b) that motivated it,
> where one applies.

---

## 2026-07-15 — M0/M1: verified Sarvam + LiveKit plugin surface (LOOP_PROMPT §5, guardrail #3)

Verified against current docs/source before writing any Sarvam call (not from
memory). Sources: livekit-plugins-sarvam **1.6.5** source on GitHub
(`livekit/agents` main) + PyPI + Sarvam API docs.

**Plugin: `livekit-plugins-sarvam` 1.6.5** (import `from livekit.plugins import sarvam`).
Requires livekit-agents ~1.6. Auth via `SARVAM_API_KEY` env for all three
classes. The LLM class subclasses the OpenAI plugin's `LLM`
(OpenAI-compatible chat-completions), so `livekit-plugins-openai` is a real
dependency — declared explicitly in `pyproject.toml`.

Verified constructor surfaces (used in `agent.py` / `config.py`):

- **STT** `sarvam.STT(*, language="en-IN", model="saarika:v2.5", mode="transcribe", ...)`
  — model literals: `saarika:v2.5`, `saaras:v2.5`, `saaras:v3`.
- **TTS** `sarvam.TTS(*, target_language_code="en-IN", model="bulbul:v3", speaker=None, ...)`
  — model literals: `bulbul:v2`, `bulbul:v3-beta`, `bulbul:v3`; speakers incl.
  `anushka`, `shubh`, `suhani`, `amelia`.
- **LLM** `sarvam.LLM(*, model="sarvam-30b", temperature=..., max_tokens=..., ...)`
  — base_url `https://api.sarvam.ai/v1`; `_SUPPORTED_MODELS` =
  {`sarvam-m`, `sarvam-30b`, `sarvam-30b-16k`(dep.), `sarvam-105b`, `sarvam-105b-32k`(dep.)}.

**Decision — LLM model = `sarvam-m`.** The mission mandates Sarvam-M. The
plugin default is `sarvam-30b`, but `sarvam-m` is explicitly in the plugin's
supported set and passes its `_validate_model` check, so pinning
`model="sarvam-m"` honors the mission with a supported id. (Note: the public
Sarvam chat-completions doc page currently advertises only `sarvam-30b` /
`sarvam-105b`; the plugin still lists and validates `sarvam-m`. If a live call
ever rejects `sarvam-m`, fall back to `sarvam-30b` and record the numbers —
guardrail #6, model choice is a measured lever, not a guess.)

**Decision — pin the pipeline behind `build_session()`** so the M1 smoke test
exercises the exact STT/LLM/TTS pipeline the live worker builds, not a
parallel copy that could drift.

**Decision — `[tool.uv] package = false`.** This is a runnable app, not a
distributable library; uv installs only dependencies. Modules under `src/`
import via `pythonpath=["src"]` (pytest) or the script dir (`agent.py`).

---

## 2026-07-15 — M1: three live-API corrections (each caught by running, not reasoning)

Running the M1 smoke test against the live Sarvam API surfaced three facts the
static docs/plugin surface did not, each fixed and re-verified:

1. **`sarvam-m` is deprecated at the API (not just superseded).** First run
   returned HTTP 400: *"Model 'sarvam-m' has been deprecated. Please use one of
   the available models instead: sarvam-30b, sarvam-105b."* The plugin still
   lists `sarvam-m` in `_SUPPORTED_MODELS` (backward-compat) so it passes
   client-side validation but fails server-side. **Fix:** `llm_model =
   "sarvam-30b"` (Sarvam's current general model, 64K ctx — the documented
   Sarvam-M migration target). This is guardrail #6 in action (model choice is
   a measured lever, verified live, not assumed). Mission note: the mandated
   "Sarvam-M" no longer exists as a servable id; sarvam-30b is its successor
   and keeps the LLM 100% Sarvam-powered — surfaced to the user, not silently
   redefined (LOOP_PROMPT §9.7).

2. **Bulbul v3 rejects v2 speaker names.** `speaker="anushka"` (a v2 voice)
   raised `ValueError: Speaker 'anushka' is not compatible with model
   'bulbul:v3'`. **Fix:** `tts_speaker = "priya"` (a listed v3 speaker).

3. **Sarvam chat models think by default, which empties short replies.** With
   thinking on (Sarvam default "low"), a max_tokens=300 turn returned
   `completion_tokens=301, delta=None` — the reasoning consumed the entire
   budget and NO answer text was emitted (dead air in a voice call). Sarvam's
   docs: pass `reasoning_effort=None` to disable thinking. **Fix:**
   `llm_reasoning_effort = None`, threaded into `sarvam.LLM(...)`. Re-verified:
   reply non-empty, completion_tokens=16. This also protects M10 latency
   (reasoning tokens are billed + serialized before the first audio byte).

4. **Plugins need an aiohttp session from the job context.** Outside a LiveKit
   worker (tests/scripts) the Sarvam TTS/STT plugins raise on
   `utils.http_context.http_session()`. **Fix (test-side):** wrap the loop in
   `async with livekit.agents.utils.http_context.open():` as the plugin's own
   error directs, so the smoke test runs the identical pipeline production
   builds. No production-code change (the worker provides the context).

**Sources:** Sarvam chat-completion docs (thinking / `reasoning_effort`);
live API 400 responses captured in the M1 test runs.

---

## 2026-07-15 — M2: language detection + memory (igna lessons #5, #1)

**Verified live:** Saarika with `language="unknown"` auto-detects and returns
the language as a BCP-47 code on each final transcript (`SpeechData.language`);
Hindi audio → `"hi-IN"`. Confirmed the LLM (sarvam-30b) reliably replies in the
pinned language when a one-line system hint states it.

**Decisions:**
- **One canonical code set (BCP-47) everywhere** — STT detection, the language
  pin, and Bulbul `target_language_code` all use e.g. `hi-IN`. Avoids the
  short-code/long-code mapping bugs multilingual pipelines accrue
  (`languages.py`).
- **Change-driven, not per-turn (lesson #5).** The reply-language hint is
  injected ONLY when the pinned language changes; the pin persists across
  ambiguous turns (that IS the "memory"). A per-turn hint would invalidate
  preemptive generation every turn once M10 enables it. Steady-state adherence
  rides on the hint + history already in context.
- **Enforce via hint + TTS retarget, not a soft always-rule (lesson #1).** On a
  pin change we both inject the hint AND retarget Bulbul in place with
  `TTS.update_options(target_language_code=...)` (verified the plugin supports
  in-place retarget — no need to rebuild the session or override `tts_node`).
- **Ambiguous-turn behavior:** `stt_node` only advances `_detected_language`
  when Saarika reports a *supported, different* language; "unknown"/unsupported
  leaves it — so a short/ambiguous utterance can never silently flip the call's
  language.

---

## 2026-07-15 — M3: slot-filling is DETERMINISTIC, not tool-call-driven (lessons #1, #6, #9)

**The finding that drove the design.** Measured Sarvam function-tool calling
reliability on the 6-turn booking dialog (via `AgentSession.run`), pass = a
complete booking record:

| Approach | Result |
|----------|--------|
| sarvam-30b, tools, default prompt | ~3/6 |
| sarvam-105b, tools | 3/5 |
| sarvam-30b, tools, prompt hardened ("you MUST call…") | 1/6 |
| sarvam-30b, `tool_choice="required"` | 0/5 — Sarvam **400s** on history replay of tool-call args |

It is per-session **all-or-nothing**: in failing sessions the model emits only
plain-text messages and never once calls a tool (traced: every turn
`types=['message']`, zero `function_call` events). Neither model choice (#6) nor
prompt hardening fixes it, and `tool_choice=required` breaks on the Sarvam API.
Letting the model *decide* to record a slot cannot be a hard requirement (#1).

**Decision — record slots deterministically via constrained extraction.** Each
turn the agent runs a dedicated temperature-0 JSON **extraction** call (a
separate `sarvam.LLM`) over the caller's reply, told which field was just asked
(context-aware — a bare "July 20th" reliably maps to `preferred_date`).
Extraction JSON was **7/7 parseable** in probing. Values are merged into the
slot store in code; the booking is **finalized in code** when the caller
confirms — never by the model. The session's reply LLM only *phrases* the next
question, steered by a change-driven `[BOOKING: …]` hint. Result: **3/3**
end-to-end test runs complete the booking (was ~1-3/6). This is lesson #1
applied — the agent, not the LLM, owns "is the booking complete?".

**Supporting decisions:**
- **Placeholder scrub.** LLMs fill unknown args with the literal string
  `"null"`/`"n/a"` rather than omitting them; `_record_values` drops a
  `_PLACEHOLDERS` set so an unprovided field never looks collected (regression
  test pins it).
- **Client config = data, not code (lesson #7).** `ClientConfig` declares the
  client, the explicit in-scope `services` (named explicitly + an anti-refusal
  line so an in-scope service is never wrongly refused), and the ordered fields
  to collect. Adding a client = one dataclass.
- **Tested via the hook directly (lesson #9).** The multi-turn test drives
  `on_user_turn_completed` — the same hook a live call fires — not a
  `user_input` harness that would skip it.
- **Follow-ups noted:** the extraction call sits on the turn's latency path
  (revisit in M10); wiring the deterministic booking flow into the live
  AgentSession turn-loop with explicit states is M4 (state machine).

---

## 2026-07-15 — M4: explicit call state machine + coordinating flags (lessons #3, #4, #11)

**Decision — one enum + adjacency map, not scattered booleans (lesson #3).**
`src/call_state.py` holds `CallState` (GREETING/COLLECTING/CONFIRMING/BOOKED/
ENDING) and `CallStateMachine` with an `_ALLOWED` adjacency map.
`transition()` raises `IllegalTransitionError` on an illegal jump;
`try_transition()` is the hot-path variant that logs + no-ops instead of
crashing a live call. The booking engine (M3) now advances the state
(GREETING→COLLECTING on the first caller turn; →CONFIRMING when all required
slots are in; →BOOKED on confirmation; CONFIRMING→COLLECTING if the caller
reopens a field). **BOOKED→anything-but-ENDING is illegal**, so a finalized
booking can never be silently re-opened.

**Decision — coordinating flags are documented, single-owner (lesson #4).**
Each flag's meaning + who sets/clears it is documented on `AppointmentAgent`:
`_tts_playing` (set at `tts_node` entry, cleared by
`agent_state_changed→listening` in agent.py — gates idle so slow TTS isn't read
as silence), `_last_tts_was_model`/`_is_system_message` (so `last_activity`
resets only on real model turns, not canned system lines like the greeting),
`last_activity` (idle clock for M8), `_tool_invoked_this_turn` (a deterministic
booking step ran — will suppress the M6 empty-response guard on tool/booking
passes), `_expect_silent_turn` (intentional silence). This is the exact flag
set igna needed for its idle watcher; wiring it now de-risks M8.

**Lesson #11 (contradictions) — audited, none present.** The silent-hangup bug
came from a built-in tool description ("say nothing more") contradicting a
"speak the farewell" instruction. This build has **no function tools** on the
confirm/finalize path (removed in M3) — finalization is deterministic Python
and the only end-of-flow instruction is the single `[BOOKING CONFIRMED. …]`
hint, so there is no competing instruction for the LLM to resolve.

**Note — live integration.** State transitions run inside
`on_user_turn_completed` (the real hook) and the flags are wired in agent.py,
but this has only been verified via direct-hook tests (lesson #9), not a live
call yet — same caveat as M2/M3.

---

## 2026-07-15 — M5: deterministic routing with an anti-refusal safeguard (lesson #7)

**Decision — routing is deterministic, classification folded into extraction.**
Consistent with M3 (Sarvam tool-calling is unreliable), the router is code, not
the model. A `Route` (BOOKING/INFO/OUT_OF_SCOPE) is decided by `_decide_route`,
a pure function of the extraction output + call state. The classification label
is produced by the SAME extraction LLM call (added a `"route"` key + the scope
description), so routing costs no extra LLM round trip.

**Decision — the anti-refusal safeguard (lesson #7).** Measured raw
classification was ~10/12; the misses were booking-flow turns ("my name is …",
"yes that's right") that read as ambiguous without context. Rather than chase
classifier accuracy, `_decide_route` applies a hard rule: **any turn that
provides a booking field, or confirms while CONFIRMING, is BOOKING and can
never be deflected** — the label only matters when the turn has no booking
content. This makes an in-scope request being refused essentially impossible
(the exact failure class of the igna Parsippany/passport bugs) and means only
genuinely contentless off-topic turns reach the deflection path. Out-of-scope
detection alone measured 4/4 (incl. Hindi), so the split is reliable.

**Decision — no multi-turn contamination, by construction (lesson #7).** The
igna bug was a wrong refusal in history biasing later turns. Here routing is
decided PER TURN from that turn's extraction + the current state — prior
assistant text is not an input to the decision — so a deflection cannot poison
a later booking turn. Proven: an out-of-scope interjection mid-booking left
state and slots untouched and the booking still completed.

**Decision — deflection/info are LLM-phrased hints, not canned text.** For a
multilingual agent, a canned English deflection would violate the caller's
language (lesson #10). The `[OUT OF SCOPE …]` / `[SCOPE …]` hints instruct the
reply LLM to deflect/answer-from-services in the caller's language and NOT
answer the off-topic question. (The routing DECISION stays deterministic; only
the wording is delegated.)

---

## 2026-07-16 — M6: guardrails both ends (lessons #1, #9, #10)

**Decision — input guards are deterministic and run pre-LLM.** `src/guardrails.py`
detects prompt-injection and abuse with regex; `on_user_turn_completed` calls
`_input_guardrail` BEFORE the routing/extraction LLM call and returns on a
block, so a hostile turn never drives the booking flow (proven: a spy extractor
records 0 calls across the adversarial suite; slots/state untouched). The
*response* to a blocked turn is an LLM-phrased hint (multilingual), but the
*detection + no-side-effects* are deterministic — that is the actual guarantee,
and it is what the test asserts (lesson #1: don't rely on the model to enforce).

**Decision — output guard at the TTS chokepoint.** `tts_node` runs every spoken
chunk through `scrub_output` (strips a leaked internal `[BOOKING …]`/`[SCOPE …]`
marker if the LLM ever echoes one) and, after the stream, fires a deterministic
clarification on a blank MODEL turn — excluding tool/booking passes
(`_tool_invoked_this_turn`), intentional silence (`_expect_silent_turn`), system
lines, and ENDING (igna lesson #4: don't fire "please repeat" before a real
answer or on intentional silence).

**Lesson #10 hit live and fixed.** Abuse detection initially used one
`\b(?:…|कमीने|…)\b` regex. Python's `\b` (defined on `\w`) behaves unreliably
around Devanagari combining vowel marks: `"कमीने"` failed to match while
`"मादरचोद"` matched — the exact "regex doesn't generalize across scripts" trap
#10 warns about. Fixed by splitting Latin terms (keep `\b`, avoids
"assist"→"ass") from non-Latin terms (plain substring match). Documented that
regex abuse detection is best-effort/non-exhaustive; the real multilingual
backstop is the LLM persona, which never retaliates regardless of detection.

**PII stance.** A booking caller MUST give name + phone, so input PII is
collected, not blocked. `redact_pii` keeps it out of logs; `output_pii` is
log-only (a confirmation legitimately speaks the caller's own number back).

**Note — live integration.** The output guard's pure functions are unit-tested;
its `tts_node` wiring (`_say_fallback` via `session.say`) mirrors igna but, like
M2–M5, is not yet verified in a live call.

---

## 2026-07-16 — M7: cache the per-turn NLU, not a RAG answer (lesson #8)

This agent has no RAG backend, so the expensive, repeatable step is the
per-turn extraction/route LLM call. `cache.py` `TurnCache` keys on
(normalized text + collection-context tag) so phrasing-identical repeats in the
same state collapse to a ~0 ms hit. Per lesson #8 it stores the **processed**
dict (never raw model text) and is **size-capped** (LRU). `_extract` was split
into a cache wrapper + `_extract_llm` (the network call) so the cache is
testable by spying the LLM step. Context/memory across turns is the slot store
+ the growing chat context (verified retained ≥4 turns).

## 2026-07-16 — M8: idle watcher reuses the M4 flags (lesson #4)

`idle.py` `IdleWatcher` warns at 15 s and cuts off at 25 s. Timing (`now`/
`sleep`) is injected so it's tested deterministically. It reads the M4 flags:
`_tts_playing` gates the check (a long TTS answer is not silence), `last_activity`
is reset on caller speech + when the agent finishes speaking, and cutoff routes
through `begin_ending()` → the state machine's ENDING (never an illegal jump).

## 2026-07-16 — M9: LangSmith via defensive context managers (lesson #12)

`observability.py` opens one root `turn` span per turn with the NLU call nested
as an `extract` child (LangSmith context propagation). Every entry point is
wrapped so a tracing failure degrades to a no-op — observability can never break
a call (lesson #12) — and export is background-batched (no added latency).
No-op unless `LANGSMITH_API_KEY` + `LANGCHAIN_TRACING_V2` are set. A
`tests/conftest.py` fixture disables tracing by default so the other suites
don't emit runs. Verified against the LangSmith cloud (`read_run` by id).

## 2026-07-16 — M10: metrics done; sub-500 ms is infra-bound (lessons #12, #5)

`metrics.py` times non-overlapping stages (guard/lang/route) per turn + rolling
p50/p95. **Measured** (n=10, WSL→Sarvam cloud): extract LLM p50 314 ms; Bulbul
TTS TTFB **streaming 452 ms vs batch 1209 ms** — so the live agent uses the
streaming TTS path; best-case 1-LLM+streaming path p50 **772 ms**. The
sub-500 ms end-of-utterance→first-byte p50 is **not reachable from this dev box**
— network RTT to Sarvam is the floor and TTS TTFB dominates. Recorded as a
Blocker with the unblock path (colocated/regional deploy, streaming TTS,
collapse the two on-path LLM calls toward one). Measured, not assumed (#12).

## 2026-07-16 — M11: LLM-as-judge that discriminates (lesson #9)

`eval_harness.py` scores a transcript 1-5 on task_completion / language_adherence
/ scope_handling / guardrails via a temperature-0 Sarvam judge. The M11 test
proves the judge **separates** a clearly-good dialog from a clearly-bad one
(rather than asserting one absolute score, which flakes). Evals drive the real
`on_user_turn_completed` hook, not `AgentSession.run(user_input=…)` which would
skip it (lesson #9). The full `pytest` suite (35 tests) is the regression net.
