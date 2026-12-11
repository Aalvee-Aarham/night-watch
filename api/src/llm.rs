//! Minimal OpenAI-compatible client with "lanes" (one model + a pool of rotated keys).
//! Env LLM_LANES = "name|base_url|KEYS_ENV|model|extra_json;..."  (KEYS_ENV holds comma-separated keys)
use parking_lot::Mutex;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};
use std::sync::OnceLock;
use std::time::{Duration, Instant};

pub struct Lane {
    pub name: String,
    url: String,
    keys: Vec<String>,
    pub model: String,
    extra: Value,
    rr: AtomicUsize,
    cool: Mutex<HashMap<usize, Instant>>,
}

const DEFAULT_LANES: &str = "groq|https://api.groq.com/openai/v1|GROQ_API_KEYS|openai/gpt-oss-120b|{\"reasoning_effort\":\"medium\"};\ngemini|https://generativelanguage.googleapis.com/v1beta/openai|GEMINI_API_KEYS|gemini-3.5-flash|{\"reasoning_effort\":\"low\"};\ngemini38|https://generativelanguage.googleapis.com/v1beta/openai|GEMINI_API_KEYS|gemini-3.8-flash|{\"reasoning_effort\":\"low\"};\nqwen|https://api.groq.com/openai/v1|GROQ_API_KEYS|qwen/qwen3.8-27b|{};\ngemini37|https://generativelanguage.googleapis.com/v1beta/openai|GEMINI_API_KEYS|gemini-3.7-flash|{\"reasoning_effort\":\"low\"};\noss20|https://api.groq.com/openai/v1|GROQ_API_KEYS|openai/gpt-oss-20b|{\"reasoning_effort\":\"medium\"};\ngeminilite|https://generativelanguage.googleapis.com/v1beta/openai|GEMINI_API_KEYS|gemini-3.5-flash-lite|{\"reasoning_effort\":\"low\"};\ngeminilatest|https://generativelanguage.googleapis.com/v1beta/openai|GEMINI_API_KEYS|gemini-flash-latest|{\"reasoning_effort\":\"low\"}";

fn http() -> &'static reqwest::Client {
    static C: OnceLock<reqwest::Client> = OnceLock::new();
    C.get_or_init(|| reqwest::Client::builder().build().expect("http"))
}

pub fn lanes() -> &'static Vec<Lane> {
    static L: OnceLock<Vec<Lane>> = OnceLock::new();
    L.get_or_init(|| {
        let spec = std::env::var("LLM_LANES").unwrap_or_else(|_| DEFAULT_LANES.into());
        let mut v: Vec<Lane> = spec
            .split(';')
            .filter_map(|s| {
                let p: Vec<&str> = s.trim().splitn(5, '|').collect();
                if p.len() < 4 {
                    return None;
                }
                let keys: Vec<String> = std::env::var(p[2])
                    .unwrap_or_default()
                    .split(',')
                    .map(|k| {
                        k.trim_matches(|c: char| {
                            c == '"' || c == '[' || c == ']' || c == '\'' || c.is_whitespace()
                        })
                        .to_string()
                    })
                    .filter(|k| !k.is_empty())
                    .collect();
                if keys.is_empty() {
                    return None;
                }
                Some(Lane {
                    name: p[0].into(),
                    url: format!("{}/chat/completions", p[1].trim_end_matches('/')),
                    keys,
                    model: p[3].into(),
                    extra: p
                        .get(4)
                        .and_then(|e| serde_json::from_str(e).ok())
                        .unwrap_or(json!({})),
                    rr: AtomicUsize::new(0),
                    cool: Mutex::default(),
                })
            })
            .collect();
        // Azure OpenAI (paid, 200K TPM) is the primary lane when configured; free lanes vote with it
        // and take over while it is rate limited. Small max_tokens: Azure counts it against TPM upfront.
        if let (Ok(ep), Ok(key)) = (
            std::env::var("AZURE_OPENAI_ENDPOINT"),
            std::env::var("AZURE_OPENAI_KEY"),
        ) {
            v.insert(
                0,
                Lane {
                    name: "azure".into(),
                    url: format!("{}/openai/v1/chat/completions", ep.trim_end_matches('/')),
                    keys: vec![key],
                    model: std::env::var("AZURE_OPENAI_DEPLOYMENT")
                        .unwrap_or_else(|_| "mini".into()),
                    extra: json!({"max_tokens": 1000}),
                    rr: AtomicUsize::new(0),
                    cool: Mutex::default(),
                },
            );
        }
        v
    })
}

