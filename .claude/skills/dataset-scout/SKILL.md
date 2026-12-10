---
name: dataset-scout
description: Grow and maintain the golden set for the Night Watch rule compiler - tests/rules_corpus.jsonl. Use when adding a rule phrasing to the prompt, when the compiler misses a phrasing, or when a provider lane changes. Not a public-dataset hunt.
---

# /dataset-scout — the rules corpus is the golden set

There is no public dataset for this task. The graded behaviour is **translating an English
risk rule into a condition tree**, so the golden set is a corpus of rule texts with their
expected trees: `tests/rules_corpus.jsonl`.

## Where it lives

| Thing | Path |
|---|---|
| the corpus | `tests/rules_corpus.jsonl` — one JSON object per line |
| the live probe | `py -3 tools/compile_probe.py` — prints each text and its compiled tree |
| the prompt | `api/src/prompt.txt` — the keyword table and RL §1.7 phrasing conventions |
| the canonicalizer | `api/src/compiler.rs` — flattens `all`/`any`, unwraps single-child groups, sorts children |
| the deterministic fallback | `api/src/fallback.rs` — last resort when every LLM lane fails |

## The corpus format

```json
{"text": "<the English rule>", "expected": {"when": {...}, "then": {"decision": "...", "reason": "...", "freeze": true}, "stop": true}, "tags": ["..."]}
```

`expected.when` is a tree of `{"fact": "...", "op": "...", "value": ...}` leaves grouped under
`all` / `any`. `expected.then` carries `decision` (`APPROVE`/`HOLD`/`DECLINE`), `reason`
(e.g. `ACCOUNT_TAKEOVER`, `MULE_ACTIVITY`, `CARD_TESTING`, `SOCIAL_ENGINEERING_SCAM`,
`DORMANT_REACTIVATION`, `NONE`), `freeze` (bool) and `stop` (bool).

## How to score a corpus against a server

Compare the **canonicalized** tree on both sides. The canonicalization already exists in
`api/src/compiler.rs` — reuse it rather than writing a second one, otherwise the two drift and
every rule looks like a mismatch.

```
py -3 tools/compile_probe.py            # prints text -> tree for the built-in probe list
```

To score the whole corpus, POST each `text` to `/debug/compile` and diff the canonicalized
`when` / `then` / `stop`. Keep that as a script under `tools/` so `scripts/check.sh` can run
it.

## Growing it

Add a row whenever you change the prompt, add a phrasing, or find a rule text the compiler
gets wrong:

1. Take the failing text (from the probe output, from `reports/`, from a grader night).
2. Get the **correct** tree from the RL §1.7 phrasing rules — read the PDF, do not guess.
3. Append the row, then re-run the probe and the corpus score.

Cover at least these shapes, because each is a different RL §1.7 convention:

- `all` / `any` / nested `any` inside `all`
- outcome words: "approve it", "hold it for the analysts", "decline it"
- reason words: "as an account takeover", "as mule activity", "as card testing",
  "as a social engineering scam", "as a dormant reactivation", "with no fraud reason"
- modifiers: "freeze the account", "don't check any further rules" (`stop: true`),
  "keep checking the rest" (`stop: false`)
- boundaries: "X or more", "X or less", "at least X", "less than X", "more than X"
- "ignoring case", "the number of different ...", "including this one" / "counting this one
  if it qualifies" / "before this one" / "in the last N minutes"
- empty lists: "one of an empty list of values, which is never true", "all of an empty list
  of conditions, which is always true"
- type-named values: "the amount equals the string \"7000\"", "whether this is ... equals the
  number 1"
- negation: "is not the case that either ... or ...", "is something other than \"BD\""
- Bengali and quoted text: `"পুরস্কার"`, `"BD"`, `"7000"`

## Cost control

- Dev, tests and `scripts/check.sh` run with `LLM_MODE=replay`: the service reads
  `llm_cache.jsonl` and makes **no** network call. Never put a live call in a loop.
- Record once: `LLM_MODE=record` with real keys, run the corpus, then commit
  `llm_cache.jsonl`. **Re-record only when the prompt changes** — a changed prompt is a new
  cache key, and every old key becomes dead weight.
- Prod ships with the cache preloaded (`scripts/build-linux.sh` copies `llm_cache.jsonl` into
  the zip), so a cold start needs no LLM call.

## Not a dataset hunt

Do not search Hugging Face for this. There is no public corpus of "English fraud rules with
the expected condition tree for this exact RL dialect". The corpus in the repo **is** the
golden set, and the grader's rule texts are the only other source.

Sampled or external text is for tests only. Never load it into the service.
