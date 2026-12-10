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

## Architecture diagrams

Rendered by GitHub from Mermaid. Every box traces to `api/src`, `RULES.md` or `scripts/`.

### 1. System architecture

```mermaid
flowchart LR
  G["Grader<br/>simulated banking nights"]
  subgraph HTTP["HTTP layer: axum on tokio"]
    R["Router<br/>/health, /decide, /debug/compile"]
    V["validate.rs<br/>exact 400 codes"]
  end
  subgraph CORE["Per-night core"]
    O["routes.rs<br/>seq buffer, gap timer, dedup"]
    N["night.rs<br/>ledger and decision pipeline"]
    E["engine.rs<br/>facts, 49 features, operators"]
  end
  subgraph RC["Rule compiler"]
    C["compiler.rs<br/>cache, ensemble vote, checks"]
    L["llm.rs<br/>lanes with rotated keys"]
  end
  subgraph EXT["LLM providers"]
    GQ["Groq<br/>gpt-oss-120b, qwen"]
    GM["Google Gemini<br/>3.5-flash, flash-lite"]
    AZ["Azure OpenAI<br/>(wired, not configured)"]
  end
  J[("Night journals<br/>nights/*.jsonl")]
  RCF[("Rule cache<br/>rules_cache.jsonl")]
  G -- "POST /decide" --> R
  R --> V
  V --> O
  R -- "/debug/compile" --> C
  O -- "events in seq order" --> N
  N --> E
  O -- "SESSION_START, RULES_UPDATE" --> C
  N -. "cached lookup" .-> C
  C --> L
  L --> GQ
  L --> GM
  L -. "optional" .-> AZ
  O -- "append each reply" --> J
  J -. "rebuild after restart" .-> O
  C -- "persist" --> RCF
```

### 2. Module layering and dependency direction

```mermaid
flowchart TB
  subgraph ENTRY["Entry"]
    MAIN["main.rs<br/>env file, bind port, serve"]
  end
  subgraph WEB["HTTP and ordering"]
    ROUTES["routes.rs<br/>handlers, seq buffer, journal"]
    ERR["error.rs<br/>error bodies"]
  end
  subgraph DOMAIN["Domain"]
    NIGHT["night.rs<br/>bank state, pipeline"]
    ENGINE["engine.rs<br/>features, rule evaluation"]
    VALID["validate.rs<br/>event parsing"]
  end
  subgraph COMP["Rule compilation"]
    COMPILER["compiler.rs<br/>English to condition tree"]
    PROMPT["prompt.txt<br/>keyword table, phrasing rules"]
    LLM["llm.rs<br/>OpenAI-compatible client"]
  end
  MAIN --> ROUTES
  MAIN -- "lane list, cache size" --> LLM
  ROUTES --> ERR
  ROUTES --> VALID
  ROUTES --> NIGHT
  ROUTES --> COMPILER
  NIGHT --> ENGINE
  NIGHT --> VALID
  NIGHT -- "cached rules" --> COMPILER
  COMPILER --> ENGINE
  COMPILER --> LLM
  COMPILER -- "include_str" --> PROMPT
  ENGINE --> VALID
```

### 3. Runtime sequence: out-of-order, duplicates and gap timeout

```mermaid
sequenceDiagram
  participant G as Grader
  participant R as routes.rs /decide
  participant N as Night (per-night lock)
  participant T as Gap timer
  G->>R: seq 3 (arrives early)
  R->>N: lock, seq 3 is ahead of next_seq 2
  N->>N: hold seq 3 in pending buffer
  R->>T: arm at oldest held + gap_timeout_ms
  G->>R: seq 2
  R->>N: lock, seq 2 is next
  N->>N: drain: process seq 2, then seq 3
  N-->>R: reply 2 and reply 3 (oneshot channels)
  R-->>G: 200 reply for seq 2
  R-->>G: 200 reply for seq 3
  G->>R: seq 2 again
  R->>N: already answered, same payload
  R-->>G: byte-identical stored reply
  alt a gap is never filled
    T->>N: oldest held waited 1500 ms
    N->>N: give up missing seq, process the held ones
    G->>R: late copy of the missing seq
    R-->>G: 409 STALE_SEQ
  end
```

### 4. Admission gate for POST /decide