impl Lane {
    /// At least one key not cooling down (rate limited or dead) by time `by`.
    pub fn available(&self, by: Instant) -> bool {
        let c = self.cool.lock();
        (0..self.keys.len()).any(|i| c.get(&i).is_none_or(|t| *t <= by))
    }

    /// Up to 3 attempts on different keys before `deadline`. None on failure.
    pub async fn ask(&self, system: &str, user: &str, deadline: Instant) -> Option<String> {
        for _ in 0..3 {
            let now = Instant::now();
            if now + Duration::from_millis(300) >= deadline {
                return None;
            }
            let n = self.keys.len();
            let mut idx = None;
            for _ in 0..n {
                let i = self.rr.fetch_add(1, Relaxed) % n;
                if self.cool.lock().get(&i).is_none_or(|t| *t <= now) {
                    idx = Some(i);
                    break;
                }
            }
            let Some(i) = idx else {
                // Every key cooling: wait for the first one if that still leaves time, else give up.
                let wake = self.cool.lock().values().min().copied()?;
                if wake + Duration::from_millis(1500) >= deadline {
                    return None;
                }
                tokio::time::sleep_until(wake.into()).await;
                continue;
            };
            let mut body = json!({
                "model": self.model, "temperature": 0, "max_tokens": 6000,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]
            });
            if let (Some(b), Some(e)) = (body.as_object_mut(), self.extra.as_object()) {
                for (k, v) in e {
                    b.insert(k.clone(), v.clone());
                }
            }
            let res = http()
                .post(&self.url)
                .bearer_auth(&self.keys[i])
                .header("api-key", &self.keys[i])
                .timeout(deadline - now)
                .json(&body)
                .send()
                .await;
            let cool = match res {
                Ok(r) if r.status().is_success() => {
                    if let Some(t) = r.json::<Value>().await.ok().and_then(|v| {
                        v["choices"][0]["message"]["content"]
                            .as_str()
                            .map(str::to_owned)
                    }) {
                        return Some(t);
                    }
                    5
                }
                Ok(r) => {
                    let st = r.status().as_u16();
                    let retry = r
                        .headers()
                        .get("retry-after")
                        .and_then(|h| h.to_str().ok()?.trim().parse::<u64>().ok())
                        .map(|s| s.clamp(1, 60));
                    let txt = r.text().await.unwrap_or_default();
                    eprintln!(
                        "llm {} key#{i} HTTP {st}: {}",
                        self.name,
                        txt.chars().take(200).collect::<String>()
                    );
                    match st {
                        429 => retry.unwrap_or(60),
                        401 | 403 | 404 => 86_400,
                        _ => 5,
                    } // dead key/model: disable
                }
                Err(e) => {
                    eprintln!("llm {} key#{i} error: {e}", self.name);
                    5
                }
            };
            self.cool
                .lock()
                .insert(i, Instant::now() + Duration::from_secs(cool));
        }
        None
    }
}

/// Models sometimes wrap JSON in prose or fences: take the outermost {...}.
pub fn extract_json(s: &str) -> Option<Value> {
    let (a, b) = (s.find('{')?, s.rfind('}')?);
    serde_json::from_str(s.get(a..=b)?).ok()
}
