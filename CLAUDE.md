# Hackathon API builder

The user pastes a problem statement that defines an HTTP/JSON API. Build it, test it, deploy it.
The grader only sees HTTP: public + hidden tests check exact field names, status codes, error bodies, edge cases and response time. The deployment must stay online and **unchanged** until finalists are announced (14 Dec 2026, 10:00 PM). Downtime or post-deadline changes score zero.

**New session? Read `HANDOFF.md` first. Spec pasted → run `/build-api`, then `/verify-api` until every gate is green.**

## Layout
- `problem_set/*.pdf` — the Problem Statement and the Rule Language. **The source of truth** (they are PDFs, not `SPEC.md`).
- `RULES.md` — our numbered interpretation of those PDFs (`R1`–`R25`) plus an `## Assumptions` list. The working contract.
- `api/` — Rust/axum service. `validate.rs` (field validation), `routes.rs` (HTTP + per-night ordering), `night.rs` (the bank: balances, holds, freezes), `engine.rs` (facts, features, operators), `compiler.rs` + `fallback.rs` (rule text → condition tree), `llm.rs` (LLM lanes), `error.rs` (the only place that shapes an error body).
- `tests/nights/*.json` — night files for `tools/replay.py`. `tests/rules_corpus.jsonl` — 93 rule texts with their expected trees, the compiler's golden set.
- `tools/` — `replay.py` (night replay, diffs the 5 graded fields), `stress.py` (ordering, idempotency, races), `compile_probe.py` (rule text → tree).
- `api/src/llm.rs` — LLM gateway (cache, coalescing, fallback chain, deadline, record/replay). See `/llm-gateway`.
- `scripts/` — `check.sh` (fmt, clippy, tests, build, run server, replay + stress + compile probe), `fuzz.py` (mutation fuzzer, $0), `smoke.sh <url>`, `build-linux.sh`, `deploy-azure.sh`, `freeze.sh`, `dataset_scout.py`, `env.sh`.
- `.claude/skills/` — `build-api`, `verify-api` (the hidden-test hunt: edge cases decide the winner), `rust-axum` (read before writing Rust and on any compile error), `edge-cases`, `llm-gateway`, `azure-deploy`, `dataset-scout`. `.claude/agents/` — `adversary`, `spec-auditor`.
- `research_notes/` and `reports/` — background research (Dec 2026). Grep them, don't read them whole.

## Lessons from past graded API events (Code Samurai 2024, BUP/BUET CSE Fest 2026, Rinha de Backend)
- Graders check the status code first, then exact keys, types and wrappers. List order and tie-breaks are strict. Error messages may need to be exact strings that include request values.
- Most lost points came from services that didn't start or were sleeping, data races and CPU starvation, not from algorithms. `/health` must answer fast from boot, and the state starts empty.
- Specs contradict themselves: when they do, log the choice in RULES.md Assumptions and pick the reading the examples use.
- LLM-graded tasks: the LLM interprets, deterministic code validates and computes. Hard-coded phrase matching as the only interpreter can be ruled non-compliant.

## Rules that decide the score
1. Names, types, status codes and messages come from SPEC.md character for character. Never "improve" them. No extra response fields the spec doesn't show.
2. Every error path returns the spec's error JSON: bad JSON, wrong content type, wrong types, unknown route (404), wrong method (405), panics (500). Use `ApiJson` / `ApiPath` / `ApiQuery`, never bare `axum::Json/Path/Query` (their rejections are plain text).
3. No panics on request data (`unwrap`, indexing). No blocking calls in handlers (`std::fs`, sleeps, CPU loops go to `spawn_blocking`). Never hold a lock across `.await`.
4. Validation order unless the spec says otherwise: JSON parse → required fields/types → value rules → resource exists → state conflict.
5. Money = integer minor units or decimal, never `f64`. Timestamps = UTC RFC 3339. Integers serialize as `5`, not `5.0`.
6. Check-then-act on shared state inside ONE lock scope (double booking, overdraft, duplicate keys, ID assignment).
7. LLM calls go only through `api/src/llm.rs` (cache, coalescing, fallback, deadline). Dev and tests run with `LLM_MODE=replay`: no live calls in loops or tests.
8. Deploy the template within the first 30 minutes (`/azure-deploy`), then redeploy as you go. Run `scripts/smoke.sh <public-url>` after each deploy.
9. After the deadline (`.frozen` exists): NEVER deploy, restart, or change app settings. That scores zero.

## Token discipline
Work in the main session. Subagents only for `adversary` and `spec-auditor` (the user's global settings force subagents to Haiku). Read files narrowly, don't re-read after editing, keep command output short.

## Toolchain (Windows 11, Git Bash)
Rust 1.100 (MSVC) + cargo-zigbuild/zig (Linux cross-compile), hurl, oha, uv, py (`py -3`; `python` is the Microsoft Store stub), node, gh, az (Azure for Students; needs `az login` with MFA), go (spare), docker (optional, only for the Container Apps fallback). Tools installed after a shell started are not on its PATH, so scripts run `source scripts/env.sh`.
