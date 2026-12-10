# Issue #2: Rule-text corpus + compile-accuracy harness

Owner: Arko · Written 2026-12-10 18:33 BST · **Submissions lock 22:00 today, so time boxes are below.**

Sources: `problem_set/Night_Watch_Rule_Language.pdf` (RL), `problem_set/Night_Watch_Problem_Statement.pdf` (PS), `problem_set/Night_Watch_Night_0.json`.

---

## 1. What this issue really is

Each rule arrives as English (RL §1.7). The service has to turn it into `{when, then, stop}` (RL §1.1). The grader **never sees the tree**: "There is no separate mark for translating the English" (PS §11). A wrong tree loses marks through its effects:

| Effect of a wrong tree | Dimension hit |
|---|---|
| wrong `decision` / `reason_codes` / `matched_rules` / `actions` | Rule engine (14) |
| wrong fact name means a wrong or missing key in `facts`, and a wrong value | Facts & features (18) |
| wrong HOLD/DECLINE changes the money saved, and the fraudster comes back | Consequences/Taka (12) |
| wrong DECLINE/HOLD changes `balance_after` on every later event | Ledger (10) |
| a 422 `COMPILATION_FAILED` fails that event, and the night runs on with no rules or the old rules | all of the above |

So **the issue's "44 marks" is conservative**: one bad tree also corrupts the ledger. Compile accuracy is the highest-leverage number in this contest.

Two facts make the `facts` dimension especially sensitive to compilation:
- `facts` must hold **every** built-in and feature that an enabled rule reads, and nothing else (PS §8.2). A tree that reads `f.out_count_15m` instead of `f.out_count_10m` gets that value wrong **and** emits a key that shouldn't be there.
- Names that are not keywords are not graded (PS §8.2). So mapping an undefined concept to `unknown.*` costs nothing, while mapping it to the "nearest" keyword costs a wrong fact on every event.

## 2. Current repo state (checked, not assumed)

- `main` is **still the template** (`api/src/routes.rs` has only `/health` + demo routes). There is **no compiler and no `POST /debug/compile`** yet. The harness is blocked on whoever builds the compiler. **Write the corpus first: it has no dependency.**
- There's no `SPEC.md`/`RULES.md` yet (the `/build-api` pipeline hasn't run).
- `gh` isn't authenticated on this machine, so I couldn't see other branches or the issue thread. Run `gh auth login` before posting the report comment.
- The LLM gateway (`api/src/llm.rs`) supports `LLM_MODE=live|record|replay`, and `scripts/check.sh` runs the server on **:18080** with `replay`. The harness must run against a server started with `LLM_MODE=record` (live calls, cached), otherwise every line is a cache miss → error.
- This machine is Linux: use `python3`, not `py -3` (`py -3` is the Windows command in the issue).

## 3. Deliverables

| File | Must have |
|---|---|
| `tests/rules_corpus.jsonl` | ≥120 lines. **Realistic target 150** (coverage math below) |
| `tools/compile_eval.py` | stdlib only. POST each text, compare, report per tag, list every mismatch |
| `tools/compile_check.py` | stretch: a deterministic sanity checker (§9) |
| Issue comment | the accuracy report against the running server, every mismatch listed |

