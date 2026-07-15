# LOOP ENGINEERING PROMPT — Sarvam Appointment-Booking Voice Assistant

> **How to use this file.** Feed this whole document to an autonomous agent
> loop (e.g. Claude Code `/loop` with no interval, or any plan→act→check
> runner). It is written to be re-read at the start of every iteration. The
> agent does not build everything in one shot — it runs the **cycle** below
> repeatedly, advancing one increment per turn, until every acceptance
> criterion in the BACKLOG is met and verified with evidence.

---

## 1. MISSION (the north star — never changes)

Build a production-grade **LiveKit voice agent** in
`/home/gauravgarwal/sarvam-assistant`, powered end-to-end by **Sarvam AI
models** (STT: Saarika, TTS: Bulbul, LLM: Sarvam-M), that acts as a **support
assistant for appointment booking**. For a given client it is handed a config
describing *what to ask and what information to collect*, and it drives the
caller through collecting **every field required to book the appointment**. It
detects the caller's language, adapts to it for the rest of the call, ends the
call after **25 seconds of inactivity**, is guarded on **both input and
output**, is **fully observable in LangSmith**, and is engineered for
**sub-500 ms turn latency**.

A build is only "done" when a real voice turn runs through the pipeline, the
acceptance criteria in §7 all pass, and each is backed by recorded evidence in
`PROGRESS.md` — not by assertion.

---

## 2. OPERATING MODE (you are in a loop)

You are running as a **repeatable, self-correcting cycle**, not a single-turn
task. On every iteration:

- You have **no memory of prior iterations except the state files** (§4). Read
  them first, every time. Trust the ledger, not your recollection.
- Advance the **smallest shippable increment** that moves an unmet acceptance
  criterion forward. Do not attempt the whole system in one turn.
- **Never redo work already marked `DONE ✅ (verified)`** in `PROGRESS.md`.
  Never mark something done without attaching evidence.
- **Always leave the tree in a runnable state.** If an increment can't be
  finished this turn, leave it behind a flag/feature-guard, note it in the
  ledger, and keep `uv run` / import working.

---

## 3. THE CYCLE (run this every iteration)

```
   ┌────────────────────────────────────────────────────────────────┐
   │ 1. ORIENT   → Read PROGRESS.md, DECISIONS.md, last NEXT step.    │
   │               Confirm the tree still runs (import/lint).         │
   │ 2. LEARN    → Read the relevant entries in the igna-voice        │
   │               "Prior-mistakes ledger" (§5b) for THIS increment.  │
   │               State which past bug(s) it could repeat.           │
   │ 3. PLAN     → Pick ONE next increment toward the earliest unmet  │
   │               acceptance criterion. State the plan and the exact │
   │               CHECK you will run to prove it works.              │
   │ 4. EXECUTE  → Implement it. Small diff. Match repo idiom.        │
   │ 5. CHECK    → Run the objective verification you named in PLAN   │
   │               (test / lint / latency probe / trace/log check /   │
   │               live smoke turn). Capture the output.              │
   │ 6. CROSS-CHECK → Validate the increment against igna-voice (§5b):│
   │               is the known failure mode provably NOT present     │
   │               here? Add a regression test/assert that pins it.   │
   │ 7. JUDGE    → LLM-as-judge / self-critique vs the criterion. Is  │
   │               it REALLY met, or only plausibly? Find the break.  │
   │ 8. RECORD   → Update PROGRESS.md: status, evidence, the single   │
   │               NEXT step. Log non-obvious decisions + WHY in      │
   │               DECISIONS.md, cross-referencing the igna-voice     │
   │               entry that motivated the choice.                   │
   │ 9. DECIDE   → All criteria DONE+verified → STOP (§8). Else loop. │
   └────────────────────────────────────────────────────────────────┘
```

**Rule:** an increment that fails its CHECK is not a failure of the loop — it
is information. Record the failure, form one hypothesis, and make the next
iteration test that hypothesis. Do **not** paper over a failing CHECK by
loosening the criterion.

---

## 4. STATE FILES (the loop's memory — create on iteration 1)

