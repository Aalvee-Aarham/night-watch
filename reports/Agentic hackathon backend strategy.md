# Agentic hackathon backend strategy

*10 Dec 2026. Synthesised from six research notes in `research_notes/Agentic hackathon backend strategy/` (sources are cited there). The LLM notes were written by an agent that stopped on a login error after saving them, so check model names on the provider consoles before the event.*

## Bottom line
- **Stack: Rust + axum 0.8**, in-memory state, one process. It is built and passing: about 50k req/s and an 8.8 ms p99 at 200 concurrent connections on the laptop. Correctness decides the score, not raw speed. Rinha 2025 was won by Node + Redis, and most lost points in past events came from services that didn't start, data races and wrong status codes.
- **Host: Azure App Service B1 Linux, Always On, zip deploy of a cross-compiled binary.** About $0.45/day. `az acr build` is blocked on student subscriptions, so no cloud image builds. Never use F1 (it sleeps).
- **LLM: deterministic first, then one cached and coalesced call through a provider chain, always with a fallback.** Free tiers give about 500 requests per day per model, so a grader burst can't be served live without caching, coalescing and fallbacks. Local models don't fit in 1–2 GB.
- **Edge cases: spec-derived tests (Hurl rule by rule plus an independent adversary agent, optionally Schemathesis), not big datasets.** A dataset only helps when output quality is graded, as in NLP tasks.

## 1. Language and framework
| Stack | Sharkbench Dec 2026 | Notes |
|---|---|---|
| axum 0.8.9 | 26.7k rps, 1.2 ms median, 16.5 MB | Best latency stability |
| actix-web | 23.6k rps | |
| Bun | 19.8k rps | |
| Go Gin | 10k rps (old runtime) | Trivial cross-compile; the fallback language |
| FastAPI | 792 rps (old runtime) | Avoid if latency is graded on 1 vCPU |

TechEmpower shut down in March 2026. LLMs handle Rust well: on SWE-bench Multilingual Rust scores 58% against Go's 31%.

**axum traps, all fixed in the template** (`api/src/error.rs`). By default axum returns `text/plain` errors:
- 422 for a wrong type or missing field
- 400 for a JSON syntax error
- 415 for a missing Content-Type
- 400 with "Cannot parse `abc` to a `u64`" for a bad path parameter
- 404 and 405 with empty bodies

The template routes all of these through one `ApiError` → JSON.

Other traps:
- axum 0.8 routes use `/{id}`. The old `/:id` syntax panics at startup.
- `method_not_allowed_fallback` must come after the routes.
- A poisoned std Mutex keeps returning 500s, hence parking_lot.
- `f64` serializes as `5.0`.
- axum returns 200 where specs want 201.
- `panic = "abort"` kills the server.

## 2. Hosting (Azure for Students, Dec 2026)
- The offer: $100 credit, 750 h/month of free B1s/B2ats VMs, and a monthly Container Apps grant of 180k vCPU-s, 360k GiB-s and 2M requests.
- About 5 allowed regions per subscription, set by policy (`RequestDisallowedByAzure`). Read the list with `az policy assignment list ...`; `deploy-azure.sh` does this.
- `az acr build` returns `TasksOperationsNotAllowed`. That also breaks `az containerapp up --source` with a Dockerfile.
- Cost over 5 days: App Service B1 about $2.16, Container Apps 1×0.25 vCPU $0 (free grant), Container Apps 2×0.5 vCPU $2–8, ACI about $6.
- With in-memory state, run **one** instance only.
- When the credit runs out, the subscription is disabled. Delete other resources and check the expiry date.
- Keep it up: Always On, a `CanNotDelete` lock, no CI auto-deploy, an external uptime pinger, and `freeze.sh` at the deadline.
- Backups:
  - Oracle Always Free (now 2 OCPU / 12 GB Arm; reclaims instances idle for 7 days)
  - Cloud Run with min instances (about $1–2)
  - Render and Koyeb sleep, so they are unusable for grading.

## 3. LLM without draining quotas
| Provider (free, Dec 2026) | Limits |
|---|---|
| Groq gpt-oss-20b / 120b / qwen | 30 RPM, 1K RPD, 8K TPM, 200K TPD each → about 500/day per model. The Llama rows were removed in Oct 2026. |
| Gemini 3.5 / 3.1 Flash-Lite | About 15 RPM, about 500 RPD per **project**. Flash allows only 20 RPD. |
| OpenRouter `:free` | 20 RPM, 50 RPD (1,000 after a one-time $10 purchase) |
| NVIDIA NIM | About 40 RPM (unconfirmed) |
| Azure OpenAI nano (credit) | About $0.05–0.10 per 1M input tokens, but student quota is often 0. Test today. |

Total free burst capacity is about 150–200 RPM across providers, so the gateway (`api/src/llm.rs`) needs every layer:
- exact-prompt cache
- singleflight coalescing
- a semaphore
- an ordered provider chain with a 429 cooldown that honours `Retry-After`
- a hard deadline
- a deterministic fallback in every caller

Account or key rotation to multiply quota breaks ToS: OpenRouter says it limits capacity globally.

