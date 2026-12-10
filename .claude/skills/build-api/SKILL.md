---
name: build-api
description: Runbook for the Night Watch fraud-rule API (RUET CSE Fest 2K27 Mission 01). Use when implementing, changing or debugging any part of api/ - validation, ordering, ledger, features, rule compiler or LLM gateway. Maps the problem statement to the modules, the tests to the tools, and the pipeline to the run order.
---

# /build-api — Night Watch build runbook

This service is **not** a CRUD API. It is a **stateful streaming rule engine**: the grader
streams banking nights to `POST /decide` and grades every field of every reply. Generic
CRUD advice does not apply — there is no pagination, no auth, no PUT/DELETE, no list endpoint.

## The two documents (the spec is a PDF, not `SPEC.md`)

| Doc | File | What it fixes |
|---|---|---|
| PS | `problem_set/Night_Watch_Problem_Statement.pdf` | endpoints, envelopes, event types, PS §7 validation, PS §8.4 error codes, PS §10 bank mechanics |
| RL | `problem_set/Night_Watch_Rule_Language.pdf` | the fact/feature table, RL §1.4 operators, RL §1.7 rule-text phrasing |

`RULES.md` in the repo root is our **interpretation** of those PDFs, numbered R1–R25.
It is the working contract. When you change behaviour, change `RULES.md` first, then the code.
Re-read the PDFs only when `RULES.md` is silent or ambiguous.

## Module map (there is no `models.rs` and no `logic.rs`)

| File | Owns | Rules |
|---|---|---|
| `api/src/validate.rs` | envelope + per-type field validation → `MALFORMED_JSON` / `MISSING_FIELD` / `INVALID_FIELD` / `UNKNOWN_TYPE` | R3–R6 |
| `api/src/routes.rs` | `/health`, `/decide`, `/debug/compile`; per-night buffer, gap timer, duplicates, journal | R1, R2, R10–R15 |
| `api/src/night.rs` | the bank: balances, holds, freezes, hold capacity, analyst verdicts, decision pipeline | R16–R22 |
| `api/src/engine.rs` | every fact and the 49 features; strictly typed operators | R23–R25 |
| `api/src/compiler.rs` | English rule text → condition tree; ensemble + cache | R15 |
| `api/src/fallback.rs` | deterministic LLM-free parser; returns `None` when unsure | R15 |
| `api/src/llm.rs` | OpenAI-compatible client: lanes, key rotation, 429 cooldown | — |
| `api/src/error.rs` | the ONLY place that shapes an error body | — |

**Do not add `models.rs`/`logic.rs`.** Logic lives in `night.rs` and `engine.rs`; a handler
in `routes.rs` must stay thin (parse → lock → pure call → respond).

## The pipeline (this is the order the grader sees)

```
validate.rs → routes.rs (per-night seq ordering) → night.rs (ledger) → engine.rs (facts/features/rules)
                                                   └──→ compiler.rs → llm.rs → Groq / Gemini
```

Nothing downstream of `routes.rs` may re-validate. Nothing upstream may decide.

## Run order for a change

1. **Read `RULES.md`** for the rule you are touching. If it does not cover your case, add an
   `## Assumptions` entry first, then implement it.
2. **Write the failing check.** `cargo test` for pure logic; `tools/replay.py` for a whole night;
   `tools/stress.py` for ordering and races; `tools/compile_probe.py` for a rule text.
3. **Implement** in the module that owns the rule (table above).
4. **Re-run the checks.** `bash scripts/check.sh` runs the whole local gate.
5. **Update `RULES.md`** if the behaviour changed, and the README if an endpoint did.

## The four test suites (there are no Hurl files in this repo)

| Suite | Command | Proves |
|---|---|---|
| Night replay | `py -3 tools/replay.py problem_set/Night_Watch_Night_0.json tests/nights/*.json` | every graded field of a whole night, against the official expectations |
| Ordering & races | `py -3 tools/stress.py` | gap timeout, STALE_SEQ, PAYLOAD_MISMATCH, duplicate-of-pending, 30-way rush, parallel-night isolation |
| Rule compiler | `py -3 tools/compile_probe.py` | a rule text compiles to the right tree |
| Unit | `cargo test --manifest-path api/Cargo.toml` | pure functions: 48 hand-computed ledger facts, compiler canonicalization |

`tools/replay.py` grades exactly five fields: `decision`, `reason_codes`, `matched_rules`,
`actions`, `balance_after`. A change that keeps those five correct can still break the spec —
`facts` and `explanation` are not graded but the spec requires them.

## Traps that cost marks in this service

- **Validation order is fixed**: JSON parse → required/type → value rules → session exists →
  account exists. A body with two errors must return the *first* one's code, not the harshest.
- **400, never 422.** PS §8.4 says 422 is never the expected answer (R15).
- **An invalid (400) event changes nothing and does not take its seq's turn** (R9). A common
  bug is letting a 400 event release a held seq.
- **Taka is an integer.** Never `f64`. Use `checked_add`/`checked_sub`; overflow must not wrap
  silently in release builds.
- **`HashMap` iteration order is random.** Any list you return must be sorted (`BTreeMap` or
  an explicit `sort_by`). `matched_rules` order is rule-evaluation order — sort by
  `(priority asc, id asc by codepoint)`, never by hash order.
- **Facts are typed.** `contains_any` compares after NFC + lower-casing. Every operator except
  `is_missing` is **false** on a missing or null fact, including `neq` and `not_in` (R25).
- **Windows are inclusive on both ends**: `[t−W·60, t]`. "Current also counts" applies only to
  the six features the RL table names: `agents_90m`, `card_max_120m`, `cp_senders_30m`,
  `senders_15m`, `senders_to_cp_60m`, `out_sum_30m_inc` (R24).
- **A rule that fails to compile is skipped, not an error** (R15). It retries in the background
  and is picked up as soon as it compiles. Never let a compile failure become a 5xx.

## LLM work is only ever translation

The LLM translates a rule text into a condition tree, once per unique text. It never decides
a transaction. Everything else is deterministic Rust.

- Call it only through `crate::llm::llm().ask(system, user).await` (cache, coalescing, deadline,
  fallback chain). See `/llm-gateway`.
- Dev and tests run with `LLM_MODE=replay` — it reads `llm_cache.jsonl` and never touches the
  network. Never put a live call in a loop or a test.
- Hard-code phrase matching as the **only** interpreter is non-compliant. That is what
  `api/src/fallback.rs` is for: a last-resort parser for the strict RL §1.7 shapes, used only
  when every LLM lane fails. It returns `None` when unsure, because a wrong tree is worse than
  a skipped rule.

## Deploy early, redeploy often

`/azure-deploy` → `bash scripts/smoke.sh <public-url>` → `/verify-api` → freeze.
The service must be **up and unchanged** from now until the deadline. A service that is asleep
or restarting scores zero, so `/health` must answer fast and cold.