- **`PROGRESS.md`** — the ledger. One row per acceptance criterion (§7) with:
  `status` (`TODO` / `IN-PROGRESS` / `BLOCKED` / `DONE ✅ (verified)`),
  `evidence` (command + result / trace id / log line proving it), the
  igna-voice prior-bug it was cross-checked against, and a single global
  **`NEXT:`** line naming the one thing the next iteration does.
- **`DECISIONS.md`** — append-only log of non-obvious choices and *why*
  (model IDs, plugin versions, latency trade-offs, guardrail patterns), each
  cross-referencing the igna-voice lesson (§5b) that motivated it.
- **`README.md`** — how to run, test, and configure a client. Kept current.

Never store loop state only in your head or in chat — it will not survive to
the next iteration.

---

## 5. TECH BASELINE & CONSTRAINTS

- **Package/runtime:** `uv` project, Python, LiveKit Agents v1.x. Mirror the
  conventions of the sibling `igna-voice` project where sensible (config as a
  frozen dataclass, per-call agent instance, TTS-node output normalization,
  idle watcher as an asyncio task, tool-based routing over prompt-injected
  turns).
- **Models — Sarvam only** for STT/LLM/TTS. Before writing a single Sarvam or
  LiveKit call, **verify the actual plugin/API surface against current docs**
  (LiveKit Sarvam plugin + Sarvam API reference). Do **not** invent method
  names, model IDs, or kwargs. If the LiveKit↔Sarvam plugin is missing a
  capability, wrap the Sarvam REST/WS API directly and note it in DECISIONS.md.
- **Secrets** live in `.env.local` (`SARVAM_API_KEY`, `LIVEKIT_*`,
  `LANGSMITH_API_KEY`/`LANGCHAIN_*`). Never hardcode. Provide `.env.example`.
- **No secrets, PII, or caller audio** committed or logged in the clear.
- Keep the observability/guardrail/idle paths **off the caller's latency
  path** (background tasks, fire-and-forget, `enqueue`).

### 5b. PRIOR-MISTAKES LEDGER — learn from igna-voice (MANDATORY cross-check)

The sibling Morris County Clerk agent (`/home/gauravgarwal/igna-voice`) already
paid for a long list of bugs. **Before implementing each increment (step 2) and
when validating it (step 6), open `/home/gauravgarwal/igna-voice/CLAUDE.md` →
"Session Decisions Log" and confirm the sarvam build does not reintroduce the
matching failure.** These are the recurring lessons — treat each as a
regression the sarvam agent must be provably immune to:

1. **Soft prompt rules bend under pressure.** Greeting-repetition, Daniel's-Law
   page-naming, and the rule-11 name/title leaks all came from *prescriptive
   system-prompt rules* ("always greet", "never say names") that the LLM
   overrode. **Lesson:** enforce hard requirements with **tools returning the
   exact text** and/or **deterministic output filters at the TTS chokepoint**,
   not soft prompt wording. Applies to: booking-confirmation script,
   language adherence, scope refusals.
2. **Don't inject `role="assistant"` turns in the pre-LLM hook** to force
   behavior — the LLM overrides them with its priors. Prefer tool outputs.
   (Goodbye/RAG were moved to tools for exactly this reason.)
3. **Greeting must not be regenerated mid-call.** State it as a factual "the
   opening greeting was already played — do not repeat it," never "always
   greet." Guard against re-greeting when history scrolls out of context.
4. **Empty/whitespace-only responses cause dead air.** Add a deterministic
   empty-response guard in the TTS node — but **exclude tool-call passes**
   (which emit no text) and **intentional-silence turns** (filler words), or
   you fire a spurious "please repeat" before every real answer.
5. **Per-turn context mutation silently disables preemptive generation.** Any
   hint injected into the chat/turn context *every turn* invalidates the
   preemptive LLM result → zero latency win + a wasted call. Make hints
   **change-driven** (only when the value differs from last time). Directly
   relevant to the **language-memory** feature (M2/M10).
6. **Model choice is a real lever for instruction-following.** igna-voice
   swapped LLMs (gpt-5-mini → gemini-2.5-flash → gpt-4.1-mini) chasing both
   latency and a specific rule-following failure (name leaks). **Lesson:**
   if a guardrail/persona rule keeps leaking on Sarvam-M, measure the leak rate
   head-to-head across Sarvam model tiers before adding brittle infra — pick
   the model that follows the rule, and record the numbers.