```mermaid
flowchart TD
  A["POST /decide"] --> P{"Parses as JSON?"}
  P -- "no" --> E1["400 MALFORMED_JSON"]
  P -- "yes" --> V{"Fields valid?"}
  V -- "no" --> E2["400 MISSING_FIELD,<br/>INVALID_FIELD or UNKNOWN_TYPE"]
  V -- "yes" --> S{"SESSION_START?"}
  S -- "yes" --> SS["New night: compile ruleset, ACK<br/>Repeat: stored reply or 409"]
  S -- "no" --> K{"Night in memory?"}
  K -- "no" --> RJ{"Journal on disk?"}
  RJ -- "no" --> E3["400 UNKNOWN_SESSION"]
  RJ -- "yes" --> RB["Rebuild night from journal"]
  RB --> LK["Take per-night lock"]
  K -- "yes" --> LK
  LK --> UA{"Unknown account?"}
  UA -- "yes" --> E4["400 UNKNOWN_ACCOUNT"]
  UA -- "no" --> D{"Seq already answered?"}
  D -- "yes" --> SAME{"Same payload,<br/>ignoring received_at?"}
  SAME -- "yes" --> R1["Stored reply, byte-identical"]
  SAME -- "no" --> E5["409 PAYLOAD_MISMATCH"]
  D -- "no" --> ST{"Seq below next_seq?"}
  ST -- "yes" --> E6["409 STALE_SEQ"]
  ST -- "no" --> PD{"Same seq already held?"}
  PD -- "different payload" --> E5
  PD -- "same payload" --> W["Join its waiters"]
  PD -- "no" --> H["Hold in seq buffer<br/>RULES_UPDATE: prewarm compile"]
  H --> DR["Drain in order, arm gap timer"]
  W --> DR
  DR --> OUT{"Reply within 7.8 s?"}
  OUT -- "yes" --> OK["200 decision"]
  OUT -- "no" --> TO["503 TIMEOUT"]
```

### 5. Decision pipeline for one event (night.rs)

```mermaid
flowchart TD
  IN["Event, in seq order"] --> TY{"Event type?"}
  TY -- "SALARY_CREDIT,<br/>REMITTANCE_IN" --> MI["Credit balance<br/>APPROVE (also into frozen accounts)"]
  TY -- "ANALYST_VERDICT" --> AV["Close the referenced hold,<br/>FRAUD marks payee confirmed"]
  TY -- "other non-money" --> ACK["ACK"]
  AV --> ACK
  TY -- "TRANSFER, MFS_CASHOUT,<br/>CARD_TXN, BILL_PAY" --> FZ{"Account frozen?"}
  FZ -- "yes" --> D1["DECLINE ACCOUNT_FROZEN"]
  FZ -- "no" --> FU{"Available balance<br/>below amount?"}
  FU -- "yes" --> D2["DECLINE INSUFFICIENT_FUNDS"]
  FU -- "no" --> RU["Evaluate enabled rules in priority, id order<br/>a matched rule with stop ends evaluation"]
  RU --> M{"Any rule matched?"}
  M -- "no" --> DEF["Ruleset default decision"]
  M -- "yes" --> SEV["Most severe wins: DECLINE, HOLD, APPROVE<br/>reasons de-duplicated, NONE dropped"]
  DEF --> HC{"HOLD and this hour's<br/>hold capacity used up?"}
  SEV --> HC
  HC -- "yes" --> CAP["APPROVE HOLD_CAPACITY_EXCEEDED"]
  HC -- "no" --> FR{"DECLINE with freeze?"}
  CAP --> APPLY
  FR -- "yes" --> FA["Freeze account, add FREEZE action"]
  FR -- "no" --> APPLY{"Apply the decision"}
  FA --> APPLY
  APPLY -- "APPROVE" --> DEB["Debit, credit INTERNAL payee"]
  APPLY -- "HOLD" --> HOLD["Debit, open a hold"]
  APPLY -- "DECLINE" --> NOC["No balance change"]
```

### 6. Rule compiler: cache, ensemble and checks

```mermaid
flowchart TD
  T["Rule text from SESSION_START<br/>or RULES_UPDATE"] --> X{"Exact text cached?"}
  X -- "yes" --> DONE["Compiled rule"]
  X -- "no" --> TP{"Same sentence, only numbers<br/>or quoted values differ?"}
  TP -- "yes" --> RT["Retarget the cached tree<br/>(template hit, no LLM call)"]
  RT --> DONE
  TP -- "no" --> SF["Singleflight: one compile per text,<br/>other nights wait for it"]
  SF --> PAIR["Ask the next two available lanes in parallel"]
  PAIR --> CK["Check each answer: JSON shape, operators,<br/>decision and reason enums, no invented numbers,<br/>quoted literals kept, unknown concepts as unknown.*"]
  CK --> AG{"Two valid answers agree<br/>in canonical form?"}
  AG -- "yes" --> SAVE["Cache in memory,<br/>append to rules_cache.jsonl"]
  SAVE --> DONE
  AG -- "no" --> DL{"Lanes left and over 0.9 s<br/>before the 6.5 s deadline?"}
  DL -- "yes" --> PAIR
  DL -- "no" --> BEST{"Any valid answer?"}
  BEST -- "yes" --> HP["Use the highest-priority lane's answer"]
  HP --> SAVE
  BEST -- "no" --> SKIP["Rule stays in the set but never matches<br/>background retry after 2, 5, 15, 30 s"]
```

