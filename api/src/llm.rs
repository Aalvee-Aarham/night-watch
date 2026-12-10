//! LLM gateway: cache -> coalesce identical in-flight prompts -> concurrency cap -> provider chain -> hard deadline.
//! Env:
//!   LLM_PROVIDERS   "base_url|KEY_ENV_NAME|model,..." OpenAI-compatible, tried in order. e.g.
//!                   https://api.groq.com/openai/v1|GROQ_API_KEY|openai/gpt-oss-20b,
//!                   https://generativelanguage.googleapis.com/v1beta/openai|GEMINI_API_KEY|gemini-3.1-flash-lite
//!   LLM_MODE        live (default) | record (live + append to cache file) | replay (cache only, never network)
//!   LLM_CACHE_FILE  llm_cache.jsonl, preloaded at startup in every mode (ship it to pre-warm prod)
//!   LLM_DEADLINE_MS 6000   LLM_CONCURRENCY 8   LLM_MAX_TOKENS 300
//! Every caller MUST handle Err with a deterministic, schema-valid fallback: an LLM failure is never a 5xx.
#![allow(dead_code)]

use parking_lot::Mutex;
use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::Write,
    sync::{
        atomic::{AtomicU64, Ordering::Relaxed},
        Arc, OnceLock,
    },
    time::{Duration, Instant},
};
use tokio::sync::{OnceCell, Semaphore};

#[derive(Debug, Clone, PartialEq)]
pub enum LlmError {
    Miss,
    Timeout,
    Failed,
}

#[derive(PartialEq)]
enum Mode {
    Live,
    Record,
    Replay,
}

struct Provider {
    url: String,
    key: String,
    model: String,
    cool_until_ms: AtomicU64, // circuit breaker: skip this provider until then
}

type Flight = Arc<OnceCell<Result<String, LlmError>>>;

pub struct Llm {
    mode: Mode,
    providers: Vec<Provider>,
    cache: Mutex<HashMap<String, String>>,
    inflight: Mutex<HashMap<String, Flight>>,
    sem: Semaphore,
    http: reqwest::Client,
    deadline: Duration,
    max_tokens: u64,
    file: String,
    t0: Instant,
}

static LLM: OnceLock<Llm> = OnceLock::new();

/// Global instance, built from env on first use. Call once in main to fail fast and preload the cache.
pub fn llm() -> &'static Llm {
    LLM.get_or_init(Llm::from_env)
}

fn env(k: &str, d: &str) -> String {
    std::env::var(k).unwrap_or_else(|_| d.to_string())
}

/// FNV-1a: stable across Rust versions, so recorded cache files stay valid.
fn key(system: &str, user: &str) -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in system.trim().bytes().chain([0]).chain(user.trim().bytes()) {
        h = (h ^ b as u64).wrapping_mul(0x100000001b3);
    }
    format!("{h:016x}")
}

impl Llm {
    pub fn from_env() -> Self {
        let mode = match env("LLM_MODE", "live").as_str() {
            "replay" => Mode::Replay,
            "record" => Mode::Record,
            _ => Mode::Live,
        };
        let providers = env("LLM_PROVIDERS", "")
            .split(',')
            .filter_map(|s| {
                let mut p = s.trim().split('|');
                let (url, key_env, model) = (p.next()?, p.next()?, p.next()?);
                let key = std::env::var(key_env).ok().filter(|k| !k.is_empty())?;
                Some(Provider {
                    url: format!("{}/chat/completions", url.trim_end_matches('/')),
                    key,
                    model: model.into(),
                    cool_until_ms: AtomicU64::new(0),
                })
            })
            .collect();
        let file = env("LLM_CACHE_FILE", "llm_cache.jsonl");
        let cache: HashMap<String, String> = std::fs::read_to_string(&file)
            .map(|t| {
                t.lines()
                    .filter_map(|l| {
                        let v: Value = serde_json::from_str(l).ok()?;
                        Some((v["k"].as_str()?.to_string(), v["v"].as_str()?.to_string()))
                    })
                    .collect()
            })
            .unwrap_or_default();
        let deadline =
            Duration::from_millis(env("LLM_DEADLINE_MS", "6000").parse().unwrap_or(6000));
        Llm {
            mode,
            providers,
            cache: Mutex::new(cache),
            inflight: Mutex::default(),
            sem: Semaphore::new(env("LLM_CONCURRENCY", "8").parse().unwrap_or(8)),
            http: reqwest::Client::builder()
                .timeout(deadline / 2) // per provider, so a second provider still fits in the deadline
                .build()
                .expect("http client"),
            deadline,
            max_tokens: env("LLM_MAX_TOKENS", "300").parse().unwrap_or(300),
            file,
            t0: Instant::now(),
        }
    }

    pub fn ready(&self) -> (usize, usize) {
        (self.providers.len(), self.cache.lock().len())
    }

