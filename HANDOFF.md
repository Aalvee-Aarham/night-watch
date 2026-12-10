# HANDOFF: hackathon API build (read this first, new session)

**Prepared 2026-12-10.** Everything below is built and verified. Your job: when the user pastes the problem statement, build, test and deploy the whole API, then freeze it.

## The event
- 4-hour agentic-AI hackathon. The statement defines endpoints, request/response JSON, rules, error responses and time limits. **Field names and status codes must match exactly.**
- Graded over HTTP only: public + **hidden** tests (correctness, edge cases, error handling, response time). Code may be reviewed for originality, so write it fresh from the spec.
- The API must stay **online and unchanged until 14 Dec 2026, 10:00 PM**. Downtime = zero on the remaining tests. Changing the deployment after the deadline = score zero.
- **Edge cases decide the winner.** Spend at least a third of the time on `/verify-api`.

## Step 1: load context (≈3 min, before the statement arrives)
1. Read `CLAUDE.md` (playbook + the rules that decide the score).
2. Skim every skill: `.claude/skills/*/SKILL.md`:
   - `build-api`: the pipeline from spec to deploy. **Start here when the spec is pasted.**
   - `verify-api`: 9 test gates (exact public tests, rule edges, fuzz, races, adversary, load, prod, sweep).
   - `rust-axum`: axum 0.8 traps, exact-JSON serde, overflow, ordering, compile-error protocol. **Read before writing Rust.**
   - `edge-cases`: checklist that turns each rule into Hurl tests.
   - `llm-gateway`: only if the spec needs an LLM.
   - `azure-deploy`: deploy / fallbacks / freeze.
   - `dataset-scout`: only for NLP-type quality grading.
3. Agents: `.claude/agents/adversary.md` (spec-only black-box tester) and `spec-auditor.md` (final audit).
4. The report: `reports/Agentic hackathon backend strategy.md`. Read sections 1, 3, 3b and 5 (past graded events and what they punished). The raw notes live in `research_notes/`: grep them, don't read them whole.

## Step 2: statement pasted → build (follow `/build-api` exactly)
1. `SPEC.md` (verbatim) → `RULES.md` (one testable line per rule + Assumptions) → set the error shape and validation status in `api/src/error.rs`.
2. Deploy the template early: `bash scripts/deploy-azure.sh` (also proves Azure works).
3. Public examples → `tests/hurl/public_*.hurl`, byte-exact. Then `/edge-cases`.
4. Implement endpoint by endpoint. Run `bash scripts/check.sh` after each one. Delete the demo routes and `tests/hurl/demo.hurl`.
5. **`/verify-api` until every gate is green.** Run `scripts/fuzz.py` on every body endpoint, oha race tests, the adversary agent, and load.
6. Deploy → `scripts/smoke.sh <url>` + the edge suite against prod → `spec-auditor` → **`bash scripts/freeze.sh` at the deadline.**

## Verified state (all passing on 2026-12-10)
- **Template** (`api/`, Rust 1.100 + axum 0.8): every axum rejection, 404, 405 and panic → JSON errors. Hurl demo suite 13/13. Fuzzer: 57 mutations with no 5xx and no non-JSON error. Load: **50k req/s, p99 8.8 ms** at 200 connections.
- **LLM gateway** (`api/src/llm.rs`): cache + coalescing (20 identical concurrent requests → 1 upstream call) + provider fallback + 429 cooldown + deadline + record/replay. Unit test passes. Sends both the Bearer and `api-key` headers (Azure OpenAI ready).
- **Linux build**: `scripts/build-linux.sh` → 3.3 MB ELF via cargo-zigbuild. No Docker needed.
- **Tools**: cargo, hurl 8.1, oha 1.17, zig, uv, py (`py -3`; `python` is a Microsoft Store stub), node, gh, az, go. Scripts run `source scripts/env.sh` to find them.

## Azure (subscription "Azure for Students", user logged in)
- **Allowed regions: uaenorth, eastasia, japaneast, malaysiawest, indonesiacentral.** deploy-azure.sh tries malaysiawest first.
- Providers Microsoft.Web, Microsoft.CognitiveServices and Microsoft.App are registered.
- Plan: App Service **B1 Linux, Always On**, zip deploy of the binary (about $0.45/day). `az acr build` is blocked on student subscriptions. Never use F1 (it sleeps). One instance only (in-memory state).
- **Azure OpenAI: all nano models have 0 quota. gpt-4.1-mini has 200K TPM (GlobalStandard) in japaneast and uaenorth.** No resource created yet. The commands are in `/llm-gateway`; create it only if the spec needs an LLM.
- If `az` says AADSTS50076 / MFA: the user must run `az login --tenant 1b146ad9-e50c-4c6b-9f88-6c192be88836` **in a visible VS Code terminal**. Background and device-code logins fail on this tenant.

## Open decisions (made after reading the statement)
- **LLM?** If the task is intent→JSON or extraction, consider a small local function-calling model (report section 3b: FunctionGemma 270M, Hammer, xLAM, NuExtract, Home-LLM…) as a fallback provider via llama.cpp. Otherwise use hosted (Groq/Gemini free → Azure gpt-4.1-mini backstop). Deterministic code always validates the LLM output, and every LLM failure has a fallback.
- **Persistence?** In-memory by default. Add SQLite only if the spec requires data to survive restarts.

## Known gaps
- `.claude/settings.json` has the **auto `cargo check` hook**, active and tested: after every Edit/Write of a `.rs` file, compile errors are fed straight back to you. Fix them immediately. There's no command allowlist, so expect occasional permission prompts.
- WSL and Docker Desktop are installed but need a **reboot**. They're only for the Container Apps fallback.
- The App Service deploy path (`deploy-azure.sh`) hasn't been run end-to-end yet (the user skipped the rehearsal). Deploy the template in the first 30 minutes so any Azure surprise appears early.
- Subagents run on Haiku (`CLAUDE_CODE_SUBAGENT_MODEL=haiku`). The user is token-cost sensitive: do the work in the main session, and use only `adversary` + `spec-auditor` as subagents.

## Practice material (if there's time before the event)
- Code Samurai 2024 (same 4-hour API format): https://github.com/fahadPathan7/CodeSamurai-Preli
- BUP CSE Fest 2026 (LLM + guardrails, closest analogue): https://github.com/abdullahalyf/bup-hackathon-preli
