# Night Watch: a real-time fraud rule engine

**RUET CSE Fest 2K27 · Mission 01**

| | |
|---|---|
| **Live API** | https://hackapi-0575530484.azurewebsites.net (`GET /health`, `POST /decide`) |
| **Stack** | Rust 1.100 · axum 0.8 · tokio. One static Linux binary on Azure App Service (B1, Always On, Indonesia Central) |
| **Rule compiler** | Azure OpenAI `gpt-4.1-mini` as the primary model. Free Groq and Gemini models vote with it. Deterministic checks, one repair round, a persistent cache and a no-LLM fallback parser |
| **Proof** | 15/15 night replays · 11/11 stress scenarios · 225/225 adversary checks · 72/72 edge probes · 540 fuzz mutations with 0 server errors · restart mid-night recovers exactly |

## Contents
1. [What the service does](#1-what-the-service-does)
2. [Architecture at a glance](#2-architecture-at-a-glance)
3. [Why Rust](#3-why-rust)
4. [Repository structure](#4-repository-structure)
5. [How we built it: initial repo, skills, agents, plugins and hooks](#5-how-we-built-it-initial-repo-skills-agents-plugins-and-hooks)
6. [Our solutions, problem by problem](#6-our-solutions-problem-by-problem)
7. [Testing methods](#7-testing-methods)
8. [Demo console](#8-demo-console)
9. [Architecture diagrams (10 Mermaid diagrams)](#architecture-diagrams)
10. [The rule compiler in detail](#the-rule-compiler-in-detail), [scoring plan](#scoring-plan-vs-what-we-built), [run](#how-to-run-and-test), [deploy](#deployment), [risks](#known-risks-and-decisions), [credits](#ai-tools-used-and-credits-rulebook-31-41)

---

## 1. What the service does

The grader streams simulated banking nights to `POST /decide`, one event per request. For each event the service:

1. **validates** it and returns the exact 400 or 409 error body where needed;
2. **orders** it within its night: out-of-order, duplicate, dropped and late deliveries are all handled;
3. **keeps the bank's state**: balances, holds, freezes, hold capacity, confirmed-fraud payees and the full event history;
4. **compiles** the risk desk's rules, written in **spoken English**, into exact condition trees, and evaluates them;
5. **answers** with the one correct response: `decision`, `reason_codes`, `matched_rules`, `actions`, `balance_after`, `facts` and `explanation`.

> **Design rule:** everything except reading English is deterministic Rust. The LLM only **translates** a rule text, once per unique text. Its output is checked and cached, and the LLM is never asked to make a decision.

## 2. Architecture at a glance

```mermaid
flowchart LR
    G[Grader<br/>HTTP clients] -->|POST /decide| AX[axum router<br/>ApiJson extractors]
    AX --> V[validate.rs<br/>400 codes]
    V --> R[routes.rs<br/>per-night Mutex<br/>seq buffer + gap timer<br/>dup / mismatch / stale]
    R --> N[night.rs<br/>ledger + decision pipeline]
    N --> E[engine.rs<br/>49 features, built-ins,<br/>typed operators]
    R -->|RULES_UPDATE| C[compiler.rs<br/>cache → Azure → vote → checks → repair]
    C --> L[llm.rs<br/>lanes × key pools<br/>cooldowns, deadline]
    L --> AZ[(Azure OpenAI<br/>gpt-4.1-mini)]
    L --> FR[(Groq / Gemini<br/>free lanes)]
    C -.no LLM answer.-> FB[fallback.rs<br/>deterministic parser]
    R --> J[(journal<br/>/home/nights/*.jsonl)]
    C --> RC[(rules cache<br/>/home/rules_cache.jsonl)]
```

| File | Responsibility |
|---|---|
| `api/src/main.rs` | Boot: `/health` answers at once, state starts empty, tokio multi-threaded runtime. |
| `api/src/validate.rs` | Envelope and per-type field validation, mapped exactly to `MALFORMED_JSON` / `MISSING_FIELD` / `INVALID_FIELD` / `UNKNOWN_TYPE`. A hand-written strict timestamp and date parser (no chrono). |
| `api/src/error.rs` | The only place that shapes an error body, so every error path, including 404, 405 and panics, returns the spec's JSON. |
| `api/src/routes.rs` | `/health`, `/decide`, `/debug/compile`. Per-night `tokio::Mutex`. A seq-ordered buffer with a oneshot channel per waiting request. Gap timer. Duplicate / `PAYLOAD_MISMATCH` / `STALE_SEQ`. `UNKNOWN_SESSION` / `UNKNOWN_ACCOUNT`. Ordered background journal for restart recovery. |
| `api/src/night.rs` | The bank: available balances, holds (reserve, release, capture), hold capacity per Dhaka clock hour, freezes, INTERNAL credits, analyst verdicts, confirmed-fraud payees, the decision pipeline of PS §10.2, explanations. |
| `api/src/engine.rs` | Every fact in the keyword table: `event.*` paths, built-ins (`account.balance`, `txn.*`, `counterparty.*`) and all 49 `f.*` features, from one declarative spec table. Strictly typed operators (RL §1.4). |
| `api/src/compiler.rs` + `prompt.txt` | English → `{when, decision, reason, freeze, stop}`, explained [below](#the-rule-compiler-in-detail). |
| `api/src/llm.rs` | OpenAI-compatible client. A "lane" is one model with a pool of keys, with round-robin and per-key cooldowns. |
| `api/src/fallback.rs`, `fallback_facts.rs` | A deterministic English → tree parser, used only when every LLM lane fails: 93% precision on held-out texts. |

## 3. Why Rust

The score is decided by correctness under concurrency and by staying up, not by raw algorithms. Past graded API events (Code Samurai 2024, BUET CSE Fest, Rinha de Backend) lost most of their points to services that crashed, slept, raced or starved the CPU. Rust removes most of those failure modes at compile time:

| Risk the grader probes | What Rust and our stack give us |
|---|---|
| **Data races** in the 30-request rush on one account | The compiler forbids unsynchronised shared mutation. Shared night state can only be reached through `Arc<Mutex<Night>>`, so check-then-act on a balance happens under one lock. |
| **Crashes on hostile input** | No exceptions and no nulls. `Option`/`Result` force every missing field and bad type to be handled. We also ban `unwrap` and indexing on request data. |
| **Exact JSON** (`5`, not `5.0`; exact keys) | Money is `i64` minor units, never floats. serde serialises exactly what we build, with no extra fields. |
| **Holding requests open** while a seq gap fills | tokio tasks are cheap. Thousands of parked requests, each waiting on a oneshot channel, cost almost nothing. |
| **Response time and cold start** | A native binary with no GC pauses, warm in milliseconds. Local p50 is 3 ms and p99 130 ms per `/decide`. |
| **Deploy simplicity** | One static binary, cross-compiled from Windows with cargo-zigbuild, with no Docker and no runtime to install. |
| **Restart safety** | The deterministic state machine can be replayed from its journal to the same bytes. |

The cost was slower writing. AI pair-programming (Claude Code with a `rust-axum` skill and the rust-analyzer LSP plugin) closed most of that gap, and the compiler caught the mistakes the AI made.

## 4. Repository structure

```text
.
├── api/                      Rust service (the only thing deployed)
│   ├── Cargo.toml
│   └── src/
│       ├── main.rs           boot, router
│       ├── routes.rs         HTTP, per-night ordering, journal, restart recovery
│       ├── validate.rs       field validation (PS §7, §8.4)
│       ├── error.rs          the single error-body shaper
│       ├── night.rs          the bank: balances, holds, freezes, pipeline
│       ├── engine.rs         facts, 49 features, operators, rule evaluation
│       ├── compiler.rs       rule text → condition tree (cache, ensemble, checks, repair)
│       ├── prompt.txt        the compiler prompt (keyword table + RL §1.7 conventions)
│       ├── llm.rs            LLM lanes, key pools, cooldowns, deadlines
│       └── fallback*.rs      deterministic no-LLM parser
├── problem_set/              official PDFs + Night 0: the source of truth
├── RULES.md                  our numbered reading of the spec (R1–R25) + assumptions (A1–A10)
├── tests/
│   ├── nights/               14 hand-built night files (+ Night 0) with expected outputs
│   ├── rules_corpus.jsonl    321 rule texts with hand-labelled trees (compiler golden set)
│   ├── compiled_rules.jsonl  pre-compiled trees for the replay nights
│   ├── adversary_nights.py   225 black-box checks written from the spec only
│   └── hurl/                 HTTP-level contract tests
├── tools/                    replay.py, nightsim.py, stress.py, edge_probe.py, compile_*.py,
│                             make_nights.py, build_corpus.py, restart_test.sh
├── scripts/                  check.sh, fuzz.py, smoke.sh, build-linux.sh, deploy-azure.sh,
│                             freeze.sh, hook-*.sh, env.sh, dataset_scout.py
├── demo/                     local web console: replay nights, bursts, live responses
├── .claude/
│   ├── skills/               7 project skills (see §5)
│   ├── agents/               adversary, spec-auditor
│   └── settings.json         hooks + rust-analyzer LSP plugin
├── docs/                     freeze checklist, submission notes, video script
├── research_notes/, reports/ edge-case and prior-art research
├── CLAUDE.md, HANDOFF.md     instructions for the AI assistant and session handoff
└── ai_log.md, summary.md     AI usage log and team summary
```

## 5. How we built it: initial repo, skills, agents, plugins and hooks

### The initial repo (before the problem statement)
We prepared a **reusable "hackathon API builder" base** before the event, without knowing the problem. It held what every graded HTTP/JSON contest needs:
- an axum skeleton with `/health` answering from boot, and `ApiJson` / `ApiPath` / `ApiQuery` extractors whose rejections are JSON, never axum's plain text;
- a single `error.rs` for error bodies, including 404, 405 and panics;
- Azure deploy, smoke-test and freeze scripts, already deployed in the first 30 minutes;
- `CLAUDE.md` with the lessons from past graded events ("status code first, then exact keys", "no panics on request data", "check-then-act in one lock scope", "never redeploy after the deadline");
- the skills and agents below.

When the problem set arrived, we wrote `RULES.md` (our numbered interpretation) first, then built the service module by module against it.

### Claude Code skills (`.claude/skills/`)
Skills are runbooks that the AI assistant loads when a task matches. Each encodes how *this* repo must be worked on:

| Skill | What it enforces |
|---|---|
| `build-api` | Maps the problem statement to modules, tests to tools, and the run order of the pipeline. |
| `verify-api` | The hidden-test hunt: replay, ordering and race stress, validation-order matrix, ledger facts, feature windows, compiler accuracy, live URL. Run before every deploy. |
| `edge-cases` | Derives hidden-test edge cases from `RULES.md` and turns them into replay and stress checks. |
| `rust-axum` | Rust + axum 0.8 + serde rules: exact-JSON recipes, numeric safety, locking, and a compile-error protocol. |
| `llm-gateway` | What the LLM may and may not do, the ensemble vote, the fallback, and quota protection during a graded night. |
| `dataset-scout` | Grows and maintains the 321-line compiler golden set. |
| `azure-deploy` | Cross-compile, zip deploy, verify live, freeze, and fallbacks when Azure for Students blocks something. |

### Agents (`.claude/agents/`)
- **`adversary`**: an independent tester that reads only the spec and `RULES.md`, never the `api/` source, and writes tests to break the running API. Because it can't see the code, it can't inherit our blind spots. Its output became `tests/adversary_nights.py` (225 checks).
- **`spec-auditor`**: a read-only final audit of the implementation against the spec, run before freezing.

### Plugins and hooks (`.claude/settings.json`)
- **rust-analyzer LSP plugin**: gives the assistant real type information and diagnostics instead of guessing.
- **PostToolUse hook `hook-check.sh`**: after any edit to a `.rs` file, runs `cargo check` and feeds compile errors straight back to the assistant.
- **PreToolUse hook `hook-freeze.sh`**: once `.frozen` exists, blocks every deploy, restart, app-settings change and `git push`, so nobody (human or AI) can change the graded deployment after the deadline.

### Teamwork
Work was split into GitHub issues, one per teammate and branch: the rule corpus and accuracy harness (#2), the fallback parser (#4), the edge-case audit (#13), research on reference repos (#8), and the cache-append fix (#14). Each branch was reviewed, merged and re-tested against the full suite.

## 6. Our solutions, problem by problem

| Problem | Our solution |
|---|---|
| **Out-of-order delivery** | Each night has `next_seq`, a `BTreeMap` of held events, and a oneshot channel per waiting request. A held request's HTTP call stays open until its turn, then each waiting request gets its own reply. |
| **Dropped events** | Gap timeout: once the oldest held event has waited `gap_timeout_ms`, every missing seq below it is given up at once. A late copy gets `409 STALE_SEQ`. The timer pauses while a rules compile or a lock handover is in progress, so slowness on our side never turns into a false STALE. |
| **Duplicates** | Stored replies are returned byte-identical, even after a rules change. The comparison ignores `received_at`. A different payload under the same seq gets `409 PAYLOAD_MISMATCH`. |
| **30-request rush on one account** | One `tokio::Mutex` per night, with check-then-act on the balance under it, in seq order. It resolves exactly as if the requests were sequential. |
| **Isolation** | No shared state between nights. Many nights run in parallel on tokio's multi-threaded runtime. |
| **Ledger** | Available balance, holds (reserve, release, capture), INTERNAL credits to the payee, money-in even into a frozen account, analyst verdicts. |
| **Hold capacity** | Final HOLDs per Dhaka clock hour. Over capacity → `APPROVE ["HOLD_CAPACITY_EXCEEDED"]`, and `matched_rules` is kept. |
| **49 features** | One declarative spec table (event types, key, window, inclusive or not, filter, aggregate) instead of 49 hand-written functions. A missing key on the current event gives null, never 0. |
| **English rules → trees** | Exact cache → template cache → Azure alone → free lanes voting in pairs → deterministic fallback. Hard checks, soft checks, one repair round, and `unknown.*` for concepts with no keyword. |
| **Never 422** | A rule that fails to compile is skipped, retried in the background, and picked up as soon as it compiles. |
| **LLM rate limits** | Per-key cooldowns (`retry-after` on 429, 24 h on 401/403/404), immediate rotation to the next key, waiting for Azure only when the deadline allows, and 79 free keys behind it. |
| **Restarts** | Every stored reply goes to an ordered journal on `/home`. The first event of an unknown session rebuilds the night from it. Compiled rules persist too, so a restart needs no LLM calls. |
| **Freeze safety** | A deploy-script deadline check, the `.frozen` hook, and Azure resource locks (CanNotDelete on the group, ReadOnly on the app). |

## 7. Testing methods

We tested in layers, from pure functions up to the live URL. Every layer runs against a local build and the live Azure URL.

| Layer | Tool | What it proves | Result |
|---|---|---|---|
| Unit | `cargo test` | Validation, operators, canonical form, 48 hand-computed facts, compiler checks on all 321 corpus answers, fallback ratchet, whole-line cache writes | 10/10 |
| Night replay | `tools/replay.py`, `tools/nightsim.py` | Full nights in the official format, diffing the 5 graded fields | 15/15 nights, p99 130 ms |
| Ordering and races | `tools/stress.py` | Gap ≈ 1.5 s, late copy → 409, duplicates, mismatch, 30-way rush gives exactly 10 approvals, 8 parallel nights identical | 11/11 |
| Black-box adversary | `tests/adversary_nights.py` | Spec-only tests written without seeing our code | 225/225 |
| Edge probes | `tools/edge_probe.py` | 72 no-LLM checks from PS §5.1, §6, §7, §8.4 | 72/72 |
| Fuzzing | `scripts/fuzz.py` | 540 mutated requests: wrong types, missing fields, garbage JSON | 0 server errors |
| Compiler accuracy | `tools/compile_eval.py`, `compile_probe.py` | 321 hand-labelled rule texts | 91.8% semantic (Azure alone), 18/18 on the tricky set |
| No-LLM mode | all lanes off | The fallback parser alone compiles all 14 night rule sets | 15/15 nights |
| Restart | `tools/restart_test.sh` | Kill the server mid-night; the second half must still match | exact |
| Live | `scripts/smoke.sh <url>` | After every deploy | green |

`scripts/check.sh` runs fmt, clippy, the tests, the build, a local server, replay, stress and the compile probe in one go.

## 8. Demo console

`demo/` is a small local web console for showing the API working. It replays night files, fires bursts, and shows every response live.

```bash
node demo/serve.mjs                 # then open http://127.0.0.1:5173
TARGET=https://hackapi-0575530484.azurewebsites.net node demo/serve.mjs   # point it at the live API
```

The API has no CORS and stays unchanged, so `serve.mjs` proxies `/api/*` to it. Replays and bursts run in the proxy, because browsers cap a host at 6 open requests.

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

## The rule compiler in detail

*Facts (18), Rule engine (14) and Taka (12) marks all depend on it.*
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

## Scoring plan vs. what we built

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

## How to run and test

```bash
cd api && cargo run --release            # reads ../env for GROQ_API_KEYS / GEMINI_API_KEYS (comma-separated)
py -3 tools/replay.py problem_set/Night_Watch_Night_0.json tests/nights/*.json   # official-format replays
py -3 tools/stress.py                    # gap timeout, stale, dup, mismatch, 30-way rush, 8 parallel nights
py -3 tools/compile_probe.py             # tricky rule phrasings through /debug/compile
py -3 tools/edge_probe.py http://127.0.0.1:8080   # 72 spec edge probes
py -3 tests/adversary_nights.py --url http://127.0.0.1:8080   # 225 black-box checks
cd api && cargo test                     # validation, operators, canonical form, 48-fact feature test
```

Every test above also passes against the live Azure URL (pass it with `--url` or as an argument).

## Deployment
- `scripts/build-linux.sh` cross-compiles a static glibc 2.17 Linux binary with cargo-zigbuild. No Docker is needed.
- `scripts/deploy-azure.sh` zip-deploys it to App Service B1 Linux with Always On. It sets `RULES_CACHE` and `NIGHTS_DIR` to `/home` and passes the LLM keys as app settings, which are never committed.
- **Freeze at 10:00 PM:** `scripts/freeze.sh` writes `.frozen` and adds a CanNotDelete lock, so no redeploys happen during the 48-hour evaluation.

## Known risks and decisions
- **A1 (rule combining)**: when several rules match, the most severe decision wins (DECLINE > HOLD > APPROVE), and `reason_codes` lists the matched reasons in order, de-duplicated, with NONE dropped. The spec doesn't state this explicitly, and it's the only interpretation call that could move many checks. All interpretations are listed in `RULES.md`.
- **Free LLM quotas during the 48-hour window:** Groq gives 8k tokens per minute per key, and only 6 of 37 Gemini keys can use 2.5-flash (we use 3.5-flash, which all keys can). The cache means each unique text costs about two calls in total. Azure OpenAI (gpt-4.1-mini in japaneast) is now the primary lane. Its hard ceiling is about 44 brand-new rule texts per minute: a 3.4k-token prompt plus the 1000-token cap, against 200K TPM. Azure for Students allows only one 200K pool, and the other allowed regions don't offer the model. The cache, the template reuse and the free lanes cover anything above that.

## AI tools used and credits (rulebook §3.1, §4.1)

**AI coding assistant:** [Claude Code](https://claude.com/claude-code) with Claude Opus 5.5, used by every team member to write code, tests and docs. Commits it co-wrote carry a `Co-Authored-By: Claude` line. Every member reviewed and can explain the code (rulebook §4.1).

**LLMs at runtime** (only to translate rule texts, never to decide; `api/src/llm.rs` `DEFAULT_LANES`), through their OpenAI-compatible APIs:
- Groq: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`
- Google Gemini: `gemini-3.5-flash`, `gemini-3.7-flash`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-flash-latest`
- Azure OpenAI `gpt-4.1-mini` (paid, japaneast): the primary lane; the free lanes above vote with it or take over while it is rate limited

**Open-source libraries (Rust, `api/Cargo.toml`):** axum, tokio, reqwest (rustls), tower-http, serde, serde_json, parking_lot, unicode-normalization, all under MIT and/or Apache-2.0.
**Test and ops tools:** Python 3 standard library only (`tools/`, `tests/`, `scripts/fuzz.py`); cargo-zigbuild + Zig (Linux cross-compile); Azure CLI; GitHub CLI.
**Data:** the problem set and Night 0 file from the organizers; every synthetic night and corpus line is written by us.
