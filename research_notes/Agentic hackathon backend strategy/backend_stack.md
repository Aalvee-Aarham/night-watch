# Backend stack and performance configuration for an AI-written, test-graded REST/JSON API (state as of 2026-12-10)

Scope: the API is written by Claude Code in under 4 hours from a spec and graded by automated HTTP tests (exact status codes, bodies, field names and types, edge cases, response time). It runs on about 1 vCPU and 1 GB RAM on Azure for Students for about 4 days. The dev machine is Windows 11 + Git Bash with Azure CLI, Python 3.14 and Node 26, and no Rust or Docker.

Legend: **Cited Findings** were checked against the linked source in this session. **Inferences** come from those findings plus training knowledge. Inference items marked "(verify)" were not re-checked against a source in this session, so confirm them with a quick test before relying on them.

---

## Q1. Which language/framework: Rust (axum vs actix-web), Go (net/http, Gin, Fiber), Python (FastAPI) or Node/Bun (Fastify, Hono, Elysia)? Benchmarks, iteration time, LLM reliability and a recommendation

### Takeaway
Raw throughput does not decide this. All the candidates except Python handle thousands of requests per second on one core. Rust/axum has the highest throughput, the steadiest tail latency and the lowest memory. Python/FastAPI is about an order of magnitude slower per core and has a poor p99.
Current evidence does not show Claude-class agents doing worse in Rust than in Go. On SWE-bench Multilingual, Rust had the highest resolve rate of the 9 languages.
**Recommendation:** use Rust stable + axum 0.8.9, but only if the toolchain, CI build and deploy path are set up and smoke-tested before the 4-hour clock starts. Cloud builds through ACR Tasks (`az acr build`) are blocked on Azure for Students; see Q5. If that preparation can't be done, Go 1.27 + net/http is the lower-risk choice. Avoid FastAPI if response time under load is graded on 1 vCPU.