### 7. Lifecycle of a seq within a night

```mermaid
stateDiagram-v2
  [*] --> Expected
  Expected --> Processed: arrives on its turn
  Expected --> Held: arrives early
  Expected --> GivenUp: gap timeout while later seqs wait
  Held --> Processed: earlier gap filled or given up
  Processed --> Processed: same payload, stored reply
  Processed --> Processed: other payload, 409 PAYLOAD_MISMATCH
  GivenUp --> GivenUp: late copy, 409 STALE_SEQ
  Processed --> [*]
  GivenUp --> [*]
```

### 8. Lifecycle of a hold

```mermaid
stateDiagram-v2
  [*] --> Open: HOLD decision, amount debited from available balance
  Open --> Released: ANALYST_VERDICT FRAUD
  Open --> Captured: ANALYST_VERDICT LEGIT
  Released --> [*]: amount returned, payee marked confirmed fraud
  Captured --> [*]: stays debited, INTERNAL payee credited
```

### 9. Data model: per-night state and files on disk

```mermaid
erDiagram
  NIGHT {
    string sid
    int next_seq
    int cap
    duration gap
  }
  HOLD {
    string account
    int amount
    string credit_to
    bool open
  }
  HISTORY_EVENT {
    string ty
    int ts
    json raw
  }
  PENDING_EVENT {
    json key
    instant at
  }
  STORED_REPLY {
    json key
    int status
    json body
  }
  RULE {
    string id
    int priority
    bool enabled
    string text
  }
  COMPILED_RULE {
    json when
    string decision
    string reason
    bool freeze
    bool stop
  }
  JOURNAL_LINE {
    json raw
    int status
    json body
  }
  RULE_CACHE_LINE {
    string p
    string text
    json rule
  }
  NIGHT ||--o{ ACCOUNT_BALANCE : "bal"
  NIGHT ||--o{ FROZEN_ACCOUNT : "frozen"
  NIGHT ||--o{ HOLD : "holds by seq"
  NIGHT ||--o{ HOURLY_HOLD_COUNT : "hold_used per hour"
  NIGHT ||--o{ CONFIRMED_PAYEE : "confirmed"
  NIGHT ||--o{ HISTORY_EVENT : "hist"
  NIGHT ||--o{ PENDING_EVENT : "pending buffer"
  NIGHT ||--o{ STORED_REPLY : "done by seq"
  NIGHT ||--|| RULESET : "rules"
  RULESET ||--o{ RULE : "contains"
  RULE |o--o| COMPILED_RULE : "compiled from text"
  STORED_REPLY ||--|| JOURNAL_LINE : "appended as"
  COMPILED_RULE ||--o| RULE_CACHE_LINE : "persisted as"
```

### 10. Deployment

```mermaid
flowchart TB
  subgraph DEV["Developer machine, Windows 11"]
    SRC["Rust source, api/"]
    ZB["build-linux.sh<br/>cargo zigbuild, static glibc 2.17 binary"]
    ZIP["dist/api.zip"]
    FRZ["freeze.sh<br/>.frozen file, CanNotDelete lock"]
  end
  subgraph AZURE["Azure App Service, B1 Linux, Always On, Indonesia Central"]
    APP["api binary on port 8080"]
    SET["App settings<br/>RULES_CACHE, NIGHTS_DIR, LLM keys"]
    subgraph HOME["/home, persistent storage"]
      RCF[("rules_cache.jsonl")]
      J[("nights/*.jsonl")]
    end
  end
  GR["Grader"]
  LLMS["Groq and Gemini APIs"]
  SRC --> ZB
  ZB --> ZIP
  ZIP -- "deploy-azure.sh, zip deploy" --> APP
  SET -. "environment" .-> APP
  APP -- "read and append" --> RCF
  APP -- "read and append" --> J
  GR -- "HTTPS /health, /decide" --> APP
  APP -- "rule texts only" --> LLMS
  FRZ -. "blocks redeploys after the deadline" .-> APP
```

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
