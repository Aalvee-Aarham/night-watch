# HANDOFF: Night Watch (RUET CSE Fest 2K27 Mission 01). Read this first in a new session

**State at 2026-12-10, about 19:00 BST:** built, tested and **deployed**. The deadline is 22:00 BST: submit the URL, repo and video, then **freeze**.

- Live URL: https://hackapi-0575530484.azurewebsites.net (App Service B1 Linux, Indonesia Central, rg `rg-hack`, names in `.deploy`)
- Repo: https://github.com/Aalvee-Aarham/night-watch (private; share it with the organizer account before submitting)
- Teammate issues: #1 night simulator + synthetic nights, #2 rule-text corpus + compile accuracy
- Spec: `problem_set/*.pdf`. Our interpretations: `RULES.md`. Architecture and scoring map: `README.md`.

## Verify everything (do this after any change)
```bash
cd api && cargo test                                  # 4 tests incl. 48 hand-computed facts
taskkill //F //IM api.exe; cargo build --release && (PORT=18080 ENV_FILE=../env RULES_CACHE=../rules_cache.jsonl NIGHTS_DIR=../nights_journal ./target/release/api.exe > ../server.log 2>&1 &)
cd .. && py -3 tools/replay.py problem_set/Night_Watch_Night_0.json tests/nights/*.json
py -3 tools/stress.py && py -3 tools/compile_probe.py
bash scripts/deploy-azure.sh && py -3 tools/replay.py --url https://hackapi-0575530484.azurewebsites.net problem_set/Night_Watch_Night_0.json tests/nights/*.json
```

## Things to know
- LLM keys live in `env` (gitignored): `GROQ_API_KEYS` (17) and `GEMINI_API_KEYS` (37). Only 6 Gemini keys can use 2.5-flash, so we use `gemini-3.5-flash`, which all of them can. Groq `llama-3.3-70b` doesn't exist on these keys. Lanes are set in `api/src/llm.rs` `DEFAULT_LANES` or with the `LLM_LANES` env var.
- An Azure OpenAI lane is wired but **not created** (the auto-mode classifier wants the user's OK, since it's a paid resource). To add it, create the resource, then set the app settings `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_KEY` and `AZURE_OPENAI_DEPLOYMENT`.
- Main interpretation risk: A1 in `RULES.md` (several matched rules: the most severe decision wins).
- Never `bash -x` the deploy script, because it would print keys.
- After 22:00: `bash scripts/freeze.sh`. Never redeploy, restart or change app settings after that.
