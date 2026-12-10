---
name: llm-gateway
description: Use when an endpoint needs an LLM (interpretation, extraction, classification, generation, agentic steps). Explains how to call api/src/llm.rs so thousands of graded requests don't drain free quotas or blow time limits.
---

# /llm-gateway

All LLM calls go through `crate::llm::llm().ask(system, user).await`. It gives you: a cache (exact prompt), coalescing (N identical concurrent requests become 1 upstream call), a concurrency cap, a provider fallback chain, a 429 cooldown that honours `Retry-After`, and a hard deadline. The test in `llm.rs` proves the coalescing, the fallback and the cache.

## Design rules (from past graded events such as BUP CSE Fest 2026: p95 ≤ 5 s for full marks, 30 s per-request limit, any 5xx on valid input loses points)
1. **Deterministic first.** Parse, validate and compute with plain code. Use the LLM only for the part that genuinely needs language understanding, and run its output through deterministic guardrails (clamp values, check enums, recompute totals).
2. **Every `Err` has a fallback** that is schema-valid and as correct as rules allow. Never let an LLM failure become a 5xx or a timeout.
3. **One call per request** at most, `temperature: 0`, short prompts, ask for JSON only, parse with `llm::extract_json`. No multi-turn agent loops on the hot path.
4. Normalize the input before `ask` (trim, collapse whitespace, lowercase if case doesn't matter) to raise the cache hit rate.
5. Precompute answers for known or public inputs at startup, or ship them in `llm_cache.jsonl`.

## Providers (free tiers are tiny: plan for about 500 requests/day per model)
Set via env, tried in order:
```
LLM_PROVIDERS="https://api.groq.com/openai/v1|GROQ_API_KEY|openai/gpt-oss-20b,https://generativelanguage.googleapis.com/v1beta/openai|GEMINI_API_KEY|gemini-3.1-flash-lite,https://openrouter.ai/api/v1|OPENROUTER_API_KEY|<free-model>"
```
Dec 2026 free limits: Groq about 30 RPM / 1K RPD / 8K TPM / 200K TPD per model, so about 500 per day per model; Gemini Flash-Lite about 15 RPM / 500 RPD per project; OpenRouter `:free` 20 RPM / 50 RPD. Check the model names on each console before the event. Rotating many accounts to dodge limits breaks most providers' ToS: use one key per provider and spread load across providers. **Azure OpenAI, checked on this subscription 2026-12-10:** every nano model has 0 quota. **gpt-4.1-mini has 200K TPM** (GlobalStandard) in **japaneast** and **uaenorth**. That is the volume backstop (about 300+ RPM), paid from the credit: about $0.40 per 1M input / $1.60 per 1M output, so 10k calls ≈ $3.60, with no idle cost. Set it up (only when the spec needs an LLM):
```
az cognitiveservices account create -n <name> -g rg-hack -l japaneast --kind OpenAI --sku S0 --custom-domain <name>
az cognitiveservices account deployment create -n <name> -g rg-hack --deployment-name mini --model-name gpt-4.1-mini --model-version 2025-04-14 --model-format OpenAI --sku-name GlobalStandard --sku-capacity 200
az cognitiveservices account keys list -n <name> -g rg-hack --query key1 -o tsv   # -> AZURE_OPENAI_KEY
```
Provider entry: `https://<name>.openai.azure.com/openai/v1|AZURE_OPENAI_KEY|mini`. The model field is the deployment name; llm.rs sends the `api-key` header.

General chat models don't fit locally: a 0.5–1.5B chat model needs about 4 cores and 7 GB for 10–30 tokens/s. **The exception is small fine-tuned JSON / function-calling models** (FunctionGemma 270M, Hammer, xLAM, Octopus, NuExtract, Home-LLM), which need about 200–800 MB and fit on B1. See report section 3b; the decision comes after reading the spec. To wire one in, run llama.cpp `llama-server` on :8081 and add `http://127.0.0.1:8081/v1|LOCAL_KEY|<model>` to LLM_PROVIDERS. Set `LOCAL_KEY=x`, because providers whose key env var is empty are skipped.

## Testing without burning quota
- Default for `check.sh` and tests: `LLM_MODE=replay`. It reads only `llm_cache.jsonl` and never touches the network.
- Record once: `LLM_MODE=record` + real keys, run the public examples and the golden set, then commit `llm_cache.jsonl`. Re-record only when a prompt changes (a changed prompt is a new key).
- Production runs in `live` mode with the cache file preloaded. `build-linux.sh` packs it in the zip.
