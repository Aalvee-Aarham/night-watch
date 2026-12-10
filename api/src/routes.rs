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
    let Some(shared) = NIGHTS.lock().get(&ev.session).cloned() else {
        return fail(400, "UNKNOWN_SESSION");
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
            }
            let reply = n.process(ev);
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
