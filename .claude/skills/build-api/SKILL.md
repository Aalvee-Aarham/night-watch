---
name: build-api
description: Use when the user pastes a hackathon problem statement or API spec. Runs the whole pipeline - spec capture, rules, tests, Rust implementation, verification, load test, Azure deploy, freeze.
---

# /build-api — pasted spec → deployed API

Budget 4 h. Follow the order. Deploy early.

## 0. Capture (≤10 min)
1. Save the pasted text to `SPEC.md` verbatim.
2. Write `RULES.md`: one line per testable statement, e.g. `R7: POST /orders qty<=0 → 400 {"error":"invalid quantity"}`. Cover every endpoint, field (name, type, required, nullable), status code, error body, ordering/pagination rule, limit and time limit. Guesses go under `## Assumptions`; take the most literal reading.
3. Set `shape()` and `VALIDATION_STATUS` in `api/src/error.rs` from the spec's error format (400 vs 422).

## 1. Skeleton deploy (by minute 30)
Deploy the untouched template with `/azure-deploy`. Only `/health` matters yet. Quota, region and policy errors on student subscriptions must surface now, not at hour 3.

## 2. Tests first
- Spec examples → `tests/hurl/public_NN_<name>.hurl`, verbatim (method, path, headers, body, status, JSON).
- `/edge-cases` → `tests/hurl/edge_*.hurl`, one rule at a time.

## 3. Implement
- Delete the `demo` routes and `tests/hurl/demo.hurl`. Real models go in `models.rs`, handlers in `routes.rs`.
- Run `scripts/check.sh` after each endpoint and fix failures before moving on.
- Spec silent or ambiguous → most literal reading, logged under RULES.md Assumptions. Don't stop to ask the user unless the spec contradicts itself.

## 4. Break it: `/verify-api` (all gates green, repeat after every fix)
- Gates: coverage map → exact public tests → rule edge tests → `scripts/fuzz.py` on every body endpoint → oha race tests → `adversary` agent → load → deployed URL → final sweep.
- Optional: write `openapi.yaml` from RULES.md, then `uvx schemathesis run openapi.yaml --url http://localhost:18080` (finds 5xx and schema drift).
- ML/NLP/text content in the spec → `/dataset-scout` for a golden set.

## 5. Speed
`oha -z 15s -c 100 --no-tui http://localhost:18080/<path>` (POST: add `-m POST -H 'Content-Type: application/json' -d '{...}'`). p99 must sit far below the spec's time limit at 10× expected load. Usual fixes: no lock across `.await`, precompute, cache, don't clone big values.

## 6. Ship
`/azure-deploy` → `scripts/smoke.sh <public-url>` green → `spec-auditor` once → freeze (see `/azure-deploy`).