### Cited Findings
**Current benchmarks (TechEmpower has shut down, so Sharkbench is the freshest maintained source found)**
- Sharkbench web benchmark, last updated 2026-12-08. Setup: Intel Core Ultra 5 325, Linux; workload is concurrent HTTP requests, I/O and JSON de/serialization; the page gives no CPU or memory limit. Results as requests/s · median latency · stability (median/P99 ratio, higher is better) · memory · build time:
  - Rust **axum 0.8.9** (Rust 1.98.1): 26,670 · 1.2 ms · 74.13% · 16.5 MB · 26.69 s
  - Rust **actix-web 4**: 23,631 · 1.3 ms · 69.61% · 17.8 MB · 33.59 s
  - Go **Gin 1 (Go 1.20, old)**: 10,053 · 2.9 ms · 47.90% · 19.1 MB · 33.28 s
  - **Bun.serve** (Bun 1): 19,809 · 1.0 ms · 3.73% · 52.4 MB · 1.12 s
  - **Fastify 4 on Bun**: 19,129 · 1.0 ms · 3.97% · 76.6 MB; **Fastify 4 on Node 16**: 14,334 · 1.8 ms · 9.94% · 231.3 MB
  - **Express 5 on Node 22**: 15,270 · 2.0 ms · 29.45% · 228.4 MB
  - **FastAPI 0.108 + Uvicorn (Python 3.8, old)**: 792 · 32.9 ms · 20.81% · 63.3 MB · 8.55 s
  - Go net/http (stdlib), Fiber, Hono and Elysia are not listed. — [Sharkbench web](https://sharkbench.dev/web)
- **TechEmpower Round 23 was the last official round.** It was announced complete on Feb 11, 2025, and the previous-rounds page dates it 2025-02-24. — [TFB issue #9589](https://github.com/TechEmpower/FrameworkBenchmarks/issues/9589); [TFB previous rounds](https://www.techempower.com/benchmarks/#section=previous-rounds)
- **TechEmpower Framework Benchmarks was sunset on Mar 24, 2026.** The repo was archived read-only and no Round 24 was ever released. — [TFB issue #10932 "Sunsetting the TechEmpower Framework Benchmarks"](https://github.com/TechEmpower/FrameworkBenchmarks/issues/10932)
- Round 23 tested axum 0.7.x, not 0.8. axum + tokio_postgres did well in Fortunes, while the SQLx and deadpool variants "did so much worse". — [axum discussion #3266](https://github.com/tokio-rs/axum/discussions/3266)
- A secondary blog claims that in Round 23 actix-web was about 1.5x faster than Go Fiber and about 19x faster than Laravel. It gives no numbers, so treat it as low reliability. Another blog misdates Round 23 to January 2026 and compares versions that weren't tested, so it's unreliable. — [Medium: Actix-web vs Axum in 2026](https://medium.com/@abhinav.dobhal/actix-web-vs-e1e019714542); [sharpskill.dev](https://sharpskill.dev/en/blog/rust/rust-actix-web-vs-axum-comparison)
- **Rinha de Backend 2025 (3rd edition).** The task was a payment-routing intermediary in front of two unstable payment processors. Score = profit, with a 35% fine for inconsistencies and a p99 bonus of `(11 − p99_ms) × 0.02`. — [official repo](https://github.com/zanfranceschi/rinha-de-backend-2025)
- The winner used **TypeScript/Node.js + Redis**: p99 2.55 ms (17% bonus), 90,591 payments processed. — [winner write-up](https://ricassiocosta.me/2025/08/como-venci-a-rinha-de-backend-2025/). This conflicts with an X post that lists the top-10 languages as Elixir, Node, Node, C#, C++, C#, Elixir, Assembly, Rust, C#, putting Elixir first. — [X post @bmacabeus](https://x.com/bmacabeus/status/1958098661423943680)

**LLM and agent reliability by language**
- **SWE-bench Multilingual** (300 tasks, 42 repos, 9 languages): Rust 25/43 resolved (**58.14%**), the highest resolution rate of any language for SWE-agent, even though Rust patches change more lines on average. Go 13/42 (**30.95%**). The Rust tasks include 7 from **axum** and 9 from **tokio**. — [swebench.com/multilingual](https://www.swebench.com/multilingual.html)
- **Multi-SWE-bench** (ByteDance, 8 languages): "Go and Rust exhibit inconsistent results", and the best agent reaches only about 12.13% on Rust. — [arXiv 2504.02605](https://arxiv.org/pdf/2504.02605); [NeurIPS 2025 slides](https://neurips.cc/media/neurips-2025/Slides/121692.pdf)
- **Multi-SWT-Bench** (2026, reproduction-test generation): GPT-5.6 Luna scored Go 33.33 vs Rust 53.33; Claude Sonnet 5 scored Go 17.78 vs Rust 44.44. Go and C++ were below the overall average in all 12 configurations. — [arXiv 2609.34752](https://arxiv.org/pdf/2609.34752)
- **Rust-SWE-bench:** 32.6% of agent-generated compile errors come from Rust's type/trait system. Agents also fail to model repository-wide structure. — [ACM 10.1145/3744916.3773108](https://dl.acm.org/doi/10.1145/3744916.3773108)
- In a study of 86,726 erroneous LLM code samples, ownership/lifetime errors made up 16.7% of the Rust errors. — [alphaXiv 2608.00661](https://www.alphaxiv.org/abs/2608.00661)
- Compiler-feedback repair loops fix about 55–62% of Rust compile failures (SafeTrans: Llama3 58.1%, Qwen2.5-Coder 62.5%, DeepSeek-Coder 55.6%), and earlier work peaked at about 74%. — [SafeTrans arXiv 2505.10708](https://arxiv.org/pdf/2505.10708); [RustMap arXiv 2503.17741](https://arxiv.org/pdf/2503.17741)
- **Armin Ronacher, "Agentic Coding Recommendations"** (June 12, 2025): "I strongly recommend Go for new backend projects." His reasons are explicit context passing, cached incremental tests, simplicity, structural interfaces and low ecosystem churn. He says agents struggle with Python "magic" (pytest fixture injection, wrong event loop in async code), that slow interpreter startup slows the agent loop, and that Rust agents sometimes get the `cargo test` invocation wrong. — [lucumr.pocoo.org](https://lucumr.pocoo.org/2025/6/12/agentic-coding/)

### Inferences
**Decision matrix** (numbers are from Sharkbench above; other cells are inference)

| Criterion | Rust + axum 0.8.9 | Go 1.27 net/http (or Gin) | Node/Bun (Fastify/Hono/Elysia) | Python FastAPI |
|---|---|---|---|---|
| Throughput / median latency (1 core class) | Best (26.7k rps, 1.2 ms) | About 2.5x lower (Gin 10k on old Go 1.20) | 14–20k rps, 1–2 ms | Far lower (792 rps, 33 ms; old versions) |
| Tail stability (median/P99) | 74%, best | 48% | 4–29%, so p99 is 3–25x the median (GC) | 21% |
| Memory | About 17 MB | About 19 MB | 52–231 MB | About 63 MB |
| Edit-compile-run loop for the agent | Incremental debug build in seconds; clean release about 27 s+ (verify on CI) | About 1–2 s (verify) | No compile | No compile |
| Windows to Linux artifact with no Docker | Needs rustup + a host linker (MSVC Build Tools or the GNU toolchain) + cargo-zigbuild, or CI | `GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build`, no extra tools | Ship source | Ship source |
| JSON type strictness by default | Strict: `"5"` and `5.0` are rejected for `i64`; empty `Vec` serializes as `[]` | Strict types, but a nil slice marshals as `null` and missing fields become zero values | Depends on schema; Fastify/Ajv coerces types by default (verify) | Pydantic lax mode coerces `"5"` to 5 (verify) |
| Default error responses | `text/plain` 400/415/422, must override (Q2) | `text/plain` 400/404/405, must override | Framework-specific JSON shapes | `{"detail": ...}` with 422, plus 307 trailing-slash redirects |
| Evidence on LLM proficiency | SWE-bench ML Rust 58% (highest) | Go 31%, though practitioners recommend it | Very large training corpus | Very large corpus; agents trip on "magic" |

- **The extra risk with Rust is setup and packaging, not code generation.** Agents writing greenfield axum handlers use owned types and `Arc<State>`, so lifetime errors are rare. The usual compile-loop traps are specific to axum:
  - the opaque "`Handler<_, _>` is not satisfied" error (fix it by adding `#[axum::debug_handler]`)
  - putting the body extractor anywhere but last
  - holding a `std::sync::MutexGuard` across `.await`, which makes the future `!Send` and fails to compile
  - writing axum 0.7 syntax (Q6)
  All of these fail loudly at compile time or at startup, and none ship silently.
- **Rust's exact-match advantage:** serde is strict about types, `Vec` always serializes as `[]`, and `Option` serializes as `null`. In Go, `null`-instead-of-`[]` and missing-vs-zero bugs are a classic way to fail hidden tests.
- **Response time:** "thousands of requests" over 4 days is trivial for Rust, Go or Bun. Network round-trip time to Azure (tens of ms) will dominate the measured latency, and the framework gap of 1–3 ms won't matter. The exceptions are Python under concurrent load, and p95/p99 scoring, where Node/Bun GC spikes and Python queueing show up.
- **Rinha lesson:** at contest scale, correct logic and architecture beat language speed. The 2025 winner was Node.js.
- **axum vs actix:** pick **axum**. Performance is the same in practice (axum is slightly ahead on Sharkbench). axum is maintained by the tokio team and plugs into tower-http middleware (timeout, catch-panic, normalize-path). It also appears in SWE-bench training-style tasks. actix's attribute-macro routing and its separate `*Config` error handlers add more ways to get things wrong (Q2).
- **Fallback trigger:** switch to **Go 1.27 + net/http** (stdlib only, plus `modernc.org/sqlite` if needed) if any of these is not proven before the hackathon: (a) the toolchain is installed, (b) a CI workflow builds and deploys a hello-world axum image, (c) the Q2 skeleton compiles. If you choose Go, apply its gotchas from the table below.
- **Cross-language gotchas that cause exact-match failures (all verify)**

| Stack | Gotcha | Fix |
|---|---|---|
| Go encoding/json (v1 API, also in Go 1.27) | A nil slice marshals as `null` | Initialize with `[]T{}` |
| Go encoding/json (v1 API, also in Go 1.27) | Unknown fields are ignored | Use `DisallowUnknownFields()` if the spec rejects them |
| Go encoding/json (v1 API, also in Go 1.27) | A missing field becomes the zero value | Use pointer fields or a `map[string]any` |
| Go encoding/json (v1 API, also in Go 1.27) | Numbers in `any` decode as float64 | Use `UseNumber()` |
| Go encoding/json (v1 API, also in Go 1.27) | Decoding matches keys case-insensitively | Use v2 or validate keys |
| Go encoding/json (v1 API, also in Go 1.27) | `json.NewDecoder(r.Body).Decode` accepts trailing garbage | `io.ReadAll` + `json.Unmarshal`, or check `dec.More()` |
| Go ServeMux (1.22+) | Automatic 405 with an `Allow` header but a plain-text body | Wrap the mux to rewrite 404/405 responses |
| Go ServeMux (1.22+) | 404 body is `404 page not found` in plain text | Wrap the mux to rewrite 404/405 responses |
| Go ServeMux (1.22+) | A catch-all `/` handler swallows what should be 405s | Wrap the mux instead of adding a catch-all |
| Go `http.Server` | Timeouts default to zero | Set `ReadHeaderTimeout`, `WriteTimeout` and `IdleTimeout` |
| FastAPI | `RequestValidationError` returns 422 with `{"detail":[...]}`, including for malformed JSON | Override with `@app.exception_handler(RequestValidationError)` |
| FastAPI | 404/405 bodies are `{"detail":"Not Found"}` | Override the Starlette `HTTPException` handler |
| FastAPI | `redirect_slashes=True` turns `/items/` into a 307 | Set `redirect_slashes=False` |
| FastAPI (Pydantic v2) | Lax coercion: `"5"` becomes int, `"true"` becomes bool | `ConfigDict(strict=True)` or `StrictInt`/`StrictStr` |
| FastAPI | One Uvicorn worker on 1 vCPU | Accept the throughput ceiling |
| Fastify | Default Ajv uses `coerceTypes`/`removeAdditional` | Change the Ajv options |
| Fastify | A response schema silently drops undeclared fields | Declare every field in the schema |
| Fastify | Validation errors return 400 `{statusCode, code, error, message}` | Use `setErrorHandler` and `setNotFoundHandler` |

### Gaps
- I found no 2025–2026 benchmark that runs current Go 1.27 net/http or Fiber, FastAPI on Python 3.13/3.14, Hono or Elysia under a 1 vCPU / 1 GB limit. Sharkbench's Go and Python rows use old runtimes (Go 1.20, Python 3.8, FastAPI 0.108) and probably understate them.
- I couldn't extract per-framework numbers from TechEmpower Round 23, because the results UI is rendered with JavaScript.
- I found no study that measures greenfield REST-API generation success by language for Claude models. The benchmarks above measure repo-level bug fixing or test generation. The model behind SWE-bench Multilingual's SWE-agent run is probably Claude 3.7 Sonnet, but I didn't confirm that.
- The Rinha 2025 resource limits, which I recall as about 1.5 CPU / 350 MB, and the full official ranking were not fetched. Search snippets claimed the best Python entry placed 34th of 432 participants, but I never opened the source.

---

## Q2. Rust/axum exact spec conformance: serde naming and nulls, numeric types, overriding extractor rejections (JSON, Path, Query), 404, 405, trailing slashes, and actix-web equivalents

### Takeaway
axum's built-in rejections return **`text/plain` bodies** with status codes that rarely match a spec:
- JSON type/missing-field errors: **422**
- Malformed JSON: **400**
- Missing `Content-Type`: **415**
- Bad path param: **400** with the body "Invalid URL: …"
- Bad query: **400**

Unknown routes get a 404 and wrong methods get a 405, both with empty bodies. Route every input through one `ApiError` type:
- A derived `AppJson<T>` extractor with `rejection(ApiError)` for bodies
- `Path<String>` parsed by hand for path params
- `.fallback(...)` for unknown routes
- `.method_not_allowed_fallback(...)`, called **after** the routes

For per-field error messages, extract `AppJson<serde_json::Value>` and validate fields by hand.

### Cited Findings
- axum 0.8.9's `JsonRejection` has the variants `JsonDataError`, `JsonSyntaxError`, `MissingJsonContentType` and `BytesRejection`. It is marked non-exhaustive, so a `match` needs a `_` arm. It has the methods `body_text() -> String` and `status() -> StatusCode`. — [docs.rs JsonRejection](https://docs.rs/axum/latest/axum/extract/rejection/enum.JsonRejection.html)
- Exact defaults in the source (`define_rejection!`):

| Rejection | Status | Body text |
|---|---|---|
| `JsonDataError` | **422** UNPROCESSABLE_ENTITY | "Failed to deserialize the JSON body into the target type" |
| `JsonSyntaxError` | **400** BAD_REQUEST | "Failed to parse the request body as JSON" |
| `MissingJsonContentType` | **415** UNSUPPORTED_MEDIA_TYPE | "Expected request with `Content-Type: application/json`" |
| `FailedToDeserializeQueryString` (Query) | **400** | "Failed to deserialize query string" |
| `MissingPathParams` | **500** | not quoted |
| `MissingExtension` | **500** | not quoted |
| Form: `InvalidFormContentType` | 415 | not quoted |
| Form: `FailedToDeserializeForm` | 400 | not quoted |
| Form: `FailedToDeserializeFormBody` | 422 | not quoted |

  — [axum/src/extract/rejection.rs](https://github.com/tokio-rs/axum/blob/main/axum/src/extract/rejection.rs)
- **Path rejections:** `FailedToDeserializePathParams::status()` returns **400** for the `Message`, `DeserializeError`, `InvalidUtf8InPathParam`, `ParseError`, `ParseErrorAtIndex` and `ParseErrorAtKey` kinds. It returns **500** for `WrongNumberOfParameters` and `UnsupportedType`, which the docs call programmer errors. The 400 bodies have the form `Invalid URL: Cannot parse `abc` to a `u32``. A test asserts the body "Invalid URL: Cannot parse `res` with value `123123-123-123123`: UUID parsing failed: invalid group count: expected 5, found 3", which shows that serde/parse details are included. — [axum/src/extract/path/mod.rs](https://github.com/tokio-rs/axum/blob/main/axum/src/extract/path/mod.rs)
- **Changelog facts:**
  - 0.6.0: query deserialization failures return **400, not 422**. The JSON rejection message shows the failing field path because it uses `serde_path_to_error`.
  - 0.6.2: `body_text`/`status` were added.
  - 0.8.5: **JSON bodies with trailing characters are now rejected** (#3453).
  - `Bytes`-based extractors (`Json`, `Form`, `String`) have a **2 MB default limit**, changed with `DefaultBodyLimit::max`/`disable`.
  - 0.6.0: automatic trailing-slash redirects were removed, which was a breaking change.
  - 0.4.6: 405 responses carry an `Allow` header.
  - 0.7.8 and 0.8.0: `method_not_allowed_fallback` was added.

  — [axum CHANGELOG](https://github.com/tokio-rs/axum/blob/main/axum/CHANGELOG.md)
- **Router docs (0.8.9):**
  - `fallback`: "Fallbacks only apply to routes that aren't matched by anything in the router… if the request hits a valid path but the MethodRouter does not have an appropriate method handler installed, the fallback is not called."
  - `method_not_allowed_fallback`: "Sets a fallback on all **previously registered** MethodRouters… only applies if there is a `MethodRouter` registered for a given path." So call it after the routes.
  - `nest`: a router nested at `/foo` matches `/foo` but not `/foo/`.
  - `/{*key}` doesn't match empty segments.

  — [docs.rs Router](https://docs.rs/axum/latest/axum/routing/struct.Router.html)
- **The official pattern** from the `customize-extractor-error` example:

  ```rust
  #[derive(FromRequest)]
  #[from_request(via(axum::Json), rejection(ApiError))]
  pub struct Json<T>(T);
  ```

  It is paired with `impl From<JsonRejection> for ApiError` (using `rejection.status()` and `rejection.body_text()`) and `impl IntoResponse for ApiError` that returns `(status, axum::Json(json!({...})))`. The example's doc comment lists the alternatives: `WithRejection` from axum-extra, or a hand-written `FromRequest`. — [axum example derive_from_request.rs](https://github.com/tokio-rs/axum/blob/main/examples/customize-extractor-error/src/derive_from_request.rs)
- **Unreleased on axum main (a future 0.9):** "`#[from_request(via(Extractor))]` uses the extractor's rejection type, not `Response`" (#3261). Setting `rejection(ApiError)` explicitly keeps the pattern above stable. — [axum CHANGELOG](https://github.com/tokio-rs/axum/blob/main/axum/CHANGELOG.md)
- **actix-web `JsonConfig`:**
  - The default JSON limit is `2_097_152` bytes (2 MiB).
  - `content_type_required` defaults to **true**. A missing or unparseable `Content-Type` gives `JsonPayloadError::ContentType`. Accepted types are a JSON subtype, a `+json` suffix, or anything your `content_type` predicate allows.
  - The docs example is:

    ```rust
    web::JsonConfig::default()
        .limit(4096)
        .content_type(|mime| mime == mime::TEXT_PLAIN)
        .error_handler(|err, req| {
            error::InternalError::from_response(err, HttpResponse::Conflict().into()).into()
        })
    ```

  — [actix-web types/json.rs](https://github.com/actix/actix-web/blob/master/actix-web/src/types/json.rs)

### Inferences
**Reference skeleton** (written for axum 0.8.9; compile it once before the hackathon to verify)
```rust
// Cargo.toml: axum = { version = "0.8", features = ["macros"] }   # "0.8" will not jump to 0.9
// tokio = { version = "1", features = ["full"] }  serde = { version = "1", features = ["derive"] }
// serde_json = "1"  tower-http = { version = "0.6", features = ["timeout", "catch-panic"] }
use axum::{extract::{rejection::JsonRejection, FromRequest, Path, State},
           http::StatusCode, response::{IntoResponse, Response}, routing::get, Json, Router};
use serde_json::{json, Value};
use std::{sync::{Arc, Mutex, PoisonError}, time::Duration};
use tower_http::{catch_panic::CatchPanicLayer, timeout::TimeoutLayer};

pub struct ApiError(StatusCode, String);
impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        (self.0, Json(json!({ "error": self.1 }))).into_response() // <- copy the spec's error shape exactly
    }
}
impl From<JsonRejection> for ApiError {
    fn from(r: JsonRejection) -> Self {
        let status = match &r {
            JsonRejection::MissingJsonContentType(_) => StatusCode::UNSUPPORTED_MEDIA_TYPE, // or 400 per spec
            JsonRejection::BytesRejection(_) => r.status(), // 413 when over the body limit
            _ => StatusCode::BAD_REQUEST, // syntax (400) AND data/type errors (default 422 -> 400)
        };
        ApiError(status, r.body_text())
    }
}
#[derive(FromRequest)]
#[from_request(via(axum::Json), rejection(ApiError))]
pub struct AppJson<T>(pub T);

fn bad(m: &str) -> ApiError { ApiError(StatusCode::BAD_REQUEST, m.into()) }

#[derive(Default)] struct AppState { next_id: u64, items: std::collections::BTreeMap<u64, Value> }
type Db = Arc<Mutex<AppState>>; // ponytail: one global lock; fine on 1 vCPU, shard if profiling says so

async fn create(State(db): State<Db>, AppJson(body): AppJson<Value>) -> Result<(StatusCode, Json<Value>), ApiError> {
    let o = body.as_object().ok_or_else(|| bad("body must be a JSON object"))?;      // [], "x", null -> 400
    let name = o.get("name").and_then(Value::as_str).filter(|s| !s.trim().is_empty())
        .ok_or_else(|| bad("name is required"))?;
    let qty = o.get("quantity").and_then(Value::as_i64).filter(|n| *n >= 0)      // rejects "5", 5.5, -1, null
        .ok_or_else(|| bad("quantity must be a non-negative integer"))?;
    let mut s = db.lock().unwrap_or_else(PoisonError::into_inner); // never let one panic poison every request
    s.next_id += 1;
    let item = json!({ "id": s.next_id, "name": name, "quantity": qty });
    s.items.insert(s.next_id, item.clone());
    Ok((StatusCode::CREATED, Json(item)))                                           // 201, not default 200
}
async fn get_one(State(db): State<Db>, Path(id): Path<String>) -> Result<Json<Value>, ApiError> {
    let not_found = || ApiError(StatusCode::NOT_FOUND, "not found".into());
    let id: u64 = id.parse().map_err(|_| not_found())?;   // or 400 per spec; avoids axum's text/plain 400
    db.lock().unwrap_or_else(PoisonError::into_inner).items.get(&id).cloned().map(Json).ok_or_else(not_found)
}

#[tokio::main]
async fn main() {
    let app = Router::new()
        .route("/items", axum::routing::post(create))
        .route("/items/{id}", get(get_one))                           // 0.8 syntax: {id}, not :id
        .method_not_allowed_fallback(|| async { ApiError(StatusCode::METHOD_NOT_ALLOWED, "method not allowed".into()) }) // AFTER routes
        .fallback(|| async { ApiError(StatusCode::NOT_FOUND, "not found".into()) })
        .layer(TimeoutLayer::with_status_code(StatusCode::REQUEST_TIMEOUT, Duration::from_secs(10)))
        .layer(CatchPanicLayer::new()) // default panic body is plain text (verify); ::custom(..) for JSON
        .with_state(Db::default());
    let port = std::env::var("PORT").unwrap_or_else(|_| "8080".into());
    let listener = tokio::net::TcpListener::bind(format!("0.0.0.0:{port}")).await.unwrap();
    axum::serve(listener, app).await.unwrap();
}
```
- **Why validate `Value` by hand instead of using typed structs:**
  - It controls the status code, the error message and the field order of checks.
  - It lets you check validation before or after existence in whatever order the spec wants. With multiple extractors, the first rejection wins, and the body extractor must be last.
  - `Value::as_i64` is strict: it returns `None` for `5.0` and for `"5"`.

  Typed `#[derive(Deserialize)]` structs are still fine for responses, and for requests when the spec only wants a generic 400.
- **serde naming:**
  - `#[serde(rename_all = "camelCase")]` on structs.
  - `#[serde(rename_all = "lowercase" | "snake_case" | "SCREAMING_SNAKE_CASE")]` on string enums.
  - `#[serde(rename = "type")]` for keyword fields.
  - An unknown enum string gives "unknown variant …", which axum rejects with 422 by default and `ApiError` maps to 400. (verify)
- **Missing vs explicit null:**
  - Deserializing, an `Option<T>` field treats missing and `null` the same: both become `None`.
  - For PATCH semantics, use `Option<Option<T>>` with `#[serde(default, with = "::serde_with::rust::double_option")]`. Simpler, with no extra crate: `match obj.get("f") { None => keep, Some(Value::Null) => clear, Some(v) => set/validate }`.
  - Serializing, `None` produces `"f": null` unless you add `#[serde(skip_serializing_if = "Option::is_none")]`. Copy whichever the spec's examples show.
  - Doc refs: [serde_with double_option](https://docs.rs/serde_with/latest/serde_with/rust/double_option/index.html), [serde field attrs](https://serde.rs/field-attrs.html). (verify)
- **`deny_unknown_fields`:** serde ignores unknown fields by default. With `deny_unknown_fields`, an extra field becomes an error. It doesn't work with `#[serde(flatten)]`. Use it only if the spec says to reject extra fields, because hidden tests often send extra fields and expect success. [serde container attrs](https://serde.rs/container-attrs.html) (verify)
- **Numbers:**
  - `f64` always serializes with a decimal point (`5.0`), while `i64`/`u64` serialize as `5`.
  - A Python grader that checks `isinstance(x, int)` fails on `5.0`. JS `Number.isInteger(5.0)` passes because the value parses to 5.
  - Use integer types for anything the spec shows as an integer.
  - For money, store integer cents, or use `rust_decimal`. Its **default serde output is a JSON string** (`"10.50"`), so enable the `serde-with-float`/`serde-float` feature to emit a number. ([rust-decimal README](https://github.com/paupino/rust-decimal), verify)
  - Never do money arithmetic in `f64`, because `0.1 + 0.2` gives `0.30000000000000004`.
- **Other exact-match defaults to watch:**
  - Create endpoints usually want 201 and delete endpoints 204 with no body; axum returns 200 unless told otherwise.
  - Empty lists must be `[]`.
  - Every error, including 404 and 405, must be JSON with `Content-Type: application/json`. axum's `Json` sets that header, but the built-in rejections are `text/plain; charset=utf-8`. (verify)
  - `Query<T>` with `?limit=` (empty value) fails to parse `""` into a number and returns 400 text, so take `Query<HashMap<String, String>>` and parse by hand. (verify)
  - `Option<Query<T>>` no longer compiles in 0.8 (Q6).
- **Trailing slashes:** axum is strict, so `/items/` gives a 404 through the fallback. If the spec wants them tolerated, wrap the whole router *outside* routing, because `Router::layer` runs after route matching. Use `NormalizePathLayer::trim_trailing_slash().layer(app)` and serve with `ServiceExt::<Request>::into_make_service(app)`. ([tower-http normalize_path](https://docs.rs/tower-http/latest/tower_http/normalize_path/index.html), verify)
- **405:** the default response is an empty body with an `Allow` header. `method_not_allowed_fallback` only covers routes registered before it is called. If you merge or nest routers later, call it at the end.
- **actix-web equivalents** (verify):
  - Register `.app_data(web::JsonConfig::default().error_handler(...))`, `.app_data(web::PathConfig::default().error_handler(...))` and `.app_data(web::QueryConfig::default().error_handler(...))`. Each handler returns `InternalError::from_response(err, HttpResponse::BadRequest().json(...)).into()`.
  - Add `.default_service(web::to(not_found_json))` for unknown routes.
  - Watch out: attribute-macro routes (`#[get]`) can produce a 404 instead of a 405 for wrong methods, because the method is a resource guard.

### Gaps
- I didn't confirm whether `method_not_allowed_fallback` keeps the `Allow` header on its response. It doesn't matter unless the tests check `Allow`.
- I didn't fetch the status codes for `BytesRejection`, `LengthLimitError` and `FailedToBufferBody` in axum-core. I expect 413 for exceeding the limit; verify with an oversized request.
- I didn't fetch the actix-web `JsonPayloadError` → status mapping, which I recall as 400 by default and 413 for overflow. I also didn't confirm the actix 404-vs-405 behaviour with macros.
- I didn't fetch the exact text of the `define_rejection!` body-detail format (`"<body>: <serde error>"`). The path tests show details are included.

---

## Q3. Response-time guarantees: timeouts, per-request deadlines, body limits, tokio runtime, keep-alive, and blocking calls in async handlers

### Takeaway
Latency on a 1 vCPU box is decided by four things, not by tuning:
- running a `--release` build
- never blocking or holding locks across `.await` in handlers
- keeping per-request logging low
- keeping the process up (no `panic = "abort"`, mutex poisoning ignored)

Add a tower-http `TimeoutLayer::with_status_code(...)` as a safety net and keep axum's default 2 MB body limit, or lower it. The default tokio runtime needs no tuning.

### Cited Findings
- tower-http latest is **0.7.1**. `TimeoutLayer::new(Duration)` has been **deprecated since 0.6.7**; use `TimeoutLayer::with_status_code(StatusCode, Duration)`. By default a timed-out request gets **408 Request Timeout**. The docs don't describe the timeout response body. — [docs.rs tower-http TimeoutLayer](https://docs.rs/tower-http/latest/tower_http/timeout/struct.TimeoutLayer.html)
- axum `Bytes`-based extractors default to a 2 MB limit, which `DefaultBodyLimit::max(n)` or `DefaultBodyLimit::disable()` change. — [axum CHANGELOG](https://github.com/tokio-rs/axum/blob/main/axum/CHANGELOG.md)
- Unreleased axum changes, not in 0.8.9:
  - `axum::serve` applies hyper's default `header_read_timeout` (breaking)
  - `serve` sets `TCP_NODELAY` by default
  - `ListenerExt::limit_connections` and connection-lifetime limits are added

  This implies that 0.8.9's `serve` sets neither the header timeout nor `TCP_NODELAY`. — [axum CHANGELOG](https://github.com/tokio-rs/axum/blob/main/axum/CHANGELOG.md)
- Tail-latency stability (median/P99) on Sharkbench: axum 74%, actix 70%, Gin 48%, FastAPI 21%, Express/Node 22 29%, Bun.serve 3.7%. — [Sharkbench web](https://sharkbench.dev/web)
- The actix-web JSON default limit is 2 MiB. — [actix-web json.rs](https://github.com/actix/actix-web/blob/master/actix-web/src/types/json.rs)

### Inferences
- **Release builds only.** Debug Rust builds are many times slower; the deploy command must use `cargo build --release`. In `[profile.release]`, `lto = "thin"` and `codegen-units = 1` are optional.
- **Do not set `panic = "abort"`.** One handler panic would kill the process and fail every later test. Use `CatchPanicLayer` so panics become 500s. Lock with `lock().unwrap_or_else(PoisonError::into_inner)` so one panic doesn't poison the global mutex for every later request.
- **Blocking work:**
  - A `std::sync::Mutex` held for an in-memory operation (microseconds) is fine inside async handlers. The tokio docs recommend std Mutex when the guard is never held across `.await` ([tokio Mutex docs](https://docs.rs/tokio/latest/tokio/sync/struct.Mutex.html), verify).
  - Move these into `tokio::task::spawn_blocking`: SQLite/rusqlite calls, file snapshot writes, and CPU-heavy work. Password hashing (argon2/bcrypt) can take tens of ms per call and will dominate p99 on 1 vCPU, so use modest parameters.
- **Runtime:** plain `#[tokio::main]` (multi-thread) uses one worker per available core, which is about 1 on 1 vCPU, plus the blocking pool. `flavor = "current_thread"` gains little. Neither needs tuning. (verify)
- **Per-request deadline with a spec-shaped body:** `TimeoutLayer` returns 408 with an empty body. If the spec defines a timeout error, wrap the handler work in `tokio::time::timeout(d, fut)` and map it to `ApiError`. Otherwise set the layer to about 10 s purely as a deadlock and bug guard.
- **Keep-alive / Nagle:** hyper keeps HTTP/1.1 connections alive by default. In 0.8.9 you can enable `TCP_NODELAY` with `axum::serve::ListenerExt::tap_io(|tcp| { let _ = tcp.set_nodelay(true); })` on the `TcpListener`. (verify that this API exists in 0.8.9)
- **Logging:** per-request `info!` to stdout costs CPU on 1 vCPU, and on Container Apps it also feeds billed Log Analytics ingestion. Default to `warn`.
- **Memory:** axum used about 17 MB RSS under benchmark load, so 1 GB gives plenty of headroom. Only the dataset kept in memory matters.
- **Cold starts:** a Rust binary has no JIT warm-up. Make sure the host never scales to zero; see Q4/Q5 on min replicas.

### Gaps
- I found no source measuring axum p99 on a 1 vCPU Azure instance specifically.
- I didn't check tower-http 0.7's breaking changes and compatibility with axum 0.8.9; 0.6.x is the safe choice.
- I didn't read the `CatchPanicLayer` default response format.

---

## Q4. State and storage for a graded API that lives about 4 days: in-memory vs SQLite vs Postgres, persistence across restarts, atomic updates

### Takeaway
Use in-memory state behind a single `std::sync::Mutex<AppState>` in one process, and run exactly one replica. It is the fastest and simplest option, and it makes multi-entity updates atomic automatically (balance transfers, inventory decrements, seat booking, ID counters).
Add persistence only if the spec or the grading setup needs to survive restarts. The order of preference is: a write-through JSON snapshot (temp file + atomic rename) → SQLite in WAL mode via rusqlite on local disk. Avoid Postgres: it adds a network hop, pool tuning and a failure mode.

### Cited Findings
- In TechEmpower continuous runs, the top Rust implementations that call `tokio_postgres` directly got stuck returning 500/502 and never recovered after a brief database connectivity loss. deadpool-based implementations recovered but were slow. — [TFB issue #8790](https://github.com/TechEmpower/FrameworkBenchmarks/issues/8790)
- In Round 23 Fortunes, the axum + SQLx and deadpool variants did "so much worse" than axum + tokio_postgres. — [axum discussion #3266](https://github.com/tokio-rs/axum/discussions/3266)
- axum used 16.5 MB RAM under benchmark load, so even an in-memory dataset of hundreds of MB fits easily in 1 GB. — [Sharkbench web](https://sharkbench.dev/web)
- The Rinha 2025 winner used Node.js + Redis as an external store, but the contest's scoring was dominated by routing strategy and consistency, with a 35% fine for inconsistencies. — [winner write-up](https://ricassiocosta.me/2025/08/como-venci-a-rinha-de-backend-2025/); [official repo](https://github.com/zanfranceschi/rinha-de-backend-2025)

### Inferences
- **Global Mutex vs DashMap vs RwLock:**
  - On 1 vCPU there is no parallelism to gain from sharding, so a single global lock costs nothing.
  - Atomic multi-key operations, such as checking a balance and debiting A while crediting B, are just ordinary code inside one critical section.
  - DashMap makes multi-key atomicity awkward and can deadlock if you hold a `Ref` while writing another key in the same shard.
  - `RwLock` brings no benefit at this scale.
  - Use `std::sync::Mutex`, not `tokio::sync::Mutex`, as long as the guard never crosses `.await`.
  - Mark the shortcut in code with `// ponytail: global lock; shard if contention ever shows`.
- **IDs:** a `u64` counter inside the locked state gives deterministic `1, 2, 3…`, which matches typical spec examples. Use `uuid` v4 only if the spec shows UUIDs.
- **Uniqueness checks** (duplicate email/SKU, returning 409) also belong inside the same critical section as the insert.
- **Persistence:**
  - **JSON snapshot:** after each mutation, `serde_json::to_vec` the state, write it to a temp file and rename it. Do this in `spawn_blocking`, or debounce it to a background task, and load the file at startup. Handle SIGTERM by flushing it.
  - **SQLite option:** rusqlite (sync, `bundled` feature) behind `Mutex<Connection>` or in `spawn_blocking`. Set `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=5000`. Use one writer connection. Use `BEGIN IMMEDIATE` for read-modify-write transactions, or atomic statements such as `UPDATE acct SET bal = bal - ?1 WHERE id = ?2 AND bal >= ?1` followed by a check of `changes()`. [SQLite WAL](https://www.sqlite.org/wal.html); [SQLite transactions](https://www.sqlite.org/lang_transaction.html) (verify)
  - **Avoid sqlx's compile-time `query!` macros.** They need `DATABASE_URL` or offline `.sqlx` metadata at build time, which commonly breaks Docker/CI builds. If you use sqlx at all, use the runtime `sqlx::query()`.
- **Hosting implications** (cross-check with the hosting research):
  - In-memory state requires **exactly one replica**. On Container Apps that means `--min-replicas 1 --max-replicas 1`, which also avoids scale-to-zero cold starts.
  - The Container Apps container filesystem is ephemeral, so persistence needs an Azure Files mount.
  - SQLite on SMB/network filesystems is risky because of locking. Prefer a VM or App Service local or `/home` disk for SQLite. [SQLite over a network](https://www.sqlite.org/useovernet.html) (verify)
- **Managed Postgres:** adds about 1+ ms per query of intra-region round-trip time, connection-pool tuning, and the recovery failure mode above. A Postgres container would eat a large share of 1 GB. Neither is justified for a 4-day graded API.

### Gaps
- I found no benchmark that compares in-memory, SQLite and Postgres for this exact scenario; the reasoning above comes from first principles and the TFB signals.
- I don't know whether the graders restart the service or expect data to persist across restarts; the hackathon spec should say.

---

## Q5. Build and packaging: image size and memory, musl/static, cargo-chef, clean build times, and building from Windows without Rust or Docker on Azure for Students

### Takeaway
**`az acr build` does not work on Azure for Students.** ACR Tasks runs have been "temporarily paused" for free-credit subscriptions since February 2024, and someone still hit this on 2026-10-25. `az containerapp up --source` with a Dockerfile depends on the same mechanism, and its no-Dockerfile buildpack path doesn't support Go (or, as far as I know, Rust).
The robust path is **GitHub Actions**:
1. Build a musl static binary.
2. Package it into a `FROM scratch` image of a few MB.
3. Push the image to GHCR.
4. Point the Azure service at that image, or copy the binary to a VM.

Go avoids all of this: from Git Bash, `GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build` produces the Linux binary with no extra tools.

### Cited Findings
- ACR Tasks runs are "temporarily paused" for subscriptions funded by Azure free credits: Free Trial, Azure for Students and promotional credits. The error is `TasksOperationsNotAllowed`. It breaks `az acr build`, which is an ACR "quick task", and `azd deploy`. A Microsoft employee confirmed the pause in February 2024. Upgrading to Pay-As-You-Go lifts it. — [MS Q&A 1607128](https://learn.microsoft.com/en-us/answers/questions/1607128/acr-tasks-requests-for-the-registry-k21acr-and-a7f); [MS Q&A 5911549](https://learn.microsoft.com/en-us/answers/questions/5911549/az-acr-build-giving-tasksoperationsnotallowed-erro)
- An October 2025 question asking how long the pause would last had no answer. — [MS Q&A 5592990](https://learn.microsoft.com/en-us/answers/questions/5592990/enable-acr-tasks)
- On 2026-10-25 a free-trial subscription (Sweden Central, Azure CLI 2.88.0, Basic registry) saw `az acr build` exit 1 after 4 s. **`az acr import` of a prebuilt image works** on the same subscription. — [GitHub skycraft issue #431](https://github.com/mbiszczanik/skycraft/issues/431)
- `az containerapp up --source <dir>` builds from a Dockerfile if one is present. Otherwise it uses buildpacks (preview), with an Oryx fallback. — [az containerapp CLI reference](https://learn.microsoft.com/en-us/cli/azure/containerapp?view=azure-cli-latest)
- "Azure Container Apps cloud build doesn't support buildpacks for Go yet." — [Quickstart: code to cloud](https://learn.microsoft.com/en-US/Azure/container-apps/quickstart-code-to-cloud)
- Container Apps Cloud Build "may not be available in every region or for every language". The fallback Microsoft gives is a Dockerfile + `az acr build`, which is blocked here. — [Azure Heroku migration guide](https://docs.azure.cn/en-us/container-apps/migrate-heroku)
- `up --source` builds the image in Azure Container Registry and needs the `Microsoft.ContainerRegistry` provider registered. That guide used a Dockerfile, so it's unclear whether the no-Dockerfile path uses ACR as well. — [pydevtools guide](https://pydevtools.com/handbook/how-to/how-to-deploy-a-uv-project-to-azure-container-apps/)
- Build times on Sharkbench's machine: axum 26.69 s, actix 33.59 s, Gin 33.28 s, FastAPI 8.55 s, Bun.serve 1.12 s. Runtime memory: axum 16.5 MB. — [Sharkbench web](https://sharkbench.dev/web)

### Inferences
- **Recommended pipeline for Rust** (verify end to end before the hackathon):
  ```dockerfile
  # Dockerfile — musl static binary in an empty image (image ≈ binary size, a few MB)
  FROM rust:1-alpine AS build
  RUN apk add --no-cache musl-dev
  WORKDIR /src
  COPY Cargo.toml Cargo.lock ./
  RUN mkdir src && echo 'fn main(){}' > src/main.rs && cargo build --release && rm -rf src  # deps layer (poor-man's cargo-chef)
  COPY src src
  RUN touch src/main.rs && cargo build --release
  FROM scratch
  COPY --from=build /src/target/release/api /api
  ENV PORT=8080
  EXPOSE 8080
  ENTRYPOINT ["/api"]
  ```
  - On the Alpine image the host target is musl, so the binary is fully static. `scratch` needs no libc, and it needs no CA certificates unless the API makes outbound HTTPS calls.
  - GitHub Actions: `docker/login-action` to `ghcr.io` with `GITHUB_TOKEN` (`permissions: packages: write`), then `docker/build-push-action` with `cache-from: type=gha` / `cache-to: type=gha,mode=max` so the dependency layer survives between pushes. Use the latest major versions of the actions.
  - **GHCR gotchas:**
    - Image names must be lowercase, so lowercase `${{ github.repository }}`.
    - GHCR packages are private by default. Make the package public, or give Azure registry credentials (`az containerapp registry set --server ghcr.io ...`).
    - Alternatively, `az acr import` the image into ACR, which works on free credits.
  - Deploy with `az containerapp update -n <app> -g <rg> --image ghcr.io/<owner>/<repo>:<sha>`.
- **cargo-chef:** `cargo chef prepare` / `cargo chef cook` caches dependencies as a Docker layer ([cargo-chef](https://github.com/LukeMathWalker/cargo-chef), verify). For a single-crate hackathon app, the 3-line dummy-`main.rs` trick above does the same job without a tool. Either way, rebuilds after source edits compile only your crate instead of tokio/serde/hyper each time. That matters over 5–15 deploys in 4 hours.
- **Clean build time estimate:** axum + tokio + serde builds in about 27 s on a modern desktop (Sharkbench) and plausibly 1–3 min on a GitHub-hosted runner (verify). Adding sqlx with the bundled SQLite C build adds noticeably more, which is another reason to stay in-memory or use rusqlite.
- **glibc trap:** a binary built on `ubuntu-latest` (newer glibc) and run on `distroless/cc-debian12` (glibc 2.36) can fail with `GLIBC_2.xx not found`. musl static avoids this.
- **musl allocator:** musl's malloc is slower under multithreaded contention. On 1 vCPU this hardly matters; add the `mimalloc` crate as `#[global_allocator]` if profiling shows it. ([musl allocator write-up](https://nickb.dev/blog/default-musl-allocator-considered-harmful-to-performance/), verify)
- **Local Rust on Windows (optional):**
  - `rustup-init.exe` with the default MSVC host needs the Visual Studio C++ Build Tools (multi-GB) or the GNU host toolchain. Proc-macros (serde_derive, tokio-macros) and build scripts are compiled *for the host* even when cross-compiling, so a host linker is required.
  - For Linux binaries without Docker: `pip install cargo-zigbuild` (which pulls in `ziglang`), `rustup target add x86_64-unknown-linux-musl`, then `cargo zigbuild --release --target x86_64-unknown-linux-musl`. ([cargo-zigbuild](https://github.com/rust-cross/cargo-zigbuild), verify)
  - The result is a static binary you can `scp` to a VM. To get it into a container image you still need CI or a daemonless pusher.
- **Go equivalent:**
  - Install Go (`winget install GoLang.Go`), then from Git Bash run `GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -ldflags="-s -w" -o api .`.
  - The same `FROM scratch` Dockerfile works (COPY the prebuilt binary).
  - Use pure-Go `modernc.org/sqlite` if you need SQLite without cgo.
  - Go also has daemonless image tools (`ko`). (verify)
- **Python/Node avoid image builds entirely:** App Service code deploy (zip + Oryx) runs on App Service, not ACR Tasks. That is a real packaging advantage, but it doesn't outweigh their correctness and latency trade-offs under this grading.

### Gaps
- I didn't confirm whether Container Apps Cloud Build (the no-Dockerfile buildpack path) runs under the ACR Tasks free-credit block. Rust buildpack support was not found.
- I didn't verify current GitHub-hosted runner specs or the free-minute quotas for private repos in late 2026, or GHCR storage limits.
- Azure B1s burstable baseline-CPU and credit behaviour under sustained load (relevant if a VM is chosen) wasn't researched here; that belongs to the hosting scope.

---

## Q6. Latest versions and breaking changes as of December 2026 that an LLM trained on older code would get wrong

### Takeaway
Pin `axum = "0.8"` (latest is **0.8.9**, and 0.9 is unreleased on main). Write `/{id}` and `/{*rest}` routes (the old `/:id` syntax panics at startup). Don't put `#[async_trait]` on extractor impls. Don't use `Option<Query<T>>` or `TimeoutLayer::new`. tower-http is now **0.7.1**, Go is **1.27** with `encoding/json/v2` generally available, and TechEmpower is defunct, so any "latest TFB round" claim newer than Round 23 is wrong.

### Cited Findings
- **axum 0.8.9** is the latest release; docs.rs shows 0.8.9. — [docs.rs Router](https://docs.rs/axum/latest/axum/routing/struct.Router.html); [axum CHANGELOG](https://github.com/tokio-rs/axum/blob/main/axum/CHANGELOG.md)
- axum 0.8.0 was announced on **January 1, 2025**:
  - Path syntax changed from `/:single` and `/*many` to **`/{single}`** and **`/{*many}`**. Literal braces are escaped by doubling them (`{{`, `}}`).
  - Return-position `impl Trait` in traits means **`#[async_trait]` is no longer needed**. You must remove it from custom `FromRequestParts`/`FromRequest` impls.
  - `Option<T>` as an extractor now needs **`OptionalFromRequestParts`/`OptionalFromRequest`**. Previously all rejections were silently turned into `None`.

  — [axum 0.8.0 announcement](https://tokio.rs/blog/2025-01-01-announcing-axum-0-8-0)
- Other 0.8.0 breaking changes:
  - The old path syntax **panics** at route registration unless you opt out with `without_v07_checks`.
  - All handlers and services must be **`Sync`**.
  - `Option<Path<T>>` and `Option<Query<T>>` now reject in many cases instead of returning `None`, and **the `OptionalFromRequestParts` impl for `Query` was removed**.
  - Tuple `Path` params must match the parameter count exactly.
  - The **`Host` extractor moved to `axum-extra`**.
  - `ws::Message` now uses `Bytes`/`Utf8Bytes`.
  - `serve` is generic over listener types, and `Serve::tcp_nodelay` was removed.
  - MSRV went to 1.75.
  - Earlier: 0.7.0 removed `axum::Server` in favour of `axum::serve`.
  - Later: 0.8.4 added `Router::reset_fallback`, and 0.8.5 rejects JSON with trailing characters.

  — [axum CHANGELOG](https://github.com/tokio-rs/axum/blob/main/axum/CHANGELOG.md); [docs.rs Router](https://docs.rs/axum/latest/axum/routing/struct.Router.html)
- Unreleased on axum main (the next breaking release):
  - nested routers' fallbacks get merged
  - `from_request(via)` uses the extractor's rejection type
  - `serve` applies hyper's `header_read_timeout`
  - the `serve` future's output type changes, so `.await.unwrap()` patterns will change
  - `tower-log` is no longer a default feature
  - `TCP_NODELAY` is on by default
  - `serve` implementation moves to a `tower-serve` crate, with the same paths
  - additions: `MethodFilter::QUERY` and `ListenerExt::limit_connections`

  — [axum CHANGELOG](https://github.com/tokio-rs/axum/blob/main/axum/CHANGELOG.md)
- **tower-http 0.7.1** is the latest release, and `TimeoutLayer::new` has been deprecated since **0.6.7**; use `with_status_code`. — [docs.rs TimeoutLayer](https://docs.rs/tower-http/latest/tower_http/timeout/struct.TimeoutLayer.html)
- Sharkbench (December 2026) runs axum 0.8.9 on **Rust 1.98.1**. — [Sharkbench web](https://sharkbench.dev/web)
- **Go 1.27:**
  - **`encoding/json/v2` and `encoding/json/jsontext` are generally available** as new packages. v2 rejects invalid UTF-8 and duplicate object names by default.
  - **`encoding/json` (v1) is now backed by the v2 implementation.** Behaviour is preserved, but the exact text of error messages may differ. The v1 API stays supported.
  - Several experimental options were removed before GA: the `format` and `unknown` tag options, `DiscardUnknownMembers` and `SkipFunc`.

  — [Go 1.27 release notes](https://go.dev/doc/go1.27); [Go 1.27 blog](https://go.dev/blog/go1.27)
- Secondary sources on Go 1.27:
  - It was released on Aug 19, 2026, and 1.27.4 is the current patch.
  - `GOEXPERIMENT=nojsonv2` restores the old v1 implementation.
  - v2 does **not sort map keys** by default (use `json.Deterministic`).
  - v2 matches field names **case-sensitively**.

  — [support.tools Go 1.27](https://support.tools/go-1-27-release-generic-methods-json-v2/); [JetBrains Go 1.27](https://blog.jetbrains.com/go/2026/08/05/new-livestream-go-127/)
- **TechEmpower** was sunset and archived on Mar 24, 2026. Round 23 (2025-02-24) is final. — [TFB issue #10932](https://github.com/TechEmpower/FrameworkBenchmarks/issues/10932)

### Inferences
**Checklist to put in CLAUDE.md for the build agent** (items not cited above are verify):
- Routes: `"/items/{id}"`, `"/files/{*path}"`. Never `:id` or `*path`.
- Server: `let l = tokio::net::TcpListener::bind(addr).await?; axum::serve(l, app).await?`. Never `axum::Server::bind` or `hyper::Server` (removed in axum 0.7 and hyper 1.0).
- Custom extractors: `impl<S: Send + Sync> FromRequestParts<S> for X { type Rejection = ApiError; async fn from_request_parts(...) }` with **no** `#[async_trait]`.
- Middleware (0.7+ API): `axum::middleware::from_fn(|req: axum::extract::Request, next: axum::middleware::Next| async move { next.run(req).await })`. Use `Request` (no body generic) and `Next` (no generic), and `axum::body::Body`, not `hyper::Body`.
- Optional query params go as `Option<T>` fields *inside* the `Query<T>` struct, not as `Option<Query<T>>`.
- `TimeoutLayer::with_status_code(StatusCode::REQUEST_TIMEOUT, d)`, not `TimeoutLayer::new(d)`.
- `Host` comes from `axum_extra::extract::Host`.
- Add `#[axum::debug_handler]` (needs the `macros` feature) to any handler that fails to compile with an opaque `Handler` trait-bound error.
- Edition: new Cargo projects default to **Rust 2024** (stabilized in Rust 1.85, February 2025). It reserves `gen` as a keyword and changes some temporary/RPIT capture rules, so occasional LLM code from the 2021 edition needs small fixes.
- Pin versions so a mid-hackathon 0.9 release can't break the build: `axum = "0.8"`, `tower-http = "0.6"` (or 0.7 after checking compatibility), `tokio = "1"`, `serde = "1"`.
- If using Go:
  - Target Go 1.27 and use `"GET /items/{id}"` patterns with `r.PathValue("id")` (Go 1.22+).
  - If tests compare JSON error text, note that error strings changed under the v2-backed v1 implementation.
  - If you adopt v2, nil-slice and map-ordering behaviour differ from v1; check the v2 docs for the nil-slice default.

### Gaps
- I didn't fetch tower-http 0.7.0's breaking-change list or its compatibility with axum 0.8.9.
- The exact current stable Rust version (likely 1.100 or close to it in December 2026) wasn't confirmed; Sharkbench shows 1.98.1 in use.
- I didn't confirm the `encoding/json/v2` nil-slice default (I believe it encodes `[]` with a `FormatNilSliceAsNull` opt-out) or the Go 1.27 ServeMux changes.
- I didn't check the latest actix-web 4.x patch version or FastAPI, Fastify, Hono and Elysia versions as of December 2026.
