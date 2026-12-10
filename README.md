# Night Watch: a real-time fraud rule engine (RUET CSE Fest 2K27, Mission 01)

**Live:** https://hackapi-0575530484.azurewebsites.net (`GET /health`, `POST /decide`)
**Stack:** Rust 1.100 · axum 0.8 · tokio. Deployed as a single static binary on Azure App Service (B1 Linux, Always On, Indonesia Central).
**Rule compiler:** Azure OpenAI `gpt-4.1-mini` as the primary model, voting with free Groq/Gemini models (`gpt-oss-120b`, `gemini-3.x-flash`, `qwen3.8-27b`), plus deterministic checks with a one-shot repair round and a persistent cache.

---

## 1. What the service does

The grader streams simulated banking nights to `POST /decide`. For each event the service:
1. validates it and returns an exact 400/409 error where needed;
2. puts it in its place in the night (out-of-order, duplicate, dropped and late deliveries are all handled);
3. keeps the bank's state: balances, holds, freezes, hold capacity, confirmed-fraud payees and full event history;
4. compiles the risk desk's **spoken English rules** into exact condition trees, then evaluates them;
5. returns the one correct response, with `decision`, `reason_codes`, `matched_rules`, `actions`, `balance_after`, `facts` and `explanation`.

Everything except reading the English is deterministic Rust. The LLM is only used to **translate** a rule text, once per unique text. Its output is checked and cached, and it is never asked to make a decision.

## 2. Architecture

```
HTTP (axum) ──► validate.rs ──► routes.rs (per-night ordering) ──► night.rs (ledger + pipeline) ──► engine.rs (facts, features, operators)
   400 codes      exact §8.4       seq buffer, gap timer,            frozen → funds → rules →          49 features, built-ins,
                  error codes      dup/mismatch/stale, journal       capacity → freeze → apply          strict typed operators
                                            │
                                            └──► compiler.rs ──► llm.rs (lanes × rotated keys) ──► Groq / Gemini / Azure OpenAI
                                                  ensemble vote, structural + hallucination checks, cache file
```

| File | Responsibility |
|---|---|
| `api/src/validate.rs` | Envelope and per-type field validation, mapped exactly to `MALFORMED_JSON` / `MISSING_FIELD` / `INVALID_FIELD` / `UNKNOWN_TYPE`. Hand-written strict timestamp and date parser (no chrono). |
| `api/src/routes.rs` | `/health`, `/decide`, `/debug/compile`. Per-night `tokio::Mutex`. A seq-ordered buffer with a oneshot channel per waiting request. Gap timer. Duplicate / `PAYLOAD_MISMATCH` / `STALE_SEQ`. `UNKNOWN_SESSION` / `UNKNOWN_ACCOUNT`. Append-only journal for restart recovery. |
| `api/src/night.rs` | The bank: available balances, holds (reserve / release / capture), hold capacity per Dhaka clock hour, freezes, INTERNAL credits, analyst verdicts, confirmed-fraud payees, the decision pipeline of PS §10.2, explanations. |
| `api/src/engine.rs` | Every fact in the keyword table: `event.*` paths, built-ins (`account.balance`, `txn.*`, `counterparty.*`) and all 49 `f.*` features, from one declarative spec table (event types, key, window, inclusive or not, filter, aggregate). Operators follow RL §1.4: strict types, missing values make a leaf false, NFC + lower-case `contains_any`. Evaluates rules in (priority, id) order with stop. |
| `api/src/compiler.rs` + `prompt.txt` | English → `{when, decision, reason, freeze, stop}`. See §3. |
| `api/src/llm.rs` | OpenAI-compatible client. A "lane" is one model with a pool of keys. Round-robin over keys; a 429 cools a key for 60 s; a 401/403/404 disables it for the day. |

### Ordering model (Out-of-order 12 marks, Idempotency 9 marks)
- Each night has `next_seq`, a `BTreeMap` of held events and a map of stored replies.
- A request whose seq isn't next is **held**: its HTTP request stays open until its turn.
- When the gap before it fills, everything that is now in order is processed in one pass, and each waiting request gets its own reply.
- **Gap timeout:** if the oldest held event has waited `gap_timeout_ms` (1500 ms), the missing seq(s) are given up and processing continues. A late copy of a given-up seq gets `409 STALE_SEQ`.
- **Duplicates** get the byte-identical stored reply, even if the rules changed since. The comparison ignores `received_at`. A different payload under the same seq gets `409 PAYLOAD_MISMATCH`.
- **Invalid events (400)** never enter the buffer, so they don't take their seq's turn.

