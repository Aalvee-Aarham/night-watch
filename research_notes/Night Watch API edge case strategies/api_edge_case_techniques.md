# API edge-case discovery for hidden-test-graded HTTP/JSON APIs (Rust/axum 0.8, POST /decide + GET /health)

Researched 10 Dec 2026, time-boxed to about 10 minutes and roughly 16 tool calls. Legend: **[cited]** means a fetched source confirmed it. **[unverified]** means it comes from prior knowledge or inference. Check every [unverified] item with a local probe before relying on it. Run probes only against `localhost`, never against the deployed URL.

## Q1. Which systematic techniques find API edge cases fastest (under 1 hour)?

### Takeaway
With under an hour, two techniques pay off most:
- Spec-driven equivalence partitioning and boundary-value analysis per field.
- Single-field mutation of the spec's own examples (delete, null, wrong type, boundary, unknown enum), checked with three oracles: never 5xx, always JSON, status in the allowed set.

The rest rank lower:
- Metamorphic probes (key order, whitespace, `\u` escapes, `1000` vs `1e3`) are cheap and catch serde-specific surprises.
- Property-based testing, RESTler-style stateful fuzzing and differential testing cost too much setup for a single stateless endpoint today.

### Cited Findings
- Schemathesis' default oracles are concrete checks: `not_a_server_error` (any 5xx), `status_code_conformance` (an undocumented status), `content_type_conformance` (missing or undeclared Content-Type), `response_schema_conformance`, `negative_data_rejection` (invalid input must get an error status), `positive_data_acceptance`, `missing_required_header`, `unsupported_method` (undeclared methods must return **405**), and `max_response_time` (off by default). — [Schemathesis checks reference](https://schemathesis.readthedocs.io/en/stable/reference/checks/)
- Schemathesis "negative" mode generates these inputs: invalid payloads, **missing required fields**, **malformed or undeclared Content-Type**, omitted required headers, **undeclared HTTP methods**, and invalid path parameters. — [Schemathesis checks reference](https://schemathesis.readthedocs.io/en/stable/reference/checks/)
- ISSTA 2022 empirical study, 10 tools, 20 services, 1-hour runs:
  - The best black-box tool was EvoMasterBB at 45.41% line coverage, with Schemathesis next at 43.01%.
  - Unique 500 errors: EvoMasterWB 33.3, Tcases 18.5, EvoMasterBB 16.4, RESTler 15.1, Schemathesis 14.2.
  - Coverage and 500 errors correlated (Pearson ≈ 0.79).
  - — [Kim et al., "Automated Test Generation for REST APIs: No Time to Rest Yet" (ISSTA 2022; older, still the main comparative study)](https://ar5iv.labs.arxiv.org/html/2204.08348)
- The same study's lessons on what works:
  - Running operations with **varied parameter combinations and input types** revealed more faults (Tcases, Schemathesis).
  - **Example and sample values** from the spec "can indeed lead to better tests."
  - Purely random generation is "unlikely to produce valid test cases."
  - Coverage was lost mainly to value constraints and formats (an email must contain "@", a year must be in 1900–2200) and to inter-operation dependencies.
  - — [Kim et al. 2022](https://ar5iv.labs.arxiv.org/html/2204.08348)
- A 2024 healthcare IoT study found that EvoMaster produced the most failures. Coverage was about 84% for EvoMaster, Schemathesis, RESTler and RestTestGen, and about 82% for RESTest. — [arXiv 2410.12547](https://arxiv.org/html/2410.12547v1)
- RESTler-style stateful checks (`use_after_free`, `ensure_resource_availability`) need multi-step resource scenarios. — [Schemathesis checks reference](https://schemathesis.readthedocs.io/en/stable/reference/checks/)

### Inferences
- **Ranked plan for the remaining time:**
  1. **Partition each field into a table** (field → valid classes, invalid classes, boundaries). Turn each cell into a probe, then derive the expected status and `error` code from SPEC.md. This matches the study's finding that spec-provided values and constraints drive coverage.
  2. **One-mutation-at-a-time fuzzing of every public example.** For each field path, apply each of: delete, set `null`, wrong JSON type (string↔number↔bool↔object↔array), empty string or empty array, boundary values (0, -1, max, max+1), and an unknown enum value. Check each result against the three oracles. This is Schemathesis negative mode done by hand. The repo already has `scripts/fuzz.py` for it.
  3. **Universal oracles on every response:**
     - status ∈ {spec codes};
     - `Content-Type: application/json`;
     - the body parses as JSON with exactly the spec's keys;
     - no 5xx;
     - latency is within budget.
  4. **Metamorphic relations.** Each of these must not change the decision:
     - key order shuffled;
     - whitespace and newlines added;
     - a key spelled with `\u` escapes (`"type"` == `"type"`);
     - the same request sent twice (determinism);
     - the batch reordered, if the spec says order does not matter;
     - unknown extra fields added, if the spec ignores them.
     
     A batch of N events should equal N single-event requests, if the spec allows splitting.
  5. **Skip today:**
     - RESTler (stateful dependency inference brings no value for one stateless POST);
     - proptest or Hypothesis harnesses (setup cost);
     - Schemathesis, unless an OpenAPI file already exists (writing one eats the hour, and installing tools is out of scope).
- Differential testing against Python `json` is a trap. Python's json module accepts `NaN` and `Infinity` by default [unverified, prior knowledge], so it is not a valid oracle for "must reject."

### Gaps
- I found no study that measures technique ROI within a 1-hour budget specifically. The ranking above is an inference from the study's 1-hour tool runs.

## Q2. Concrete malformed-input classes and probe catalogue

### Takeaway
The probes to run come from JSONTestSuite's categories:
- numbers: huge, overflow, NaN/Inf, leading zeros;
- UTF-8 and surrogate problems, and BOMs;
- truncated documents, trailing commas, extra data;
- deep nesting.

Add HTTP-layer probes: Content-Type variants, empty or oversized bodies, wrong methods, unknown routes. Every one must return the spec's JSON error. None may return a plain-text 4xx or a 5xx.

### Cited Findings
- JSONTestSuite is "a comprehensive test suite for RFC 8259 compliant JSON parsers," the appendix to "Parsing JSON is a Minefield." — [nst/JSONTestSuite](https://github.com/nst/JSONTestSuite)
  - File prefixes: `y_` must be accepted, `n_` must be rejected, `i_` is implementation-defined.
  - Its runner counts an exit code above 1 as a crash and anything over 5 s as a timeout.
  - `test_transform/` covers huge numbers, dictionaries with similar keys, NULL characters, and escaped invalid strings.
- Implementation-defined (`i_`) files in `test_parsing/`. A server may accept or reject these, but it must not crash: — [JSONTestSuite test_parsing listing](https://api.github.com/repos/nst/JSONTestSuite/contents/test_parsing)
  - Numbers: `i_number_huge_exp`, `i_number_real_pos_overflow`, `i_number_real_underflow`, `i_number_too_big_pos_int`, `i_number_too_big_neg_int`, `i_number_very_big_negative_int`.
  - Surrogates: `i_string_1st_surrogate_but_2nd_missing`, `i_string_invalid_lonely_surrogate`, `i_string_lone_second_surrogate`, `i_object_key_lone_2nd_surrogate`.
  - Invalid UTF-8: `i_string_invalid_utf-8`, `i_string_UTF-8_invalid_sequence`, `i_string_overlong_sequence_2_bytes`, `i_string_truncated-utf-8`, `i_string_iso_latin_1`.
  - Encodings and BOM: `i_string_utf16LE_no_BOM`, `i_string_UTF-16LE_with_BOM`, `i_structure_UTF-8_BOM_empty_object`.
  - Nesting: `i_structure_500_nested_arrays`.
- Must-reject (`n_`) examples: — [JSONTestSuite listing](https://api.github.com/repos/nst/JSONTestSuite/contents/test_parsing)
  - NaN and infinity: `n_number_NaN`, `n_number_-NaN`, `n_number_Inf`, `n_number_+Inf`, `n_number_infinity`, `n_number_minus_infinity`.
  - Commas: `n_array_extra_comma`, `n_array_double_extra_comma`, `n_array_comma_after_close`.
  - Leading zeros: `n_number_-01`, `n_multidigit_number_then_00`.
  - Malformed numbers: `n_number_hex_1_digit`, `n_number_U+FF11_fullwidth_digit_one`, `n_number_++`, `n_number_expression`.
  - Truncated: `n_array_unclosed`, `n_incomplete_true`.
  - Invalid UTF-8: `n_array_invalid_utf8`.
  - Bad separators: `n_array_colon_instead_of_comma`, `n_array_spaces_vertical_tab_formfeed`.
- Schemathesis negative mode targets malformed or undeclared Content-Type, missing required fields, invalid payloads and undeclared methods (expects 405). — [Schemathesis checks](https://schemathesis.readthedocs.io/en/stable/reference/checks/)

### Inferences: probe catalogue (send each to POST /decide on localhost; expected error codes are suggestions to settle against SPEC.md)

**A. Body is not parseable JSON → expect `400 {"error":"MALFORMED_JSON"}`**

| Probe body | Notes |
|---|---|
| (empty body, with `Content-Type: application/json`) | EOF |
| `{` / `{"type":"x"` / `[` | truncated |
| `{"a":1,}` / `[1,]` | trailing comma |
| `{"a":1}//c` / `/*c*/{}` | comments |
| `{'a':1}` / `{a:1}` | single quotes, unquoted key |
| `{"a":NaN}` / `{"a":Infinity}` / `{"a":-Infinity}` | serde_json rejects these [unverified] |
| `{"a":01}` / `{"a":+1}` / `{"a":.5}` / `{"a":1.}` / `{"a":0x10}` | illegal number forms |
| `{"a":1}{"b":2}` / `{"a":1} x` / `{} []` | trailing data; serde_json `from_slice` errors "trailing characters" [unverified] |
| `EF BB BF` + `{}` (UTF-8 BOM) | serde_json does not strip BOMs, so this should be a syntax error [unverified] |
| Raw invalid UTF-8 byte `FF` inside a string; overlong `C0 AF` | serde_json `from_slice` validates UTF-8 [unverified] |
| `"\uD800"` lone surrogate in a value or key | serde_json errors "lone leading surrogate" [unverified]. Check whether it lands in syntax (400) or data |
| A literal tab or newline inside a string (unescaped control char) | must reject per RFC 8259 |
| `[[[[…` 129+ levels and 100k levels | serde_json default recursion limit is 128 and gives "recursion limit exceeded" ([Mozilla bug citing serde_json](https://bugzilla.mozilla.org/show_bug.cgi?id=1990313)). Make sure it is a 400 JSON error, not a stack overflow. |
| UTF-16LE body | must not 500 |
| Whitespace only: `   ` / `\n` | EOF |

**B. Parseable JSON, wrong shape → `MISSING_FIELD` / `INVALID_FIELD` / `UNKNOWN_TYPE` (settle 400 vs 422 per spec)**

| Probe | Ambiguity to settle in RULES.md |
|---|---|
| Top-level `null`, `[]`, `"str"`, `123`, `true` | Is this MALFORMED_JSON or INVALID_FIELD? Default axum/serde treats it as a *data* error (422) [unverified] |
| `{}` | MISSING_FIELD |
| Each required field deleted, one at a time | MISSING_FIELD |
| Each required field `null` | Missing or invalid? With `Option<T>` serde treats null as absent, so null silently becomes "missing" [unverified] |
| Each field with the wrong JSON type (`"5"` for a number, `5` for a string, `{}` / `[]` for a scalar, `"true"` for a bool, `0`/`1` for a bool) | INVALID_FIELD |
| Numbers: `1.0`, `1e3`, `1E3`, `-0`, `0`, `-1`, `2^31`, `2^53+1`, `2^63` (9223372036854775808), `2^64` (18446744073709551616), `1e309`, `123e-400` | serde_json treats any fraction or exponent as a float, so `1.0` and `1e3` fail for integer fields with "invalid type: floating point" ([serde_json Number docs](https://docs.rs/serde_json/1.0.81/serde_json/struct.Number.html); [de.rs](https://docs.rs/serde_json/1.0.150/src/serde_json/de.rs.html)). Is `1e3` == `1000` per spec? |
| `type` field: `""`, `" "`, `"FOO"` (case), `"foo "` (trailing space), unknown value, a number, `null` | UNKNOWN_TYPE vs INVALID_FIELD vs MISSING_FIELD |
| Key-case variants (`"Type"`), keys with BOM or zero-width chars | treated as unknown keys, so the required field counts as missing |
| Duplicate key `{"type":"a","type":"b"}` | Derived structs fail with serde's "duplicate field `type`" error ([serde duplicate_field via derive expansion](https://gist.github.com/lawliet89/23ee158224fd688747b429f6ab3775de)). `Value`/Map probably keeps the last value [unverified]. Pick one behaviour and log it. |
| Extra unknown fields | Ignored by default unless `deny_unknown_fields` ([serde attrs](https://codebrowser.dev/rust/crates/serde_derive/src/internals/attr.rs.html)). Spec decides. |
| Strings: `""`, `"   "`, 10k chars, emoji, RTL, `\u0000`, `​` | length and blank rules |
| Arrays (events): `[]`, one element, 10k elements, a `null` element, mixed types, nested `[[...]]` | Is an empty batch valid? Is the error reported for the first bad element? |
| Timestamps: `Z` vs `+00:00` vs `+06:00`, fractional seconds, no zone, lowercase `t`/`z`, `2026-02-30`, `23:59:60`, epoch integer, year 0000 or 10000 | RFC 3339 strictness |
| Two errors in one body (bad type on field A and field B missing) | **Validation order**: serde reports the first error in *document* order, and "missing field" only at the end of the object [unverified]. That can contradict the spec's priority. |

**C. HTTP-layer probes**

| Probe | Must return |
|---|---|
| No Content-Type; `text/plain`; `application/x-www-form-urlencoded`; `multipart/form-data` | Spec JSON error (bare axum `Json` gives a plain-text 415) |
| `application/json; charset=utf-8`, `APPLICATION/JSON`, `application/json;charset=UTF-8`, `application/vnd.x+json` | Should be accepted. axum accepts `application/json` "or similar" ([axum Json docs](https://docs.rs/axum/latest/axum/struct.Json.html)); exact `+json`/case handling unverified |
| Body > 2 MB | axum's default limit is 2 MB ([DefaultBodyLimit](https://docs.rs/axum/latest/axum/extract/struct.DefaultBodyLimit.html)). The rejection body is plain text, so map it. |
| `GET /decide`, `PUT /decide`, `DELETE /decide`, `POST /health`, `OPTIONS /decide` | 405 with a JSON body. Schemathesis expects 405 for undeclared methods ([checks](https://schemathesis.readthedocs.io/en/stable/reference/checks/)) |
| `/decide/` (trailing slash), `/Decide`, `/decide?x=1`, `//decide`, `/unknown` | 404 JSON, or 200 for the query-string case. axum 0.8 does not redirect a trailing slash [unverified] |
| `HEAD /health` | axum `get` also answers HEAD [unverified] |
| `Transfer-Encoding: chunked` body; `Expect: 100-continue` | must work like a normal body |
| 50–200 concurrent `/decide` plus `/health` during load on 1 vCPU | p99 latency budget, no 5xx, `/health` stays fast |

### Gaps
- The JSONTestSuite listing I fetched was truncated, so I did not see the `y_` files (top-level scalars, `-0`, duplicate keys), the comment, BOM or empty-input `n_` files, or the total count.
- The "Parsing JSON is a Minefield" article URLs on seriot.ch returned 404, so I could not quote it directly.
- Not confirmed in this session (probe locally): serde_json on BOM, lone surrogates, `-0` (integer 0 or float -0.0?), 2^64 into `u64`/`i64`, and duplicate keys into `Value`.

## Q3. serde_json / axum 0.8 defaults that produce non-JSON error bodies

### Takeaway
Every built-in axum rejection returns `(status, String)`, which is a plain-text body. A bare `Json<T>` extractor fails the grader on every malformed input: wrong status (415/422 where the spec likely wants 400) and a non-JSON body. The only safe pattern:
1. Take the body as `Bytes` (or a custom `ApiJson`).
2. Parse to `serde_json::Value`.
3. Validate by hand in the spec's priority order.
4. Map every rejection, including 413, 404 and 405, to the spec JSON.

### Cited Findings
- axum 0.8.9 `JsonRejection` has four variants: `JsonDataError`, `JsonSyntaxError`, `MissingJsonContentType` and `BytesRejection`. It is `#[non_exhaustive]` and offers `body_text()` and `status()`. — [docs.rs JsonRejection](https://docs.rs/axum/latest/axum/extract/rejection/enum.JsonRejection.html)
- Status and body per rejection type: — [axum rejection.rs](https://raw.githubusercontent.com/tokio-rs/axum/main/axum/src/extract/rejection.rs)

  | Rejection | Status | Body text |
  |---|---|---|
  | `JsonDataError` | **422** | "Failed to deserialize the JSON body into the target type" |
  | `JsonSyntaxError` | **400** | "Failed to parse the request body as JSON" |
  | `MissingJsonContentType` | **415** | "Expected request with `Content-Type: application/json`" |
  | `FailedToDeserializeQueryString` | 400 | (not recorded) |
  | `MissingPathParams` | **500** | (not recorded) |
- For rejections that wrap an error, `body_text()` is the `Display` output "{body}: {inner serde error}". `into_response` returns `(status, body_text).into_response()`, a String body, which is plain text [the content type itself is unverified]. Rejections are logged only at TRACE level, target `axum::rejection`, with the `tracing` feature on. — [axum-core macros.rs](https://raw.githubusercontent.com/tokio-rs/axum/main/axum-core/src/macros.rs)
- The `Json` extractor rejects in these cases: — [axum Json docs](https://docs.rs/axum/latest/axum/struct.Json.html)
  - no `Content-Type: application/json` "(or similar)";
  - invalid JSON syntax;
  - valid JSON that does not deserialize into the target type;
  - body buffering fails.
  
  A response-serialization failure gives a 500 with a plain error-message body (same source).
- `DefaultBodyLimit`: — [DefaultBodyLimit docs](https://docs.rs/axum/latest/axum/extract/struct.DefaultBodyLimit.html)
  - `Bytes`, `String`, `Json` and `Form` reject bodies over **2 MB** by default.
  - The limit applies per extractor, not globally.
  - `DefaultBodyLimit::max(n)` or `::disable()` changes it, per route or per router.
  - tower-http's `RequestBodyLimit` is the global alternative.
  - The docs do not state the status code.
- serde_json's default recursion limit is 128 ("recursion limit exceeded"). Lifting it needs the `unbounded_depth` feature. — [Mozilla bug 1990313](https://bugzilla.mozilla.org/show_bug.cgi?id=1990313)
- serde_json does not count a number with a decimal point as an integer: `as_u64` on `256.0` is `None`. — [serde_json Number docs](https://docs.rs/serde_json/1.0.81/serde_json/struct.Number.html)
- serde ignores unknown fields unless the container has `deny_unknown_fields`. — [serde_derive attr.rs](https://codebrowser.dev/rust/crates/serde_derive/src/internals/attr.rs.html)

### Inferences
- **Status code to expect from bare `Json<T>` for each input class** [unverified; axum splits by serde_json error category, Data vs Syntax/Eof]:
  - missing field, wrong type, unknown enum variant, duplicate field, top-level `null`/`[]` against a struct → **422** plain text;
  - truncated body, trailing comma, NaN, BOM, trailing characters, recursion limit → **400** plain text;
  - no or wrong Content-Type → **415** plain text;
  - body > 2 MB → **413** plain text, from `BytesRejection` / length limit (the exact text is unverified).
  
  If the spec wants 400 for all validation errors, every 422 is a lost test.
- **Defaults that leak non-JSON bodies**:
  1. `Json`/`Path`/`Query` rejections (plain text).
  2. The router's unmatched-route 404 (empty body) and wrong-method 405 (empty body plus an `Allow` header) [unverified]. Fix with `.fallback(handler)` and a `method_not_allowed_fallback`.
  3. 413 from the body limit.
  4. Panics. Without `tower_http::catch_panic::CatchPanicLayer` hyper drops the connection, and with it you still have to map the response to JSON [unverified].
  5. Timeouts from `tower_http::timeout` (408 with an empty body) [unverified].
  6. Azure App Service front-end errors (502/503 HTML) when the app is cold or crashing. App code cannot fix these, so keep the app warm and alive.
- **Error code is decided by the first serde error, not by the spec's priority.** Example: `{"type":"bogus"}` with an internally tagged enum gives "unknown variant" even if other required fields are missing. A field with the wrong type earlier in the document gives "invalid type" before "missing field" is ever checked. Parse to `serde_json::Value`, then check in this order:
  1. parse (MALFORMED_JSON)
  2. top level is an object
  3. required keys present (MISSING_FIELD)
  4. types and values (INVALID_FIELD)
  5. `type` in the known set (UNKNOWN_TYPE)
  
  Swap steps 3–5 if the spec orders them differently.
- **Do not string-match serde messages** like "missing field" to choose the error code. The message format can change between serde versions and can be confused by user-controlled key names.
- **Do not enable serde_json `arbitrary_precision`** unless you need exact big numbers. It changes the internal `Number` representation [unverified], and huge integers then flow through as strings.
- `float_roundtrip` and `arbitrary_precision` are feature flags. Under defaults, integers above u64 or below i64 become f64 [unverified]. A spec field "integer" then sees `18446744073709551616` as a float, giving INVALID_FIELD rather than an overflow panic. That is good, but verify it.

### Gaps
- Not confirmed from source this session:
  - the exact `BytesRejection` / `LengthLimitError` status and text (I believe 413 "Failed to buffer the request body: length limit exceeded");
  - whether a String response carries `Content-Type: text/plain; charset=utf-8`;
  - which serde_json error category the recursion limit and lone-surrogate errors map to (400 vs 422).
- Whether axum 0.8.9's JSON content-type check is case-insensitive and accepts `+json` suffixes.

## Q4. Lessons from graded API events about hidden tests

### Takeaway
Graders check **status codes first**. They probe non-existent resources (404), invalid enum and length values (422/400), non-integer numbers and readiness (a polling window before the load test), all under tight CPU and memory caps. Body exactness varies by event. Our grader checks error strings exactly, so the body must be treated as strictly as the status.

### Cited Findings
- **Rinha de Backend 2024-Q1 (Brazil):** — [zanfranceschi/rinha-de-backend-2024-q1](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
  - A successful transaction "obrigatoriamente" returns **200**.
  - **422** for: a debit that would breach the limit, `descricao` outside 1–10 characters, `tipo` not in {c, d}.
  - A non-integer `valor` may get **422 or 400**.
  - **404** for any non-existent client id. Only ids 1–5 exist, so id 6 must be 404. Returning 200 with a "not found" body, or 204, is explicitly penalized.
  - Bodies of 422 and 404 responses were *not* tested there. Status codes were the critical check.
  - Readiness: the harness polled `GET /clientes/1/extrato` every 2 s for up to **40 s** before the load test.
  - Limits: **1.5 CPU and 550 MB** in total across all containers.
  - The test environment was Linux x64.
- Rinha's load test was Gatling (Scala), later ported to k6 by the community. It also included a balance/limit consistency check: a balance must never drop below -limit. — [rinha2-back-end-k6](https://jonathanperis.github.io/rinha2-back-end-k6/); [DEV: Backend cockfight 2024-Q1](https://dev.to/noriller/backend-cockfight-2024-q1-1h1c)
- **Code Samurai 2024 (Dhaka University CSE / BJIT):** — [Code Samurai guideline](https://codesamuraibd.net/public/hackathon-guideline) (cited via this repo's prior research notes); [team repo, mock round](https://github.com/Sadman-Mehrab/code-samurai-2024/tree/main/code-samurai-mock)
  - The mock contest (a Books CRUD with filter and sort) was "mandatory for preliminary round eligibility," which made teams rehearse the submission pipeline.
  - The preliminary covered stations, trains, users and wallets.

### Inferences
- Hidden tests in these events cluster on a few patterns. Likely analogues for `/decide`:
  - **"Resource just past the seeded range"** (id 6 when 1–5 exist), applied to unknown `type` values and unknown entity ids inside events;
  - **"value just past the length or range bound"** (11-character `descricao`);
  - **"right shape, wrong number kind"** (`1.5` or `"10"` for an integer);
  - **"consistency under concurrency"** (never violate an invariant under parallel requests).
  
  For `/decide`, also probe:
  - the batch-size boundary;
  - each numeric field at min-1, min, max and max+1;
  - each enum one character off or with different case;
  - and identical concurrent requests, which must give identical decisions.
- The readiness check implies the service must answer `/health` within seconds of a cold start. On Azure B1, set Always On; a cold start can exceed a short grader window.
- Rinha tolerated 400 or 422 for one case only because its spec said so. Where SPEC.md is silent, choose by the spec's examples and log the choice in RULES.md Assumptions.

### Gaps
- I found no public post-mortem listing the hidden test cases of Code Samurai or BUET/BUP CSE Fest. The patterns above come from public specs and team repos, not from leaked hidden tests.
- Rinha's Gatling simulation source (`RinhaBackendCrebitosSimulation.scala`) was not read, so its exact negative-test payloads are not listed here.
