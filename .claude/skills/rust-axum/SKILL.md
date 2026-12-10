---
name: rust-axum
description: Rust + axum 0.8 + serde rules for this repo. Use whenever writing or fixing code in api/, and on ANY compile error. Covers code shape, axum 0.8 breaking changes, exact-JSON serde recipes, numeric safety, locking, and a compile-error protocol.
---

# Rust / axum 0.8 field guide
Pinned: axum 0.8, tower-http 0.6, tokio 1, serde 1, parking_lot 0.12, reqwest 0.12, edition 2021, rustc 1.100.
Distilled from actionbook/rust-skills (compile-error protocol, anti-patterns), leonardomso/rust-skills (overflow, serde, async rules), nanlong/rust-architect (pure logic separate from I/O), and our own axum research. Only what matters for a graded JSON API.

## 1. Code shape: handler = parse → lock → pure fn → respond
```rust
// logic.rs: pure, no axum/tokio. Unit-test it with plain #[test].
pub fn buy(db: &mut Inner, user: u64, item: u64, qty: i64) -> Result<Receipt, ApiError> {
    let Some(it) = db.items.get_mut(&item) else { return Err(ApiError::not_found("item not found")) };
    if qty <= 0 { return Err(ApiError::invalid("qty must be positive")); }
    let cost = it.price.checked_mul(qty).ok_or_else(|| ApiError::invalid("amount too large"))?;
    // ... check balance, then mutate: check AND act in this one call, under the caller's lock
}
// routes.rs: thin
async fn buy_h(State(db): State<Db>, ApiJson(b): ApiJson<BuyReq>) -> Result<Json<Receipt>, ApiError> {
    let r = logic::buy(&mut db.write(), b.user_id, b.item_id, b.qty)?; // guard dropped at end of statement
    Ok(Json(r))
}
```
- Check-then-act (balance, stock, seats, unique email, ID assignment) happens inside ONE write guard. That kills double-booking and overdraft races.
- Never hold a guard across `.await`. To call the LLM: read what you need → drop the guard → `.await` → lock again to write.
- Lock choice in this repo: `parking_lot::Mutex` for sync state (no poisoning — one panicking handler must not brick the service); `tokio::sync::Mutex` only for state that is genuinely held across an `.await`. `std::sync::Mutex` is the one to avoid (poisoning).
- Lookups by a second key (email, name): keep a `HashMap<String, u64>` index in `Inner`, updated in the same pure fn.

## 2. axum 0.8: what older training data gets wrong
- Path params: `/items/{id}`, wildcard `/{*rest}`. `/:id` compiles but **panics at startup**.
- No `#[async_trait]` on extractors. `Option<Query<T>>` is gone: put `Option<_>` fields in the query struct.
- The body extractor (`ApiJson<T>`) must be the **last** handler argument.
- Extract with `ApiJson` / `ApiPath` / `ApiQuery` (error.rs), never bare `Json` / `Path` / `Query`, whose errors are plain text. Bare `Json` as a *return* type is fine.
- `.fallback()` and `.method_not_allowed_fallback()` go after all `.route()` calls.
- Created → `Ok((StatusCode::CREATED, Json(x)))`. Empty → `StatusCode::NO_CONTENT`.
- tower-http 0.6: `TimeoutLayer::with_status_code(code, dur)` (`::new` is deprecated).
- Shared state: `Arc<...>`, never `Rc`/`RefCell` (not `Send`). Globals: `std::sync::LazyLock` (1.80+), not `lazy_static`.

## 3. Exact JSON (serde)
- Names: `#[serde(rename_all = "camelCase")]`, or per field `#[serde(rename = "type")] pub kind: String`.
- Fixed value sets → enum, e.g. `#[derive(Serialize, Deserialize)] #[serde(rename_all = "snake_case")] enum Status { Active, OnHold }`. An unknown string becomes a 400 automatically. Tagged unions: `#[serde(tag = "type")]` → `{"type":"circle","r":1}`. Avoid `untagged`: it's ambiguous and gives poor errors.
- Required → plain `T`. Optional → `Option<T>` (accepts missing AND `null`). Output prints `null` unless `#[serde(skip_serializing_if = "Option::is_none")]`; use that only if the spec omits the key.
- **Per-field error messages, or type rules serde can't express** (e.g. `"qty must be integer"`): take `ApiJson<serde_json::Value>` and validate by hand:
  `let Some(qty) = v.get("qty").and_then(Value::as_i64) else { return Err(ApiError::invalid("qty must be integer")) };`
  `as_i64` rejects `5.0`, `"5"` and `1e3`; `as_f64` accepts `5`. Missing vs null: `v.get("x")` is `None` vs `Some(Value::Null)`.
- Validate in spec order. Default: parse → required/type → value rules → exists (404) → conflict (409).
- Response key order = struct field order. With `json!{}` add the `preserve_order` feature to serde_json if order matters.
- Unknown input fields are ignored. Add `#[serde(deny_unknown_fields)]` only if the spec rejects them.

## 4. Numbers (hidden tests love these)
- **Overflow silently wraps in release builds.** Any arithmetic on user input uses `checked_add` / `checked_mul` / `checked_sub` → `None` ⇒ the spec's error (usually 400). Totals: `iter().try_fold(0i64, |a, x| a.checked_add(x))`.
- Narrowing casts: `u32::try_from(x)`, never `x as u32` (silently truncates). `i64` for anything user-supplied, even IDs.
- `f64` serializes as `5.0`; whole numbers → `i64`. Money: integer cents, or `rust_decimal` with `serde-with-float` (the default serializes as a *string*).
- NaN/inf serialize as `null`: guard division by zero. Round half-up: `(x * 100.0).round() / 100.0`; banker's: `round_ties_even()`. Compare floats with a tolerance; sort with `total_cmp`.

