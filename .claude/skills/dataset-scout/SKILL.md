---
name: dataset-scout
description: Find and sample public datasets to test an API against (accuracy for ML/NLP/text endpoints, realistic payloads for load tests). Use only when the spec involves classification, extraction, search, ranking, text or data-heavy payloads. For plain CRUD or business-logic APIs use /edge-cases instead.
---

# /dataset-scout

**Decide first (30 s).** A dataset pays off only when output quality can't be checked by rules (sentiment, intent, extraction, summarization, ranking, translation). For CRUD or business-logic APIs, spec-derived tests find more bugs and cost nothing. Stop here and use `/edge-cases`.

1. `py scripts/dataset_scout.py search "<domain keywords>" --limit 10` → pick by downloads, license and task tags.
2. `py scripts/dataset_scout.py sample <org/name> --n 100 --out tests/data/<name>.jsonl` (the rows API serves at most 100 rows per call).
3. Keep 50–100 labelled rows as a golden set. Turn them into Hurl or JSON fixtures, or a small script that POSTs each row and scores the answer.
4. Cost control: run the golden set against the live LLM ONCE with `LLM_MODE=record`, and keep the cache file it writes. Later runs use `LLM_MODE=replay` ($0, deterministic). Re-record only when the prompt changes.
5. Beyond Hugging Face: `gh search repos "<topic> api tests"` and `gh search code "<endpoint name>"` for test suites of similar APIs.

Sampled data is for tests only. Never load it into the service.