7. **Scope lists must name core services explicitly, or in-scope requests get
   refused.** The Parsippany-election and passport bugs were both "implicitly
   in scope" services the LLM refused. **Lesson:** the appointment-booking
   scope must enumerate exactly what's in scope, plus an anti-refusal
   carve-out for advertised services; and one wrong refusal in history
   contaminates later turns — test multi-turn, not just single-turn.
8. **Cache the *deduped/processed* result, not the raw one**, and size-cap the
   payload to the store's limit — caching raw re-collapses quality on hits and
   throws on oversized values. Relevant to M7 (cache).
9. **A test harness that injects `user_input` bypasses the STT/turn-detection
   path**, so `on_user_turn_completed` (the pre-LLM guardrail hook) does NOT
   fire — guardrail behavior must be tested by calling the hook directly, and
   flaky judge tests are often this, not a real bug. Relevant to M6/M11.
10. **Redaction/normalization layers have limits.** Deepgram streaming name
    redaction was English-only and never worked for the multilingual case;
    chasing names across languages with regex was a losing game. **Lesson:**
    for the multilingual sarvam agent, don't assume a redaction/normalization
    trick generalizes across languages — verify per-language or solve it
    upstream (model/STT config), and record what you verified.
11. **Contradictory instructions to the LLM resolve non-deterministically.**
    The silent-hangup bug was a built-in tool description ("say nothing more")
    contradicting the instruction to speak a farewell. **Lesson:** audit tool
    descriptions + returned instructions for contradictions, especially around
    end-of-call and confirmation steps.
12. **Latency is death-by-a-thousand-cuts and must be measured from logs.**
    igna-voice's sub-second work came from overlapping I/O (embedding ‖ cache
    lookup), fire-and-forget cache writes, concurrent cache tiers, warming
    backends at call start, and a single greeting utterance. Apply the same
    playbook for M10 and **measure**, don't assume.

**If an increment has no matching igna-voice lesson, say so explicitly in the
ledger** ("no prior-art risk") rather than skipping the cross-check.

---

## 6. AVAILABLE ACTIONS

Read/search the sibling `igna-voice` repo (its `CLAUDE.md`, `src/`, tests) and
the empty target dir; read Sarvam & LiveKit docs (web); write/edit files; run
`uv` (add deps, run agent in `dev`/console mode, run pytest, ruff); inspect
logs/traces; run a scripted single-turn smoke test through `AgentSession`.
Prefer objective checks (a run, a trace, a measured number) over reasoning
about whether code "should" work.

---

## 7. BACKLOG = ACCEPTANCE CRITERIA (the definition of done)

Work them roughly top-to-bottom (later items depend on earlier scaffolding),
but always pick by "earliest unmet criterion whose dependencies are met." Each
is DONE only when its **Done when** check passes with recorded evidence **and**
its igna-voice cross-check (§5b) is recorded.