## 5. Ordering
- **`HashMap` iteration order is random per run.** Never return a list straight from a `HashMap`: use `BTreeMap` (template default) or sort.
- Stable tie-break: `v.sort_by(|a, b| a.price.cmp(&b.price).then(a.id.cmp(&b.id)))`. `Option` sorts `None` first. Descending: `b.x.cmp(&a.x)`.

## 6. Compile-error protocol
1. Fix the **first** error only, then `cargo check` again. Later errors are usually caused by it.
2. Look it up:

| Error | Fix |
|---|---|
| `Handler<_, _> is not implemented` | Put `#[axum::debug_handler]` on the fn for the real reason: body extractor not last, a guard alive across `.await`, or a return type that isn't `IntoResponse`. |
| E0277 `future cannot be sent` / not `Send` | Guard or `Rc` across `.await` → scope the lock in `{}` / clone the data out first. |
| E0382 use of moved value | `.clone()` it (fine in handlers), or borrow `&x`. |
| E0502 / E0499 borrow conflict | Finish reading into a local, then mutate. Or do it inside one pure fn taking `&mut Inner`. |
| E0507 move out of borrow | `.clone()` / `.cloned()` / `mem::take`. |
| E0515 / E0597 returns a reference to a local | Return owned `String` / `Vec` / struct. |
| E0308 mismatched types | Read both types in the message; for numbers use `i64::from` / `try_from`. |
| E0599 no method | Missing derive (`Clone`, `Serialize`, `Debug`) or trait import (`use std::io::Write`). |
| E0433 unresolved crate | `cargo add <crate>`; check the feature flags. |

3. **Strike 3:** the same error survives three fixes → stop patching and restructure. Move the logic into a pure fn on owned data, clone out of the lock, or parse into `Value`. Don't add lifetimes or generics.

## 7. Pre-deploy anti-pattern sweep (grep `api/src`)
- `unwrap(` / `expect(` / `[i]` indexing on request-derived data → `?` / `get()` / let-else.
- `as u32` / `as i32` / `as usize` on user numbers → `try_from`. A bare `+ - *` on user numbers → `checked_*`.
- `std::sync::Mutex` (poisoning; `parking_lot::Mutex` is the repo default), `thread::sleep`, `std::fs` in handlers, a guard across `.await`.
- `HashMap` → JSON list without a sort. `f64` for money or counts.
- `let _ =` swallowing an error that should be a response.

## 8. Speed and build
- Dev loop: `cargo check` (seconds). Release builds only via `scripts/check.sh` / `build-linux.sh`. Never `cargo clean`.
- Hot path: no `format!` or big `clone` per request. Precompute indexes; use the `entry()` API for upsert.
- CPU-heavy work (big search, routing, optimisation) → `tokio::task::spawn_blocking`.
- Crates: `cargo add <name>` and check at once. Prefer the stdlib for small things. Time: `cargo add chrono --features serde`, then `Utc::now().to_rfc3339_opts(SecondsFormat::Secs, true)` → `...Z`.

## 9. Night Watch specifics (this repo)
- **No chrono.** `validate.rs` hand-writes a strict `YYYY-MM-DDTHH:MM:SS±HH:MM`/`Z` parser (real calendar dates, no `Z` normalization surprises). Do not "simplify" it by adding chrono — the accepted grammar is exactly what PS §7 wants, and the hand parser rejects what a lenient library would accept.
- **Taka is an integer.** Balances, holds, amounts: `i64` minor units. Never `f64`; `f64` would serialize `7000` as `7000.0` and break the grader's exact comparison. Use `checked_add`/`checked_sub`/`checked_mul` — overflow wraps silently in release builds.
- **No `unwrap` on request data.** `unwrap_or`, `get`, `let ... else`. §7's grep list is the gate.
- **`routes.rs` shape**: per night, a `tokio::Mutex` around the state, a `BTreeMap` of held events keyed by seq, a `oneshot` channel per waiting request, and a gap timer. The handler parses bytes → validates → locks → pure call → responds. The pure call must not await while holding the lock.
- **`night.rs` ledger**: hold = reserve, approve = debit, decline = nothing, an INTERNAL transfer also credits the payee. `balance_after` is the balance *after*. Keep the arithmetic in a pure function so `cargo test` can assert it without a server.
- **`engine.rs` features**: one declarative table (event type, key, window, inclusive-or-not, filter, aggregate) drives all 49 features — add a feature by adding a row, not by writing a new branch. Operators are strictly typed; a missing/null fact makes every leaf false except `is_missing`.
- **`compiler.rs` canonicalization**: `all`/`any` flattened, single-child groups unwrapped, children sorted — do it **before** comparing or storing trees, and do it in exactly one place so the corpus scorer and the compiler cannot drift.
- **`fallback.rs`**: the deterministic parser returns `None` when unsure. A wrong tree is worse than a skipped rule, and a skipped rule is retried in the background. Never make it guess.
- **`llm.rs`**: every call goes through `llm().ask(system, user)`. Do not call a provider directly from a handler.
