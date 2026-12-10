//! HTTP layer + per-night ordering (Problem Statement §5, §6, §8.4).
use crate::compiler;
use crate::error::{method_not_allowed, not_found, panic_response};
use crate::night::{err, Night, Pending, Reply};
use crate::validate::{validate, Ev};
use axum::{
    body::Bytes,
    http::StatusCode,
    response::{IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use parking_lot::Mutex as SyncMutex;
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    sync::{Arc, LazyLock},
    time::{Duration, Instant},
};
use tokio::sync::{oneshot, Mutex};
use tower_http::catch_panic::CatchPanicLayer;

type Shared = Arc<Mutex<Night>>;
static NIGHTS: LazyLock<SyncMutex<HashMap<String, Shared>>> = LazyLock::new(Default::default);

pub fn router() -> Router {
    Router::new()
        .route("/health", get(|| async { Json(json!({"status":"ok"})) }))
        .route("/decide", post(decide))
        .route("/debug/compile", post(debug_compile))
        .fallback(not_found)
        .method_not_allowed_fallback(method_not_allowed)
        .layer(CatchPanicLayer::custom(panic_response))
}

fn respond((status, body): Reply) -> Response {
    (
        StatusCode::from_u16(status).unwrap_or(StatusCode::OK),
        Json(body),
    )
        .into_response()
}
fn fail(status: u16, code: &str) -> Response {
    respond((status, err(code)))
}

/// Duplicate detection compares the payload without received_at (network delay may differ).
fn payload_key(v: &Value) -> Value {
    let mut k = v.clone();
    if let Some(o) = k.as_object_mut() {
        o.remove("received_at");
    }
    k
}

async fn decide(body: Bytes) -> Response {
    let v: Value = match serde_json::from_slice(&body) {
        Ok(v) => v,
        Err(_) => return fail(400, "MALFORMED_JSON"),
    };
    let ev = match validate(v) {
        Ok(e) => e,
        Err(code) => return fail(400, code),
    };
    let key = payload_key(&ev.raw);
    if ev.ty == "SESSION_START" {
        return session_start(ev, key).await;
    }
    let found = NIGHTS.lock().get(&ev.session).cloned();
    let shared = match found {
        Some(s) => s,
        None => match restore(&ev.session).await {
            Some(s) => s,
            None => return fail(400, "UNKNOWN_SESSION"),
        },
    };
    let seq = ev.seq;
    let rx = {
        let mut n = shared.clone().lock_owned().await;
        if n.unknown_account(&ev) {
            return fail(400, "UNKNOWN_ACCOUNT");
        }
        if let Some((k, r)) = n.done.get(&seq) {
            return if *k == key {
                respond(r.clone())
            } else {
                fail(409, "PAYLOAD_MISMATCH")
            };
        }
        if seq < n.next_seq {
            return fail(409, "STALE_SEQ");
        }
        let (tx, rx) = oneshot::channel();
        if let Some(p) = n.pending.get_mut(&seq) {
            if p.key != key {
                return fail(409, "PAYLOAD_MISMATCH");
            }
            p.tx.push(tx);
        } else {
            if ev.ty == "RULES_UPDATE" {
                compiler::prewarm(&ev.raw["rules"]);
            }
            n.pending.insert(
                seq,
                Pending {
                    ev,
                    key,
                    tx: vec![tx],
                    at: Instant::now(),
                },
            );
        }
        drain(&mut n).await;
        arm_timer(&shared, &mut n);
        rx
    };
    match tokio::time::timeout(Duration::from_millis(7800), rx).await {
        Ok(Ok(r)) => respond(r),
        _ => fail(503, "TIMEOUT"),
    }
}

async fn session_start(ev: Ev, key: Value) -> Response {
    // After a process restart the night may exist only in its journal: a duplicate SESSION_START
    // must get its stored ACK, not reset the night (balances, rules) and fork the journal.
    let known = NIGHTS.lock().contains_key(&ev.session);
    if !known {
        restore(&ev.session).await;
    }
    let (shared, fresh) = {
        let mut m = NIGHTS.lock();
        match m.get(&ev.session) {
            Some(s) => (s.clone(), None),
            None => {
                let s: Shared = Arc::new(Mutex::new(Night::new(&ev)));
                let g = s.clone().try_lock_owned().ok();
                m.insert(ev.session.clone(), s.clone());
                (s, g)
            }
        }
    };
    if let Some(mut n) = fresh {
        n.rules = compiler::compile_ruleset(&ev.raw["config"]["rules"]).await;
        let reply: Reply = (200, crate::night::ack());
        journal(&n.sid, &ev.raw, &reply);
        n.done.insert(ev.seq, (key, reply.clone()));
        n.started(ev);
        drain(&mut n).await;
        return respond(reply);
    }
    let n = shared.lock().await;
    match n.done.get(&ev.seq) {
        Some((k, r)) if *k == key => respond(r.clone()),
        _ => fail(409, "PAYLOAD_MISMATCH"),
    }
}

/// Process everything that is now in order; give up a missing seq once the gap timeout has passed.
async fn drain(n: &mut Night) {
    loop {
        let next = n.next_seq;
        if let Some(p) = n.pending.remove(&next) {
            let Pending { ev, key, tx, .. } = p;
            if ev.ty == "RULES_UPDATE" {
                n.rules = compiler::compile_ruleset(&ev.raw["rules"]).await;
                // Requests that arrived during the compile were stuck on the lock, not missing:
                // restart the gap clock so they aren't given up as STALE_SEQ.
                let now = Instant::now();
                for p in n.pending.values_mut() {
                    p.at = now;
                }
            }
            let raw = ev.raw.clone();
            let reply = n.process(ev);
            journal(&n.sid, &raw, &reply);
            n.done.insert(next, (key, reply.clone()));
            for t in tx {
                let _ = t.send(reply.clone());
            }
            n.next_seq += 1;
            continue;
        }
        let oldest = n.pending.values().map(|p| p.at).min();
        match (oldest, n.pending.keys().next().copied()) {
            (Some(at), Some(first)) if at.elapsed() >= n.gap => n.next_seq = first, // give up the gap
            _ => break,
        }
    }
}

fn arm_timer(shared: &Shared, n: &mut Night) {
    let Some(at) = n.pending.values().map(|p| p.at).min() else {
        return;
    };
    let due = at + n.gap + Duration::from_millis(2);
    if n.timer.is_some_and(|t| t <= due && t > Instant::now()) {
        return; // an earlier timer will re-arm
    }
    n.timer = Some(due);
    let shared = shared.clone();
    tokio::spawn(async move {
        tokio::time::sleep_until(due.into()).await;
        let mut n = shared.clone().lock_owned().await;
        n.timer = None;
        drain(&mut n).await;
        arm_timer(&shared, &mut n);
    });
}

async fn debug_compile(body: Bytes) -> Response {
    let text = serde_json::from_slice::<Value>(&body)
        .ok()
        .and_then(|v| v["text"].as_str().map(str::to_string));
    let Some(text) = text else {
        return fail(400, "MALFORMED_JSON");
    };
    match compiler::compile_text(&text).await {
        Some(c) => Json(json!({"when": c.when, "then": {"decision": c.decision, "reason": c.reason, "freeze": c.freeze}, "stop": c.stop})).into_response(),
        None => fail(422, "COMPILATION_FAILED"),
    }
}

// ---------- journal: rebuild nights after a process restart ----------

fn journal_path(sid: &str) -> std::path::PathBuf {
    let dir = std::env::var("NIGHTS_DIR").unwrap_or_else(|_| "nights_journal".into());
    let safe: String = sid
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
        .take(80)
        .collect();
    let mut h: u64 = 0xcbf29ce484222325;
    for b in sid.bytes() {
        h = (h ^ b as u64).wrapping_mul(0x100000001b3);
    }
    std::path::Path::new(&dir).join(format!("{safe}-{h:016x}.jsonl"))
}

fn journal(sid: &str, raw: &Value, reply: &Reply) {
    use std::io::Write;
    let p = journal_path(sid);
    let line = json!({"raw": raw, "status": reply.0, "body": reply.1}).to_string();
    let write = move || {
        if let Some(d) = p.parent() {
            let _ = std::fs::create_dir_all(d);
        }
        if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(&p) {
            let _ = writeln!(f, "{line}");
        }
    };
    // Synchronous on purpose: the reply is journaled before it is sent.
    off_runtime(write);
}

/// Run blocking file I/O without stalling other nights: /home on App Service is network storage and
/// B1 has one tokio worker, so a slow write would otherwise pause every night.
fn off_runtime<T>(f: impl FnOnce() -> T) -> T {
    match tokio::runtime::Handle::try_current().map(|h| h.runtime_flavor()) {
        Ok(tokio::runtime::RuntimeFlavor::MultiThread) => tokio::task::block_in_place(f),
        _ => f(),
    }
}

/// Replay a journaled night (stored replies are reused verbatim; state is recomputed in seq order).
async fn restore(sid: &str) -> Option<Shared> {
    let path = journal_path(sid);
    let text = off_runtime(|| std::fs::read_to_string(path)).ok()?;
    let mut lines = text.lines().filter_map(|l| serde_json::from_str::<Value>(l).ok());
    let first = lines.next()?;
    let ev = validate(first["raw"].clone()).ok()?;
    if ev.ty != "SESSION_START" || ev.session != sid {
        return None;
    }
    let mut n = Night::new(&ev);
    n.rules = compiler::compile_ruleset(&ev.raw["config"]["rules"]).await;
    let reply = |v: &Value| -> Reply { (v["status"].as_u64().unwrap_or(200) as u16, v["body"].clone()) };
    n.done.insert(ev.seq, (payload_key(&ev.raw), reply(&first)));
    n.started(ev);
    for l in lines {
        let Ok(ev) = validate(l["raw"].clone()) else { continue };
        let seq = ev.seq;
        let key = payload_key(&ev.raw);
        if ev.ty == "RULES_UPDATE" {
            n.rules = compiler::compile_ruleset(&ev.raw["rules"]).await;
        }
        n.process(ev);
        n.done.insert(seq, (key, reply(&l)));
        n.next_seq = seq + 1;
    }
    eprintln!("restored night {sid} up to seq {}", n.next_seq - 1);
    let mut m = NIGHTS.lock();
    Some(m.entry(sid.to_string()).or_insert_with(|| Arc::new(Mutex::new(n))).clone())
}