### Concurrency and isolation (12 + 6 marks)
- One `tokio::Mutex` per night. Check-then-act on balances happens under that lock, in seq order, so a 30-request rush on one account resolves exactly as if it were sequential.
- Nights never share state. Many nights run in parallel on tokio's multi-threaded runtime.

### Restart safety
Every stored reply is appended to `/home/nights/<session>.jsonl` (Azure's persistent storage). If the process restarts mid-night, the first event for an unknown session rebuilds it from the journal: state is recomputed, and stored replies are reused verbatim for duplicates. Compiled rules also persist in `/home/rules_cache.jsonl`, so a restart needs no LLM calls. Tested by killing the server mid-night: the second half of the night still matched exactly.

## 3. The rule compiler (Facts 18 + Rule engine 14 + Taka 12 marks depend on it)
1. **Prompt** (`api/src/prompt.txt`): the full keyword table, with each feature's window, key and whether the current event counts; every phrasing convention of RL §1.7 (boundaries, `neq` vs `not`, empty lists, type-named values, enums in plain words, outcome words); the three official examples.
2. **Ensemble:**
   - **Primary model:** Azure OpenAI `gpt-4.1-mini`, a paid deployment (GlobalStandard, 200K tokens/min, 200 requests/min).
   - **Second voter:** a free model runs in parallel with it: Groq `gpt-oss-120b`, then the Gemini 3.x Flash family, then Qwen. There are 8 free lanes, and each rotates over a pool of keys.
   - Answers are canonicalised: nested `all`/`any` flattened, single-child groups unwrapped, children sorted.
   - If two answers agree, the answer is accepted. If they disagree, the next pair runs until the deadline, and then Azure's answer wins.
   - While Azure is rate limited, the server waits for Azure's `retry-after` when the deadline allows, or the free lanes carry on alone.
   - The Azure output cap is 1000 tokens, because Azure counts `max_tokens` against the per-minute budget up front.
3. **Hard checks** reject an answer if:
   - its JSON shape or an operator is invalid;
   - the decision or reason is not an allowed enum;
   - it contains a number that does not appear in the text (a hallucination);
   - a double-quoted literal from the text is missing from it.
4. **Soft checks + one repair round.** The model gets its own answer back with the exact problem when:
   - a fact is not in the keyword table;
   - a keyword's window is never mentioned in the text (a nearest-window guess);
   - a number in the text is unused.

   If the repair still fails, the answer is kept, and any wrong or unknown keyword becomes `unknown.*`, so a rule is never dropped over a soft issue. A unit test runs every hand-labelled corpus answer through the checks. All 233 pass unchanged, so the checks can't reject a correct answer.
5. **Unknown concepts** ("risk score", or a 50-minute window that doesn't exist) compile to `unknown.*` facts. These are always missing, as RL §1.6 item 5 requires. They are never approximated to the nearest keyword.
6. **Cache and singleflight:** each unique text is compiled once, even under concurrent nights, and persisted to disk. Out-of-order `RULES_UPDATE`s are pre-compiled on arrival.
7. **Never 422:** a rule that can't be compiled is skipped, retried in the background (2 s, 5 s, 15 s, 30 s), and picked up by the night the moment it compiles.

**Azure alone on the full 233-text corpus** (issue #2): 91.8% semantic accuracy before the soft checks. On the 49 hardest and sample lines, the soft checks with repair lifted it from 61% to 78%, with 0 compile failures.

Earlier, on 18 deliberately tricky texts: **18/18 correct**, the two main lanes agreed on 17, Qwen settled the 18th, and the p100 compile time was 3.7 s, under the 8 s limit. The full harness is in issue #2.

## 4. Scoring plan vs. what we built

| Dimension | Marks | How it's covered | Evidence |
|---|---|---|---|
| Facts & features | 18 | Table-driven features; strict null semantics; only facts read by enabled rules; `event.*` never echoed | `night::tests::features_by_hand`: 48 hand-computed facts, all equal |
| Rule engine | 14 | LLM ensemble + checks; priority/id ordering, stop, default, severity | `tools/compile_probe.py` 18/18; Night 0 |
| Concurrency | 12 | Per-night lock, seq-ordered processing | `tools/stress.py`: 30-way rush on one account gives exactly 10 approvals in seq order |
| Out-of-order | 12 | Held requests + gap timer + STALE_SEQ | stress: gap ≈ 1.5 s, late copy → 409 |
| Consequences (Taka) | 12 | Exact rules and pipeline; no extra fraud checks of our own (RL §1.7 tip) | follows the official rules exactly |
| Ledger | 10 | Available balance, reserve/release/capture, INTERNAL credits, money-in into a frozen account | `tests/nights/t01_ledger.json` (17 deliveries) |
| Idempotency | 9 | Stored replies, payload compare without `received_at` | stress + t01 duplicate |
| Validation | 7 | Exact codes per §8.4, invalid events don't take a turn | `scripts/fuzz.py`: 540 mutations, 0× 5xx |
| Isolation | 6 | State per session | stress: 8 parallel nights identical |

## 5. How to run and test

```bash
cd api && cargo run --release            # reads ../env for GROQ_API_KEYS / GEMINI_API_KEYS (comma-separated)
py -3 tools/replay.py problem_set/Night_Watch_Night_0.json tests/nights/*.json   # official-format replays
py -3 tools/stress.py                    # gap timeout, stale, dup, mismatch, 30-way rush, 8 parallel nights
py -3 tools/compile_probe.py             # tricky rule phrasings through /debug/compile
cd api && cargo test                     # validation, operators, canonical form, 48-fact feature test
```

Every test above also passes against the live Azure URL (pass it with `--url` or as an argument).

## 6. Deployment
- `scripts/build-linux.sh` cross-compiles a static glibc 2.17 Linux binary with cargo-zigbuild. No Docker is needed.
- `scripts/deploy-azure.sh` zip-deploys it to App Service B1 Linux with Always On. It sets `RULES_CACHE` and `NIGHTS_DIR` to `/home` and passes the LLM keys as app settings, which are never committed.
- **Freeze at 10:00 PM:** `scripts/freeze.sh` writes `.frozen` and adds a CanNotDelete lock, so no redeploys happen during the 48-hour evaluation.

## 7. Known risks and decisions
- **A1 (rule combining)**: when several rules match, the most severe decision wins (DECLINE > HOLD > APPROVE), and `reason_codes` lists the matched reasons in order, de-duplicated, with NONE dropped. The spec doesn't state this explicitly, and it's the only interpretation call that could move many checks. All interpretations are listed in `RULES.md`.
- **Free LLM quotas during the 48-hour window:** Groq gives 8k tokens per minute per key, and only 6 of 37 Gemini keys can use 2.5-flash (we use 3.5-flash, which all keys can). The cache means each unique text costs about two calls in total. Azure OpenAI (gpt-4.1-mini in japaneast) is now the primary lane. Its hard ceiling is about 44 brand-new rule texts per minute: a 3.4k-token prompt plus the 1000-token cap, against 200K TPM. Azure for Students allows only one 200K pool, and the other allowed regions don't offer the model. The cache, the template reuse and the free lanes cover anything above that.

## 8. AI tools used and credits (rulebook §3.1, §4.1)

**AI coding assistant:** [Claude Code](https://claude.com/claude-code) with Claude Opus 5.5, used by every team member to write code, tests and docs. Commits it co-wrote carry a `Co-Authored-By: Claude` line. Every member reviewed and can explain the code (rulebook §4.1).

**LLMs at runtime** (only to translate rule texts, never to decide; `api/src/llm.rs` `DEFAULT_LANES`), through their OpenAI-compatible APIs:
- Groq: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`
- Google Gemini: `gemini-3.5-flash`, `gemini-3.7-flash`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-flash-latest`
- Azure OpenAI `gpt-4.1-mini` (paid, japaneast): the primary lane; the free lanes above vote with it or take over while it is rate limited

**Open-source libraries (Rust, `api/Cargo.toml`):** axum, tokio, reqwest (rustls), tower-http, serde, serde_json, parking_lot, unicode-normalization, all under MIT and/or Apache-2.0.
**Test and ops tools:** Python 3 standard library only (`tools/`, `tests/`, `scripts/fuzz.py`); cargo-zigbuild + Zig (Linux cross-compile); Azure CLI; GitHub CLI.
**Data:** the problem set and Night 0 file from the organizers; every synthetic night and corpus line is written by us.