Line format (one JSON object per line):
```json
{"text": "...", "expected": {"when": {...}, "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": false}, "stop": false}, "tags": ["nested","feature"]}
```
- `then.freeze` is **always written** in expected (the issue's format). RL §1.7's printed example omits it on HOLD, and the eval normalizes "absent" to `false`.
- `is_missing`: its value is "ignored" (RL §1.4). Write `"value": null`; the eval drops `value` on is_missing before comparing.

## 4. Spec facts the corpus must encode exactly

### 4.1 Operators and phrases (RL §1.4, §1.7)
| Phrase (desk always uses exactly these) | Op |
|---|---|
| "X or more", "at least X" | `gte` |
| "X or less", "no more than X" | `lte` |
| "more than X" | `gt` |
| "less than X" | `lt` |
| "is / equals" | `eq` |
| "is not equal to", "is something other than" | `neq` |
| "is one of …" (even with one element) | `in` |
| "is none of these: …" (even with one element: `is none of these: "BD"`) | `not_in` |
| "contains any of these, ignoring case: …" | `contains_any` |
| "is missing or null" | `is_missing` |
| "it is not the case that …" (said once over the group) | `not` |
| "both … and …", "all of these:", "N things come together:" | `all` |
| "either … or …", "any one of these:" | `any` |

Never used: over/under/above/below/up to/within/between/about/unless; outcomes are never "stop/block/reject/flag/allow". Numbers are always digits, never `50k` or "an hour".

### 4.2 Traps where a naive compiler (and a careless corpus author) gets it wrong
1. **`neq` ≠ `not(eq)`, `not_in` ≠ `not(in)`.** On a missing fact, `neq`/`not_in` → false, but `not(eq …)` → true (RL §1.4 box). They differ on every event that lacks the field, so the corpus needs pairs that differ only in this.
2. **"a transfer to a payee they have never paid before" is ONE leaf**, `counterparty.is_new eq true`. Don't add `event.type eq TRANSFER` (see the official R-ATO-02). "a payee they have paid before" → `counterparty.is_new eq false`.
3. **"It's a card payment"** → `event.type eq "CARD_TXN"`. Event types in plain words: login, device change, SIM swap, password reset, beneficiary add, transfer, MFS cash-out, card payment, bill payment, salary credit, incoming remittance, analyst verdict.
4. **Type-named values**: "the number 1" → `1` (a boolean fact then never matches), "the string \"7000\"" → `"7000"`. `true`/`false` stay booleans. Integers must be `50000`, never `50000.0`.
5. **Big and negative numbers**: `5000000000` (> 2^32) and `-5` must come out exact.
6. **Empty lists and groups** (said explicitly): `in []` ("one of an empty list of values, which is never true"), `not_in []`, `contains_any []`, `{"all": []}` ("…which is always true"), `{"any": []}`.
7. **Open text values are quoted and exact**: case, spacing and Bangla are kept (`"GROCERY"`, `"বিকাশ"`, `"taka pathao"`). Enum values can be said in plain words: "sent by RTGS" → `event.rail eq "RTGS"`, "elderly customers" → `segment "ELDERLY"`, "aged 60 or more" → `age_band eq "60+"` (**a string `eq`, not a numeric `gte`!**), "used online" → `entry_mode "ONLINE"`, "at a point of sale" → `"POS"`.
8. **Undefined things → a non-keyword fact** (`unknown.risk_score`). Never map them to the nearest keyword and never to an `event.*` path: unlisted event fields *may actually be present* (PS §7.2), and then the leaf wouldn't be missing.
9. **The "including this one" flag picks the keyword** (see the window table below).
10. **Outcome**: decision is always said, even when it equals the default. Freeze only on DECLINE. Stop is always said: "don't check any further rules" / "Once that matches, don't check…" → `true`; "keep checking the rest" → `false`.

### 4.3 Window table: the collision map (the main source of wrong keywords)
Only these windows exist. **Anything else is `unknown.*`.**

| Concept (key) | Windows that exist → keyword | Current event counts? |
|---|---|---|
| outgoing payments count, 4 kinds (account) | 10,15,20,25,30 → `f.out_count_{N}m`; **60 → `f.out_cnt_60m`** | no |
| outgoing payments sum (account) | 15,30,60,90 → `f.out_sum_{N}m`; 30 incl. current → `f.out_sum_30m_inc` | no / **yes (`_inc`)** |
| failed logins (customer) | 20,30,45,60 → `f.failed_logins_{N}m`; **25 → `f.failed_25m`** | no |
| failed logins (device) | 30 → `f.dev_fail_30m` | no |
| card payments count (card) | 5 `f.card_cnt_5m`, 10 `f.card_count_10m`, 15 `f.card_txn_15m`, 30 `f.card_30m` | no |
| small card payments, amount ≤ 100 (card) | 10 → `f.small_card_10m` | no |
| largest card payment (card) | 30 → `f.card_max_30m` (no); 120 → `f.card_max_120m` (**yes**) | as listed |
| MFS cash-out count | 10 (account) `f.cashouts_10m`; 60 (customer) `f.cash_count_60m` | no |
| largest MFS cash-out (account) | 45 → `f.cash_max_45m` | no |
| different MFS agents (account) | 90 → `f.agents_90m` | **yes** |
| bill payments (account) | 20 → `f.bills_20m` | no |
| different sending accounts to the same payee | 15 `f.senders_15m` (**yes**), 30 `f.cp_senders_30m` (**yes**), 60 `f.senders_to_cp_60m` (**yes**), 60 `f.payers_60m` (**no**) | as listed |
| largest transfer (account) | 60 → `f.tr_max_60m` | no |
| sum of transfers to never-paid payees (account) | 90 → `f.out_new_sum_90m` | no |
| sum of amounts of transfers or logins (customer) | 60 → `f.cust_amt_60m` | no |
| transfers/MFS cash-outs of ≥ 10000 (device) | 60 → `f.dev_big_60m` | no |
| different customers on the device (logins or transfers) | 60 → `f.dev_people_60m` | no |
| different devices in the customer's logins | 60 → `f.devices_60m` | no |

Unknown-trap examples: failed logins in **50**/10/15 min; outgoing count in **5**/45 min; outgoing sum in 10/20/45 min; outgoing sum over **60 incl. current**; senders to payee in 15 min **excluding** current; largest card payment in 30 min **including** current; "risk score", "credit score", "number of disputes".

No window ("latest earlier …"): `f.mins_since_{sim_swap, device_change, reset, out, login(successful), fail(failed login)}`, `f.last_memo` (transfers), `f.last_out_memo` (transfers or MFS cash-outs), `f.last_reset_method`, `f.new_device`.

Built-ins: `account.balance`, `txn.hour` (Dhaka clock, 0-23), `txn.geo_is_home`, `txn.amount_pct_of_monthly_avg`, `counterparty.is_new`, `counterparty.first_seen_days`, `counterparty.confirmed_fraud`, `counterparty.mins_since_beneficiary_add`. Collisions: `counterparty.is_new` vs `event.counterparty.first_seen is_missing`; `txn.geo_is_home` vs `event.geo eq "…"` vs `event.customer.home_geo`; `txn.amount_pct_of_monthly_avg` vs `event.customer.avg_monthly_out`.

Open question (log it, don't guess): `f.cash_count_60m` is keyed by **customer** and `f.cashouts_10m` by **account**. Each customer owns exactly one account (PS §7.5), so "cash-outs by the same customer in the 10 minutes before" is arguably `f.cashouts_10m`. Tag such lines `ambiguous` and report them separately.

### 4.4 Official seed lines (must be lines 1–3, expected copied from RL §1.7)
1. R-ATO-02, SESSION_START wording ("If the customer's SIM was swapped 60 minutes ago or less, … don't check any further rules.")
2. R-ATO-02, RULES_UPDATE wording ("Decline it … when three things come together: …")
3. R-ATO-03 ("If the customer has failed to log in 2 or more times in the 45 minutes before this event, …")

Lines 1 and 2 share one expected:
```json
{"when":{"all":[{"fact":"f.mins_since_sim_swap","op":"lte","value":60},{"fact":"counterparty.is_new","op":"eq","value":true},{"any":[{"fact":"event.amount","op":"gte","value":50000},{"fact":"f.out_count_10m","op":"gte","value":1}]}]},"then":{"decision":"DECLINE","reason":"ACCOUNT_TAKEOVER","freeze":true},"stop":true}
```
Line 3: `all[f.failed_logins_45m gte 2, f.mins_since_sim_swap lte 60]`, `HOLD / ACCOUNT_TAKEOVER / freeze false`, `stop false`. Night 0 seq 6 confirms that `facts` holds exactly those 4 keys.

## 5. Corpus plan (≈150 lines)

Coverage math: 49 feature keywords + 8 built-ins + ~35 event fields, each ≥3 times → ≈280 leaf mentions. At ~2 leaves per line that needs ~140 lines. Every line also gets one outcome variant.

| Block | Lines | Tags | Content |
|---|---|---|---|
| A. Official seeds | 3 | `official` | §4.4 |
| B. Features | 60 | `feature`, `window` | each `f.*` 3× with different wording, current-included variants, the window-collision pairs from §4.3 |
| C. Built-ins + event fields | 30 | `builtin`, `event`, `enum` | every built-in 3×; amount, rail (plain words), memo, segment, age_band, merchant.country/category, entry_mode, type, biller_category, method, verdict, success… |
| D. Operators | 20 | `neq`, `not`, `not_in`, `in`, `contains_any`, `is_missing`, `bangla`, `type`, `bignum`, `negative`, `empty` | neq-vs-not pairs, empty lists/groups, "the number 1", "the string \"7000\"", 5000000000, -5, Bangla/Banglish memos |
| E. Nesting | 20 | `nested`, `depth3`, `depth4`, `depth5` | both/and, either/or, all of these, any one of these, "three things come together", 5 levels |
| F. Unknowns | 12 | `unknown` | risk score, non-existent windows, wrong include-flag |
| G. Outcome shapes | 10 | `outcome_first`, `outcome_last`, `two_sentences`, `default`, `freeze`, `nostop` | every reason (all 5 families + NONE), "approve it with no fraud reason, and keep checking the rest" |

Rules for writing a line:
1. **Write `expected` first**, then speak it while following §4.1 exactly. Every leaf is said once, with nothing extra and no purpose.
2. Vary the wording: outcome first vs last, one sentence vs two. Don't reuse a sentence template more than 3 times, or templated wording will overstate the accuracy.
3. **Don't let the compiler's LLM write the corpus.** If you draft with an LLM, use a different model from the compiler, and hand-check every `expected`.
4. Split the corpus: mark ~20 lines `holdout`. The compiler's few-shot examples may come only from non-holdout lines, otherwise the score is inflated.
5. Run `compile_eval.py --lint` after every batch: it catches corpus bugs before they look like compiler bugs.

## 6. `tools/compile_eval.py` spec (stdlib only)

```
python3 tools/compile_eval.py --url http://127.0.0.1:18080 tests/rules_corpus.jsonl
  --lint            validate the corpus only, no HTTP: JSON shape, ops, value types per op,
                    fact ∈ keyword table or unknown.*, nesting ≤ 5, freeze only on DECLINE,
                    tag coverage (each keyword/op/tag count, flags anything < 3)
  --tag T           run only lines with tag T
  --timeout 8       per-request timeout (the contest limit is 8 s, compile counts toward it)
  --out report.md   also write the markdown report (for the issue comment)
```

Comparison (do it in this order):
1. Drop `id` from got; default `then.freeze` to `false`; drop `value` on `is_missing`.
2. **Unknown normalization**: any fact not in the keyword table → `"UNKNOWN"`. But if `got` used an **`event.*` path not in the table**, that's a mismatch (trap 8).
3. **Strict** = `json.dumps(x, sort_keys=True, ensure_ascii=False)` equal. This measures prompt-following.
4. **Semantic** = strict after flattening `all`-in-`all` / `any`-in-`any`, unwrapping single-child `all`/`any`, and sorting children by their canonical string. This is what scores marks: evaluation order inside a group has no effect.
   Never normalize `not`↔`neq`, `not_in`↔`not(in)`, `gte`↔`gt`, `1`↔`true`, `1`↔`1.0`: those really change results.
5. HTTP non-200 / timeout / non-JSON → counted as a mismatch with the error shown.

Report: overall strict% and semantic%; a per-tag table (n, strict, semantic); latency p50/p95/max; then **every mismatch**: text, expected, got, and the first differing JSON path. Exit 1 if semantic < 100%, so it can gate.

Test the harness itself before the server exists: a 15-line `http.server` stub that answers from the corpus (100% expected), plus one deliberately wrong answer (must be reported).

## 7. Running it against the real service

```bash
# terminal 1: build and run with live LLM calls cached to llm_cache.jsonl
cd api && cargo build --release && PORT=18080 LLM_MODE=record ./target/release/api
# terminal 2
python3 tools/compile_eval.py --url http://127.0.0.1:18080 tests/rules_corpus.jsonl --out /tmp/compile_report.md
gh auth login   # once
gh issue comment 2 -R Aalvee-Aarham/night-watch --body-file /tmp/compile_report.md
```
- Quota: the free tiers allow ~500 req/day per model (`/llm-gateway`). 150 lines per run means **≈3 full runs/day per model**. A re-run with an unchanged prompt is free (cache), and a changed prompt is a new cache key = full cost. Iterate with `--tag` on failing tags, and do full runs sparingly.
- `/debug/compile` must call **the same function** SESSION_START/RULES_UPDATE use. If production compiles a whole ruleset in one prompt, the per-text numbers are slightly optimistic, so also compile Night 0's 3 texts as one ruleset.
- Watch p95 latency: a ruleset of N rules must compile inside 8 s total (compile rules in parallel, and cache by exact text, because RULES_UPDATE re-says old rules).

## 8. Improve loop (what to tell the compiler owner from the mismatches)

| Mismatch pattern | Fix in compiler |
|---|---|
| wrong window or include-flag keyword | put the §4.3 table verbatim in the prompt; post-validate the fact against the keyword list |
| nearest-keyword instead of unknown | prompt rule + a post-check: the window number in the text must match the keyword's `{N}` |
| `not` vs `neq` swapped | few-shot pair; post-check "it is not the case that" count == `not` count |
| float numbers / lost big ints | parse with i64 / serde_json arbitrary precision; reject floats |
| freeze/stop/reason wrong | derive outcome **deterministically** from the outcome words (§9) instead of trusting the LLM |

Policy: the LLM interprets and deterministic code validates (CLAUDE.md). On validation failure → retry once with the error, then fall back to the second provider. **Never return 422 when a tree that passes validation exists**, because a 422 is always wrong (PS §8.4).

## 9. Stretch: `tools/compile_check.py`

Given `(text, compiled)` → a list of warnings. Each check is cheap and maps to a real LLM failure:
1. **Numbers**: every integer in the text (regex `-?\d+`, skipping digits inside quoted strings) appears as a value, **or** as the `{N}` window of a fact name used (`_10m`), **or** inside an age-band string (`"60+"`, `"18-25"`). Also no value number that's missing from the text.
2. **Quoted strings**: every `"…"` / `“…”` in the text appears as a string value (inside lists too), exactly.
3. **Outcome**: decision from `approve it|hold it|decline it` (case-insensitive, normalize `’`→`'`); reason from the 6 phrases; freeze iff "freeze the account"; stop true iff "don't check any further rules", false iff "keep checking the rest".
4. **Counts**: number of "it is not the case that" == `not` nodes; "is missing or null" == `is_missing`; "ignoring case" == `contains_any`; "is none of" == `not_in`; "empty list" == empty arrays/groups.
5. **Shape**: fact ∈ keyword table or `unknown.*`; ops valid; nesting ≤ 5; freeze only with DECLINE.

Validate it on the corpus: it must give zero warnings on every `expected`. Then count how many of the eval's real mismatches it would have caught. Port only those checks to Rust (`api/src/compiler.rs`).

## 10. Time boxes (now 18:33, lock 22:00)

| By | Do |
|---|---|
| 18:50 | the eval/lint skeleton with the keyword list; seed lines 1–3 pass `--lint` |
| 19:45 | corpus blocks A–D (~110 lines), linted, committed (tag `wip` if <120) |
| 20:15 | blocks E–G → ≥150 lines; coverage report shows no item < 3 |
| 20:30 | harness self-tested against the stub; committed |
| as soon as `/debug/compile` exists | full run, report → issue #2 comment, hand the §8 table to the compiler owner |
| 21:30 | **stop changing the compiler prompt**: last full run, last deploy before 22:00. After the lock, nothing ships (PS §4) |
| stretch | `compile_check.py`, only once the above is done |

## 11. Done when
- [ ] `tests/rules_corpus.jsonl` ≥120 lines (target 150), `--lint` clean, every coverage item ≥3
- [ ] `tools/compile_eval.py` committed, stdlib only, self-tested
- [ ] report posted on issue #2 with every mismatch listed
- [ ] (stretch) `tools/compile_check.py` with zero warnings on the corpus

---

## 12. Status (2026-12-10, done in this branch)

| Item | State | Proof |
|---|---|---|
| `tests/rules_corpus.jsonl` | **233 lines**, 33 tagged `holdout`, 1 `ambiguous` | `--lint`: OK, every keyword/op/required tag ≥ 3 |
| `tools/build_corpus.py` | source of truth for the corpus (expected tree written next to each text) | regenerates the jsonl |
| `tools/compile_eval.py` | `--lint`, `--selftest`, `--tag`, `--out`, strict + semantic scores, latency, every mismatch | self-test: 6 planted cases all classified right |
| `tools/compile_check.py` | stretch done: numbers, op wording, quoted strings, outcome, phrase counts, shape | 0 warnings on all 233 expected; catches 1720/1730 (99%) planted mistakes |
| Report on issue #2 | **blocked**: no `/debug/compile` in the service yet, `gh` not logged in | run §7 once the endpoint exists |

Commands:
```bash
python3 tools/build_corpus.py                                   # after editing the corpus source
python3 tools/compile_eval.py --lint tests/rules_corpus.jsonl   # corpus + coverage gate
python3 tools/compile_eval.py --selftest tests/rules_corpus.jsonl
python3 tools/compile_check.py tests/rules_corpus.jsonl         # 0 warnings expected
python3 tools/compile_check.py --mutations tests/rules_corpus.jsonl
python3 tools/compile_eval.py --url http://127.0.0.1:18080 tests/rules_corpus.jsonl --out /tmp/compile_report.md
```

Checker catch rate by planted mistake (what to port to `api/src/compiler.rs` first: all of it is cheap):
gt/gte swap, number changed, float, decision, reason, freeze, stop, invented `event.*` fact, is_missing→eq null, quoted-string case, not_in→not(in), neq→not(eq), dropped not: **100%**. Wrong window keyword: 96%. **Same-window keyword swap (e.g. `f.payers_60m` ↔ `f.senders_to_cp_60m`, `f.out_sum_30m` ↔ `f.out_sum_30m_inc`): 0%.** Numbers can't see it, so the compiler prompt must carry the §4.3 include-flag column, and the eval's `include_flag`/`window_collision` tags measure it.

Decisions taken while building:
- Depth counts the leaf (`all[leaf]` = 2), and the corpus stays ≤ 5. If the grader means 5 group levels, the corpus is just conservative.
- "Somewhere other than the customer's usual city" was avoided as too close to the `neq` phrase; the corpus says "whether this event was made in the customer's usual city or district is false" → `txn.geo_is_home eq false`.
- The few-shot examples for the compiler prompt may come only from lines **without** `holdout`.
