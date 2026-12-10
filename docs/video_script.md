# Explanation video script (3–4 minutes, used only for tie-breaks)

Read time is about 3½ minutes at a normal pace. **[Show]** lines say what is on screen. Sources: `README.md` §1–§4, issue #1 and issue #6 results.

---

## 0:00 – 0:20 · The problem in one sentence
**[Show]** The title slide: "Night Watch: real-time fraud rule engine", with the live URL.

"Night Watch is a bank's night-time fraud desk as an API. The grader streams a whole night of banking events at `POST /decide`, out of order and with duplicates. For every event we return the one correct decision, with the right reasons, facts and balance. The fraud rules are written by the desk in plain English."

## 0:20 – 0:55 · Architecture
**[Show]** The diagram from README §2.

"It's a single Rust binary, axum on tokio, on Azure App Service. A request flows left to right:
- `validate.rs` returns the exact 400 codes;
- `routes.rs` puts the event in its place in the night;
- `night.rs` is the bank: balances, holds, freezes, hold capacity;
- `engine.rs` computes every fact and feature and evaluates the rules.

On the side, `compiler.rs` turns English rules into condition trees. Everything except reading English is deterministic code. The LLM only translates; it never decides."

## 0:55 – 1:35 · Ordering
**[Show]** The README "Ordering model" bullets; optionally a nightsim run on Night 0 with the `[4, 3]` wave.

"Events can arrive out of order. If seq 4 arrives before seq 3, we **hold** seq 4's HTTP request open. When seq 3 arrives, everything now in order is processed in one pass, and each waiting request gets its own reply.

If a seq never arrives, a **gap timer** gives it up after the night's `gap_timeout_ms` of 1500 ms, and processing moves on. A late copy of that seq gets `409 STALE_SEQ`.

Duplicates get the byte-identical stored reply, even after a rules update. The same seq with a different payload gets `409 PAYLOAD_MISMATCH`. Invalid events never take a seq's turn."

## 1:35 – 2:05 · The ledger pipeline
**[Show]** README §2 `night.rs` row.

"Money is real. For each money event the pipeline runs in a fixed order:
1. frozen account;
2. insufficient funds;
3. the rules;
4. hold capacity per Dhaka clock hour;
5. freeze action;
6. apply.

APPROVE debits, HOLD reserves, and analyst verdicts later release or capture the hold. INTERNAL transfers credit the receiver. Each night has its own lock, so a 30-request rush on one account resolves exactly as if it were sequential."

## 2:05 – 2:45 · The LLM ensemble, checks and template cache
**[Show]** `api/src/compiler.rs` (`compile_uncached`, `from_template`) and the `DEFAULT_LANES` list in `llm.rs`.

"Rules arrive as spoken English. We have eight model lanes across Groq and Gemini: `gpt-oss-120b`, Gemini 3.5 Flash, Qwen and others. They're asked **in parallel pairs**, in priority order. Every answer is canonicalised, and the first time two answers agree, we accept that tree. If no two agree within the 6.5 s deadline, we take the highest-priority valid answer.

Every answer passes deterministic checks first. A tree is rejected if it has:
- a bad operator or enum;
- a number that isn't in the text;
- a missing quoted literal.

Unknown concepts compile to always-missing facts, never to the nearest keyword.

Then there's the **template cache**. The desk reuses the same sentence with different thresholds. So we key each text with its numbers and quoted values blanked out. A new text that matches a compiled one is retargeted, swapping in the new values, with **no LLM call**. If any value is ambiguous, it falls back to the ensemble. Every compiled text is cached on disk and compiled once, even under concurrent nights. A rule that fails is retried in the background, and we never return 422."

## 2:45 – 3:05 · Restart journal
**[Show]** README "Restart safety".

"Every stored reply is appended to a per-night journal on Azure's persistent `/home`. If the process restarts mid-night, the next event rebuilds that night from the journal: state is recomputed, and stored replies are reused for duplicates. Compiled rules persist too, so a restart needs no LLM calls. We tested it by killing the server mid-night: the second half matched exactly, and `/health` was back in about 0.1 s locally."

## 3:05 – 3:40 · Test evidence
**[Show]** The terminal outputs from issue #6.

"How we know it works:
- **Night 0** passes field by field.
- **14 synthetic nights**, each answer worked out by hand from the spec: duplicates, mismatches, out-of-order waves, gap timeout, every validation code, ledger, hold capacity, verdicts, freeze, isolation and a 30-request rush. That's 15 nights in total, all passing against production, also with 10 nights running in parallel.
- **225 adversary checks** against production, 0 failures.
- A **48-fact** hand-computed feature test.
- A mutation **fuzzer**: 540 mutations, no 5xx."

## 3:40 – 3:50 · Close
"Night Watch: deterministic where it counts, an LLM only where English needs reading. Thank you."

---

**Recording tips:** 1080p screen capture plus voice. Keep it under 4:00. Upload it as unlisted and test the link in a private window.
