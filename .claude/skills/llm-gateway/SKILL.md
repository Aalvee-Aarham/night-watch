---
name: llm-gateway
description: How the Night Watch rule compiler calls its LLM lanes - what the LLM is and is not allowed to do, the ensemble vote, the deterministic fallback, and how to keep the free quotas from running out during a graded night. Read before changing api/src/llm.rs or api/src/compiler.rs.
---

# /llm-gateway — the rule compiler's LLM

**The LLM translates a rule text into a condition tree. It never decides a transaction.**
Everything else in this service — validation, ordering, balances, holds, freezes, features — is
deterministic Rust. If a change makes the LLM decide anything, it is non-compliant.

## The one call site

```
crate::llm::llm().ask(system, user, deadline).await -> Option<String>
```

`api/src/llm.rs` gives you: a cache keyed on the exact prompt, coalescing (N identical
concurrent requests become 1 upstream call), a concurrency cap, per-key rotation, a provider
fallback chain, a 429 cooldown that honours `Retry-After`, a 401/403/404 key disable for the
day, and a hard deadline. Never call a provider directly from a handler or from `compiler.rs`.

The only caller is `api/src/compiler.rs`. If you add a second one, that is a design smell.

## What the compiler does with the answer

1. **Ask two different model families in parallel** — Groq `gpt-oss-120b` and Gemini
   `3.5-flash`. Different families, so a shared mistake is unlikely.
2. **Canonicalize both answers**: flatten nested `all`/`any`, unwrap single-child groups, sort
   the children. Compare canonicalized trees, never raw JSON text.
3. **If they agree, accept.** If they disagree or one fails, run the tie-breakers in order
   (Qwen on Groq, then Gemini Flash-Lite, then Azure OpenAI if configured) until two agree.
4. **Deterministic checks on every answer**: the fact names must exist in the engine's fact
   table, the operators must be real operators, the decision/reason must be from the fixed set,
   the values must have the right type. An answer that fails is rejected, not patched.
5. **Cache the result** in `rules_cache.jsonl` (path from `RULES_CACHE`), so a restart needs no
   LLM call at all.

A rule that cannot be compiled is **skipped**, never an error: the night still answers, the
rule is retried in the background, and it is picked up as soon as it compiles (R15). A compile
failure must never become a 5xx.

## The last resort: `api/src/fallback.rs`

When every LLM lane fails (free quotas are shared and small), the deterministic parser in
`fallback.rs` tries to compile the rule text with no LLM at all. It handles the strict RL §1.7
shapes and **returns `None` when unsure**. A wrong tree is worse than a skipped rule, so never
make it guess.

`tests/rules_corpus.jsonl` (93 rules with expected trees) is its test set. The corpus test
reports how many rules it answers and must report **0 wrong** — a wrong tree is a bug, a
skipped rule is merely a loss.

## Lanes and keys

A **lane** is one model with a pool of keys:

```
LLM_LANES="name|base_url|KEYS_ENV|model|extra_json;..."
```

`KEYS_ENV` holds a comma-separated key pool; the client round-robins over the pool.
`DEFAULT_LANES` in `api/src/llm.rs` is the default when `LLM_LANES` is unset. The keys live in
the `env` file (gitignored): `GROQ_API_KEYS` (17) and `GEMINI_API_KEYS` (37). Only 6 Gemini keys
can use 2.5-flash, so the lane uses `gemini-3.5-flash`, which all of them can. Groq
`llama-3.3-70b` does not exist on these keys.

An Azure OpenAI lane is wired but **not created** (it costs money, so it needs the user's OK).
To add it: create the resource, then set `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_KEY` and
`AZURE_OPENAI_DEPLOYMENT`. Provider entry:
`https://<name>.openai.azure.com/openai/v1|AZURE_OPENAI_KEY|<deployment>` — the model field is
the deployment name.

## Free tiers are tiny

Roughly 500 requests/day per model. The whole service makes **one** LLM call per unique rule
text, not per event, so a night of hundreds of events costs a handful of calls. That is the
design: never re-ask for the same text.

Dec 2026 free limits: Groq ~30 RPM / 1K RPD / 8K TPM / 200K TPD per model; Gemini Flash-Lite
~15 RPM / 500 RPD per project; OpenRouter `:free` 20 RPM / 50 RPD. Rotating many accounts to
dodge limits breaks most providers' terms: one key per provider, spread the load.

## Cost control

- Dev, tests and `scripts/check.sh` run with `LLM_MODE=replay`: the service reads
  `llm_cache.jsonl` and makes **no** network call. Never put a live call in a loop or a test.
- Record once: `LLM_MODE=record` with real keys, run the corpus, then commit `llm_cache.jsonl`.
  **Re-record only when the prompt changes** — a changed prompt is a new cache key.
- Prod runs in `live` mode with the cache preloaded. `scripts/build-linux.sh` copies
  `llm_cache.jsonl` into the zip, so a cold start needs no LLM call.
- If every provider fails (`LLM_PROVIDERS=` empty), every response must still be a valid
  fallback, never a 5xx. Test this path before every deploy.

## Rules

1. `temperature: 0`, short prompts, JSON only, one call per request.
2. Normalize the rule text before `ask` (trim, collapse whitespace) to raise the cache hit rate.
3. The prompt (`api/src/prompt.txt`) carries the full keyword table, each feature's window and
   key, whether the current event counts, every RL §1.7 phrasing convention, and the three
   official examples. When you change the prompt, the cache keys change: re-record.
4. The LLM's output is never trusted without the deterministic checks in step 4 above.
