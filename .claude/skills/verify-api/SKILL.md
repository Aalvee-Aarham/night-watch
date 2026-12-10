---
name: verify-api
description: The hidden-test hunt. Exhaustively verify the API against SPEC.md before every deploy and before freezing - exact-match public tests, rule-by-rule edge tests, mutation fuzzing, race tests, adversary agent, latency under load, and the deployed URL. Edge cases decide the winner; run this until every gate is green.
---

# /verify-api: prove it, don't assume it

Hidden tests are the public tests' siblings: same endpoints, nastier inputs. Every gate below must be GREEN. Each gate prints a one-line verdict into `VERIFY.md` (overwrite it each run) so the state is visible.

## Gate 0: spec coverage map (5 min, once per spec)
Build a table in VERIFY.md: `rule id | endpoint | test file:line | status`. A RULES.md line with no test is a hole. Fill the holes first: hidden tests are written from the same spec lines.

## Gate 1: public examples, byte-exact
`bash scripts/check.sh` runs every `tests/hurl/*.hurl`. The public tests must assert the **full** body, not just the status:
```
HTTP 201
[Asserts]
jsonpath "$" count == 3                 # exact key count: catches extra fields
jsonpath "$.id" isInteger               # type, not just value
jsonpath "$.price" == 12.5
jsonpath "$.items[0].name" == "pen"     # array order
header "Content-Type" contains "application/json"
```
For error responses, assert the exact message string when the spec gives one.

## Gate 2: rule-by-rule edge tests
Run `/edge-cases`: every RULES.md line × the checklist → `tests/hurl/edge_*.hurl`. Then the extras that usually separate the winners:
- **Validation order**: send a body with TWO errors (missing field AND invalid value, or invalid AND not-found). The status must follow the spec's precedence.
- **Boundaries exactly**: L-1, L, L+1 for every limit; also 0, the empty list, and a single element.
- **State machines**: every illegal transition (cancel twice, pay a cancelled order, use a deleted id) has its own test.
- **Derived values** after mutations: totals, counts, balances, `updated_at`, list order after insert/delete.
- **Idempotency**: repeat each PUT/DELETE; repeat each POST with the same unique key.
- **Read-your-write**: create → get → list → update → get → delete → get(404) → list.

## Gate 3: mutation fuzz (zero tokens)
For EVERY endpoint that takes a body, using a valid example from the spec:
```
py -3 scripts/fuzz.py --url http://localhost:18080/<path> --method POST --body '<valid json>'
```
It mutates every field (missing, null, wrong types, `"5"`, `5.0`, overflow, huge, unicode, empty) plus the body itself (empty, broken, array, wrong content-type, 2 MB). It fails on any 5xx, crash, non-JSON error or slow response.
**Then read its summary against the spec.** Every "missing" and "wrong type" result should show the spec's validation status. Any 201/200 on garbage is a bug unless the spec allows it. Fix, then re-run until clean and consistent.
Query endpoints: also try `?limit=-1`, `?limit=abc`, `?page=999999`, an unknown `sort`, and empty values by hand.

## Gate 4: races and consistency (Rinha 2024/2025: most entries were fined here)
```
# 50 simultaneous identical creates / buys / bookings
oha -n 50 -c 50 --no-tui -m POST -H 'Content-Type: application/json' -d '<body>' http://127.0.0.1:18080/<path>
```
Read the status-code distribution. A unique key gives exactly one 201 and 49 conflicts. Last stock S gives exactly S successes. Then GET the resource and check the totals add up (balance never negative, sold == stock, list length matches).

## Gate 5: adversary (independent eyes)
Spawn the `adversary` agent (it sees SPEC.md and RULES.md only, never the code). Fix every real failure. A test that contradicts SPEC.md gets deleted. Ambiguous items are logged under Assumptions.

## Gate 6: speed
`oha -z 20s -c 100 --no-tui <hottest endpoint>`, plus once with a POST body. p99 must be far below the spec's time limit (target < 100 ms locally). LLM endpoints: p95 with `LLM_MODE=live` must stay below the limit, and with all providers failing (`LLM_PROVIDERS=` empty) every response must still be a valid fallback, never a 5xx.

## Gate 7: deployed reality
After `/azure-deploy`:
- `bash scripts/smoke.sh https://<app>.azurewebsites.net`: the public suite against prod.
- `hurl --test --jobs 1 --variable host=https://<app>... tests/hurl/edge_*.hurl`: the edge suite against prod. Remember prod state persists between runs, so expect ID offsets.
- fuzz.py against one prod endpoint (catches proxy / body-limit / HTTPS differences).
- `/health` cold: restart once via `az webapp restart`. It must answer within the spec's readiness limit with empty state (BEFORE the deadline only).

## Gate 8: final sweep (before freeze)
- `rust-axum` section 7 anti-pattern grep over `api/src`.
- `spec-auditor` agent: every MISMATCH fixed or justified in Assumptions.
- VERIFY.md shows all gates GREEN, with the date and commit.

## Rules
- Never change a test to make it pass without quoting the SPEC line that proves the test wrong.
- A bug found in one endpoint → grep for the same pattern in all endpoints. Hidden tests hit every endpoint the same way.
- Where the spec is silent, choose the most common REST convention, and be consistent across endpoints.