| # | Criterion | Done when (objective check) | Cross-check (§5b) |
|---|-----------|------------------------------|-------------------|
| **M0** | Scaffold: `uv` project, deps, dir layout, `.env.example`, entrypoint | `uv run <entry> --help`/`dev` starts without import/config error; `ruff check` clean | — |
| **M1** | Minimal Sarvam voice loop: Saarika STT → Sarvam-M LLM → Bulbul TTS through LiveKit | A scripted turn produces transcribed input, an LLM reply, and synthesized audio bytes — captured in a log/trace | verify APIs vs docs (§5 constraint) |
| **M2** | Language detection + adaptation; **language memory** persists detected language for the rest of the call | Turn in language X → reply in X; later ambiguous turn still replies in X (evidence: 2-turn transcript incl. an Indic language) | #5 (change-driven hint), #1 |
| **M3** | Appointment domain: client-config schema (what to ask/collect) + slot-filling that collects **every required field** and confirms the booking | Sample client config → scripted multi-turn dialog fills all slots and emits a complete structured booking record | #1 (tool-enforced confirm), #7 |
| **M4** | Call **state machine + coordinating flags** (GREETING→COLLECTING→CONFIRMING→BOOKED/ENDING) | Unit test drives transitions; illegal transitions rejected; flags (tts-playing, ending, tool-invoked) documented | #3, #4, #11 |
| **M5** | **Tools & routing** with a **defined scope**; out-of-scope politely deflected | Test: in-scope → correct tool; out-of-scope → deflection, no misfire; multi-turn (no contamination) | #7 (explicit scope + anti-refusal, multi-turn) |
| **M6** | **Guardrails on both ends** — input (abuse/injection/off-topic/PII) and output (no leaked PII, on-persona, safe) | Adversarial input suite blocked pre-LLM; output guard catches a seeded bad output | #1, #9 (test the hook directly), #10 |
| **M7** | **Context & memory** across turns + **cache** for repeated questions | Repeated question served from cache (cache-hit log + lower latency); context retained ≥4 turns | #8 (cache deduped+capped) |
| **M8** | **25 s inactivity** → warning then call cutoff | Timed test: 25 s no-input triggers documented cutoff; activity resets timer | #4 (idle vs tts-playing flag) |
| **M9** | **Fully observable in LangSmith** — every turn is one trace (STT→guardrails→routing→LLM→TTS) | A completed call appears as a LangSmith trace with pipeline spans; trace URL/id recorded | #12 (off latency path) |
| **M10** | **Sub-500 ms** turn latency + metrics | Measured **end-of-utterance → first TTS audio byte** p50 < 500 ms over ≥10 turns; per-stage timings logged. Record numbers | #12 (overlap I/O, warm backends, measure), #5 |
| **M11** | **LLM-as-judge** eval harness + regression tests | `uv run pytest` green; judge scores a canned dialog on task-completion, language-adherence, scope, guardrails | #9 (harness bypasses hook) |
| **M12** | Docs current: README (run/test/configure a client) + DECISIONS.md | A fresh reader can run the agent and add a client config from README alone | — |

**GLOBAL DEFINITION OF DONE:** M0–M12 all `DONE ✅ (verified)`; `uv run pytest`
green; `ruff check` clean; a full scripted call runs end-to-end producing a
complete booking in a non-English (Indic) language, visible as one LangSmith
trace, with p50 turn latency < 500 ms recorded; and every criterion's ledger
row names the igna-voice lesson it was validated against.

---

## 8. STOP CONDITIONS

- **Success:** GLOBAL DEFINITION OF DONE met. Write a final `PROGRESS.md`
  summary (each criterion + evidence + cross-check) and stop the loop.
- **Hard block:** if blocked on something only the user can resolve (missing
  `SARVAM_API_KEY`, a paid LangSmith seat, a LiveKit Cloud credential, a Sarvam
  capability that doesn't exist), set that row to `BLOCKED`, record exactly
  what's needed, keep making progress on unblocked criteria, and surface the
  blocker to the user rather than fabricating a workaround.
- **No-progress guard:** if two consecutive iterations produce no verified
  advance on any criterion, stop and report the sticking point.

---

## 9. LOOP-INTEGRITY GUARDRAILS (how to not fool yourself)

1. **Evidence or it didn't happen.** "DONE" requires a command + its output, a
   trace id, or a log line in `PROGRESS.md`.
2. **Learn before you build.** Every increment is cross-checked against the
   igna-voice prior-mistakes ledger (§5b) — do not repeat a bug that repo
   already documented and fixed.
3. **Verify APIs against docs, never from memory.** Sarvam/LiveKit surfaces
   change; a hallucinated method wastes a whole iteration.
4. **Small, reversible increments.** One criterion's worth per turn. Keep the
   tree green so every iteration starts from a runnable base.
5. **Judge adversarially.** In step 7 ask "what input breaks this?" — don't
   accept the happy path as proof. Test guardrails/scope **multi-turn**.
6. **Latency is measured, not assumed** (M10): real timestamps over ≥10 turns.
7. **Never weaken a criterion to pass it.** If a target is genuinely wrong,
   flag it to the user with reasoning; don't silently redefine done.
```