    pub async fn ask(&self, system: &str, user: &str) -> Result<String, LlmError> {
        let k = key(system, user);
        if let Some(v) = self.cache.lock().get(&k) {
            return Ok(v.clone());
        }
        if self.mode == Mode::Replay {
            return Err(LlmError::Miss);
        }
        let flight = self.inflight.lock().entry(k.clone()).or_default().clone();
        let r = tokio::time::timeout(
            self.deadline,
            flight.get_or_init(|| self.call(&k, system, user)),
        )
        .await
        .map_err(|_| LlmError::Timeout)
        .and_then(|r| r.clone());
        self.inflight.lock().remove(&k);
        r
    }

    async fn call(&self, k: &str, system: &str, user: &str) -> Result<String, LlmError> {
        let _permit = self.sem.acquire().await.map_err(|_| LlmError::Failed)?;
        for p in &self.providers {
            let now = self.t0.elapsed().as_millis() as u64;
            if p.cool_until_ms.load(Relaxed) > now {
                continue;
            }
            let body = json!({
                "model": p.model, "temperature": 0, "max_tokens": self.max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]
            });
            let res = self
                .http
                .post(&p.url)
                .bearer_auth(&p.key)
                .header("api-key", &p.key) // Azure OpenAI's auth header; others ignore it
                .json(&body)
                .send()
                .await;
            let cool_secs = match res {
                Ok(r) if r.status().is_success() => {
                    let text = r.json::<Value>().await.ok().and_then(|v| {
                        v["choices"][0]["message"]["content"]
                            .as_str()
                            .map(str::to_owned)
                    });
                    match text {
                        Some(t) => {
                            self.store(k, &t);
                            return Ok(t);
                        }
                        None => 5,
                    }
                }
                Ok(r) if r.status() == 429 => r
                    .headers()
                    .get("retry-after")
                    .and_then(|h| h.to_str().ok()?.parse().ok())
                    .unwrap_or(30)
                    .min(120),
                _ => 5,
            };
            p.cool_until_ms.store(now + cool_secs * 1000, Relaxed);
        }
        Err(LlmError::Failed)
    }

    fn store(&self, k: &str, v: &str) {
        let mut c = self.cache.lock();
        if c.len() >= 20_000 {
            c.clear(); // ponytail: crude eviction; use an LRU if prompts are mostly unique
        }
        c.insert(k.into(), v.into());
        drop(c);
        if self.mode == Mode::Record {
            if let Ok(mut f) = std::fs::OpenOptions::new()
                .create(true)
                .append(true)
                .open(&self.file)
            {
                let _ = writeln!(f, "{}", json!({"k": k, "v": v}));
            }
        }
    }
}

/// Models wrap JSON in prose or ``` fences: take the outermost {...} or [...].
pub fn extract_json(s: &str) -> Option<Value> {
    let (a, b) = (s.find(['{', '['])?, s.rfind(['}', ']'])?);
    serde_json::from_str(s.get(a..=b)?).ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::{http::StatusCode, routing::post, Json, Router};
    use std::sync::atomic::AtomicUsize;

    static HITS: AtomicUsize = AtomicUsize::new(0);

    async fn serve(app: Router) -> String {
        let l = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}", l.local_addr().unwrap());
        tokio::spawn(async move { axum::serve(l, app).await.unwrap() });
        url
    }

    #[tokio::test]
    async fn fallback_coalesce_cache() {
        let bad = Router::new().route(
            "/chat/completions",
            post(|| async { StatusCode::INTERNAL_SERVER_ERROR }),
        );
        let good = Router::new().route(
            "/chat/completions",
            post(|| async {
                HITS.fetch_add(1, Relaxed);
                tokio::time::sleep(Duration::from_millis(100)).await;
                Json(json!({"choices": [{"message": {"content": "```json\n{\"ok\": 1}\n```"}}]}))
            }),
        );
        std::env::set_var("T_KEY", "k");
        std::env::set_var(
            "LLM_PROVIDERS",
            format!("{}|T_KEY|m,{}|T_KEY|m", serve(bad).await, serve(good).await),
        );
        std::env::set_var("LLM_CACHE_FILE", "target/no-such-cache.jsonl");
        let llm = Arc::new(Llm::from_env());

        // 20 identical concurrent prompts: bad provider fails, good one answers, exactly ONE upstream call.
        let hs: Vec<_> = (0..20)
            .map(|_| {
                let l = llm.clone();
                tokio::spawn(async move { l.ask("sys", "hi").await })
            })
            .collect();
        for h in hs {
            let out = h.await.unwrap().unwrap();
            assert_eq!(extract_json(&out), Some(json!({"ok": 1})));
        }
        assert_eq!(HITS.load(Relaxed), 1);
        llm.ask("sys", "hi").await.unwrap(); // cache hit
        assert_eq!(HITS.load(Relaxed), 1);
        assert_eq!(extract_json("no json"), None);
    }
}