Development and tests run in `LLM_MODE=replay`, which costs $0. Record once with real keys and ship `llm_cache.jsonl` to pre-warm production.

Local models: a 0.5–1.5B GGUF model needs about 4 cores and 7 GB for 10–30 tokens/s (B3 tier and up). Not viable on free or B1 hosts.

### 3b. Option: small fine-tuned JSON / function-calling models (decide after reading the problem statement)
These aren't general chat models. They are fine-tuned to turn text into structured JSON or function calls. Several came from home automation, e.g. "turn off kitchen light" → `{"service":"light.turn_off","entity":"light.kitchen"}`.

| Model | By | Size | Strength |
|---|---|---|---|
| Home-LLM (Home-3B) | acon96 | 1–3B | Home Assistant intents → JSON service calls |
| FunctionGemma | Google | 270M | Tiny function caller (smart home / phone-action demos) |
| xLAM | Salesforce | 1–8B | Function calling ("Large Action Model") |
| Hammer | MadeAgents | 0.5–7B | On-device function calling |
| Octopus | Nexa AI | 0.5–2B | On-device actions (phones, IoT) |
| Arch-Function | Katanemo | 1.5–7B | Fast function calling |
| NuExtract | NuMind | 0.5–8B | Text → JSON following a given template (extraction) |
| TinyAgent | UC Berkeley | 1–7B | Laptop-scale function calling |

**Why it matters.** Quantized, a 270M–1B model needs about 200–800 MB of RAM, which fits on App Service B1 (1.75 GB). It has no API key, no daily quota and gives deterministic output. That reverses section 3's "local models don't fit" for this narrow model class.

**Unknowns to measure before relying on one:**
- CPU throughput on 1 B1 core. It is likely only a few requests/s, so a load burst still needs the cache and coalescing.
- Startup time, which must stay under any `/health` readiness limit.
- Accuracy on the event's paraphrased inputs.

**How to decide once the problem statement is out:**
- The task is intent → JSON / action, or extraction → a local model in that family becomes the **fallback provider** after the cache and before the deterministic fallback. Hosted Groq/Gemini stay first if quota allows.
- The task needs open-ended reasoning or generation → hosted models only.
- Integration: llama.cpp `llama-server` exposes an OpenAI-compatible `/v1/chat/completions` on localhost, so `llm.rs` uses it unchanged as one more `LLM_PROVIDERS` entry (`http://127.0.0.1:8081/v1|NOKEY|model`). It runs as a second process next to the API.

## 4. Edge cases: dataset or spec?
**Spec-derived testing wins.**
- Defects4REST: 42% of real REST defects are in validation and query handling.
- The four leading fuzzers together found only 3 of 30 real defects, so hand-derived rule tests matter most.
- Keeping the test writer separate (AgentCoder) scored higher (96.3% vs 90.2%) and used fewer tokens.

**Toolkit, all on Windows without Docker:**
- Hurl 8.1 for exact status and JSON asserts
- Schemathesis 4.35 (`uvx schemathesis run openapi.yaml --url ...`); write the OpenAPI from the spec, not from the code
- oha 1.17 for p50/p95/p99 and races (`-n 20 -c 20`)
- one pass of the Big List of Naughty Strings

**Datasets:**
- REST benchmark sets (EMB/WFD, APIs.guru) are for evaluating testing tools. They don't help test your API.
- A 50–200-row labelled domain set (`/dataset-scout`) pays off only when output quality is scored.

## 5. What past events teach
**Code Samurai 2024** (DU CSE + BJIT, 4 h, "Samurai Train Services"):
- exact error strings containing request values
- 400/402/403/404
- strict tie-break sorting
- Docker on port 8000 with an empty DB
- the spec contradicted itself in places

The full statement makes a perfect rehearsal: https://github.com/fahadPathan7/CodeSamurai-Preli

**BUP CSE Fest 2026** is the closest analogue:
- the LLM interprets and deterministic guardrails check
- all points come from hidden tests with paraphrased inputs
- `/health` must answer within 60 s, and each request has a 30 s limit
- p95 of 5 s or less earns full marks
- any 5xx on a valid request loses points
- phrase matching as the only interpreter was ruled non-compliant

Repo: https://github.com/abdullahalyf/bup-hackathon-preli

**Rinha de Backend:**
- 2024: 138 of 687 entries were fined for inconsistent balances.
- 2025: 250 of 402 took the 35% consistency fine.
- Atomic check-then-act matters more than speed.

## 6. Claude Code setup
**Built here:**
- skills: `build-api`, `edge-cases`, `llm-gateway`, `azure-deploy`, `dataset-scout`
- agents: `adversary` (spec-only black-box tester), `spec-auditor`
- `CLAUDE.md` playbook

**Worth installing:**
- `rust-analyzer-lsp` (plus `rustup component add rust-analyzer`)
- `context7` for current crate docs
- optionally the `azure` plugin

**Skip:** Superpowers, feature-dev, wshobson/agents and Spec Kit. They're too heavy for 4 hours.

**Pitfalls:** agents write axum 0.7 code (pinned versions in CLAUDE.md fix this), and Rust worktrees rebuild everything (use one implementer).
