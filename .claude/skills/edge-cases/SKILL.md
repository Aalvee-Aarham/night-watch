---
name: edge-cases
description: Derive hidden-test edge cases from SPEC.md and RULES.md and write them as Hurl tests. Use once the public tests exist and whenever a rule changes. Costs no LLM tokens beyond writing the tests.
---

# /edge-cases

For EACH rule in RULES.md, walk the checklist and write a Hurl test for every line that applies. One file per resource: `tests/hurl/edge_<resource>.hurl`.

## Checklist
**Body**: empty body; `{}`; `[]`; `null`; broken JSON (`{"a":`); wrong or missing Content-Type; unknown extra fields; each required field missing (one at a time); each field `null`; each field wrong type (`"5"` for a number, `5` for a string, `true`, object, array); `5.5` / `5.0` where an int is expected; negative, zero, 2^63; strings: empty, spaces only, padded, 10k chars, emoji / RTL / combining marks, quotes, newlines.
**Boundaries**: every limit L in the spec → test L-1, L, L+1.
**Paths**: unknown id; malformed id (`abc`, `-1`, `0`, `1.5`, huge, bad uuid); trailing slash; double slash; URL-encoded chars; case differences.
**Methods/routes**: wrong method on every route (405); unknown route (404); HEAD / OPTIONS.
**Query**: missing, empty, repeated, wrong type, `limit=0`, `limit=-1`, page past the end, unknown params, sort by unknown field, sort ties (stable order), filter case sensitivity.
**State**: create → get → update → get; duplicate create (409?); delete then get / delete again; update a missing item; PUT twice; list order after mutations; derived totals and counters.
**Numbers**: money (0.1 + 0.2), rounding mode (half-up vs banker's), integer division, percentages, `5` vs `5.0` in responses.
**Time**: timezones, ISO formats, leap day, DST, start > end, expiry exactly at "now".
**Concurrency**: N parallel creates of the same unique key (exactly one 201); N parallel buys of the last item (exactly `stock` succeed); parallel increments.
**Auth** (if in spec): missing / malformed / expired / wrong-scheme token, 401 vs 403, header-name case.
**Robustness**: a valid request still works after a burst of invalid ones; no 5xx anywhere; no stack traces or Rust type names in bodies; 1000 sequential and 200 concurrent requests within the time limit.

## Hurl pattern
```
POST {{host}}/demo/items
Content-Type: application/json
{"name": 5, "qty": 1}
HTTP 400
[Asserts]
header "Content-Type" contains "application/json"
jsonpath "$.error" isString
```
Run all: `bash scripts/check.sh`. Run one file against a live server: `hurl --test --jobs 1 --variable host=http://localhost:18080 tests/hurl/edge_x.hurl`.

## Rules
- Every test traces to a RULES.md line or a general HTTP/JSON norm. Where the spec is silent, assert only `status < 500` and a JSON error body (`HTTP *` then `[Asserts]` `status < 500`). Never invent a specific status.
- A failing test means either an implementation bug or a wrong test. Check SPEC.md before changing the code.
