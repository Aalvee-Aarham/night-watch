# Night Watch prior art (research, 2026-12-10)

Scope: NL-to-JSON rule compilation, Groq/Gemini request fields, Night Watch repo check, Rust NFC crate. PDFs were not skimmed in this pass.

## 1. NL to rule DSL prior art
- RuleCraft (closest fit): LLM writes rules from a plain-language spec, then verification and human approval, then hot-load. Rules are interpreted, not compiled. https://github.com/mkasperczyk90/RuleCraft
- Executable Governance for AI, arXiv 2512.04408: few-shot extraction into a strict DSL JSON schema, then LLM judge and repair loop. Useful as a design reference for validate-and-repair. https://arxiv.org/html/2512.04408
- nl-dsl-llm (wellmanifest): LLM fallback that compiles free-form NL into constrained DSL statements. https://github.com/wellmanifest/nl-dsl-llm
- json-rules-engine format (reference for AST shape): https://github.com/cachecontrol/json-rules-engine
- fast-json-rules-engine (compiled, same format; README benchmark claim only, not verified): https://github.com/BobDu/fast-json-rules-engine
- No repo found that combines NL-to-json-rules with LLMs specifically.
- Semantic-parsing paper: arXiv 2608.25761 (grammar-constrained text-to-SQL, self-consistency by execution-result voting). Closest self-consistency reference. Metrics not confirmed. https://arxiv.org/pdf/2608.25761
- arXiv 2609.23742: constrained decoding removes structural failures in small LLMs but leaves a semantic gap that depends on scale. Only the reference list was readable. https://arxiv.org/pdf/2609.23742
- No source found reporting exact-match gains from majority vote combined with JSON-schema constraints.

Prompt tips (from the above, plus general practice; not benchmarked):
- Few-shot examples should cover each op (eq, neq, gt, gte, lt, lte, in, not_in, contains_any, is_missing) and each combinator (all, any, not).
- Put the output grammar in the prompt even when the schema is enforced. Best-effort modes still need it.
- Validate the output in deterministic code, then repair or retry once on failure. Do not rely on the LLM for validity.
- Self-consistency: sample N, canonicalize the tree (sort all/any children, normalize values), take the majority. Only worth it if latency allows.

## 2. Request fields

### Groq (https://console.groq.com/docs/structured-outputs)
- Structured outputs request shape:
```json
"response_format": {
  "type": "json_schema",
  "json_schema": { "name": "rule_ast", "strict": true, "schema": { } }
}
```
- strict: true (constrained decoding) is listed for: openai/gpt-oss-20b, openai/gpt-oss-120b, qwen/qwen3.8-27b, meta-models/muse-spark-open.
- strict: false (best-effort) is listed for: gpt-oss-20b, gpt-oss-120b, gpt-oss-safeguard-20b, qwen3.8-27b, muse-spark-open.
- llama-3.3-70b-versatile is NOT in either list. Use `"response_format": {"type": "json_object"}` for it. That mode gives valid JSON only, so put the schema in the prompt.
- Best-effort mismatches can return HTTP 400 ("Generated JSON does not match the expected schema"). Handle it as a retry.
- Streaming and tool use are not supported with structured outputs.
- The model list changes; recheck before relying on it. Fetch date: 2026-12-10.

### Gemini OpenAI-compatible (https://aistudio.google.com/docs/openai)
- Base URL: https://generativelanguage.googleapis.com/v1beta/openai/
- Auth: Authorization: Bearer <GEMINI_API_KEY>
- Fields: model, messages, plus optional reasoning_effort, tools, tool_choice, stream, service_tier, extra_body.
- For gemini-2.5-flash: `"reasoning_effort": "none"` disables thinking. The docs say this applies to 2.5 models. Gemini 3 and 4 cannot disable thinking.
- Listed reasoning_effort values: minimal, low, medium, high, xhigh (xhigh only on gemini-4 models). The table does not list "none", but the text allows it for 2.5.
- Gemini 2.5 mapping: minimal/low = 1,024 thinking budget; medium = 8,192; high = 24,576.
- Do not combine reasoning_effort with thinking_level or thinking_budget in one request.
- The docs do not show a raw response_format json_schema object. They show client.beta.chat.completions.parse with Pydantic or Zod. Use the Gemini native schema or prompt-enforced JSON, then validate locally.
- Community reports: LiteLLM may reject reasoning_effort on some Gemini models. Check with a real call.

## 3. Night Watch / Byte City repo check
- No public repo found tied to RUET CSE Fest "Night Watch" or "Byte City".
- Unrelated "Night Watch" repos exist (bank defense, a monitoring tool). None mention RUET or CSE Fest.
- Event context from https://csefest.ruet.ac.bd/events/hackathon: Pubali Bank Byte City AI Hackathon. Preliminary round 10 Dec 2026, main contest 1 Jan 2027, top 40 teams go on.

## 4. Rust Unicode normalization
- Crate: unicode-normalization (latest 0.1.x on crates.io). Usage: `use unicode_normalization::UnicodeNormalization; let s: String = input.nfc().collect();`
- Lowercasing is not provided by the crate. Use `str::to_lowercase()` from std after NFC. Order: NFC first, then to_lowercase. Doc: https://docs.rs/unicode-normalization/latest/unicode_normalization/
- Alternative: icu_normalizer (ICU4X), which is heavier. https://unicode-org.github.io/icu4x/rustdoc/icu/normalizer/index.html
- Caseless matching (not plain lowercase) needs case folding, which the std crate does not provide. Check whether it matters for the spec.
