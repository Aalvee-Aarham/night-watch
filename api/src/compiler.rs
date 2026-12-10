//! English rule text -> compiled rule (Rule Language §1). LLM ensemble + structural checks + cache.
use crate::engine::{Compiled, Rule, Ruleset};
use crate::llm::{extract_json, lanes};
use parking_lot::Mutex;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::Write;
use std::sync::{Arc, OnceLock};
use std::time::{Duration, Instant};
use tokio::sync::OnceCell;

const SYSTEM: &str = include_str!("prompt.txt");

const OPS: [&str; 10] = [
    "eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing",
];
const DECISIONS: [&str; 3] = ["APPROVE", "HOLD", "DECLINE"];
const REASONS: [&str; 6] = [
    "ACCOUNT_TAKEOVER",
    "MULE_ACTIVITY",
    "SOCIAL_ENGINEERING_SCAM",
    "CARD_TESTING",
    "DORMANT_REACTIVATION",
    "NONE",
];

type Flight = Arc<OnceCell<Option<Compiled>>>;

struct Cache {
    done: Mutex<HashMap<String, Compiled>>,
    flights: Mutex<HashMap<String, Flight>>,
    file: String,
}

fn cache() -> &'static Cache {
    static C: OnceLock<Cache> = OnceLock::new();
    C.get_or_init(|| {
        let file = std::env::var("RULES_CACHE").unwrap_or_else(|_| "rules_cache.jsonl".into());
        let mut done = HashMap::new();
        for l in std::fs::read_to_string(&file).unwrap_or_default().lines() {
            if let Ok(v) = serde_json::from_str::<Value>(l) {
                if let (Some(t), Ok(c)) = (
                    v["text"].as_str(),
                    serde_json::from_value::<Compiled>(v["rule"].clone()),
                ) {
                    done.insert(t.to_string(), c);
                }
            }
        }
        Cache {
            done: Mutex::new(done),
            flights: Mutex::default(),
            file,
        }
    })
}

/// Cache lookup only (no LLM): lets a night pick up a rule that compiled after its ruleset arrived.
pub fn cached(text: &str) -> Option<Compiled> {
    cache().done.lock().get(text).cloned()
}

pub fn cached_count() -> usize {
    cache().done.lock().len()
}

fn valid_cond(c: &Value, depth: usize) -> bool {
    if depth > 8 {
        return false;
    }
    let Some(o) = c.as_object() else { return false };
    if let Some(a) = o.get("all").or_else(|| o.get("any")) {
        return o.len() == 1
            && a.as_array()
                .is_some_and(|a| a.iter().all(|x| valid_cond(x, depth + 1)));
    }
    if let Some(n) = o.get("not") {
        return o.len() == 1 && valid_cond(n, depth + 1);
    }
    o.get("fact").is_some_and(Value::is_string)
        && o.get("op")
            .and_then(Value::as_str)
            .is_some_and(|op| OPS.contains(&op))
}

/// Canonical form for comparing two compilations: flatten nested all/all, any/any, unwrap singletons, sort children.
pub(crate) fn canon(c: &Value) -> Value {
    let o = match c.as_object() {
        Some(o) => o,
        None => return c.clone(),
    };
    for k in ["all", "any"] {
        if let Some(a) = o.get(k).and_then(Value::as_array) {
            let mut kids: Vec<Value> = vec![];
            for x in a.iter().map(canon) {
                match x.get(k).and_then(Value::as_array) {
                    Some(inner) => kids.extend(inner.iter().cloned()),
                    None => kids.push(x),
                }
            }
            if kids.len() == 1 {
                return kids.pop().unwrap_or(Value::Null);
            }
            kids.sort_by_key(|v| v.to_string());
            return json!({ k: kids });
        }
    }
    if let Some(n) = o.get("not") {
        return json!({"not": canon(n)});
    }
    let op = o.get("op").and_then(Value::as_str).unwrap_or("");
    let value = if op == "is_missing" {
        Value::Null
    } else {
        o.get("value").cloned().unwrap_or(Value::Null)
    };
    json!({"fact": o.get("fact"), "op": op, "value": value})
}

fn numbers_in(v: &Value, out: &mut Vec<i128>) {
    match v {
        Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                out.push(i as i128)
            } else if let Some(u) = n.as_u64() {
                out.push(u as i128)
            }
        }
        Value::Array(a) => a.iter().for_each(|x| numbers_in(x, out)),
        Value::Object(o) => o.values().for_each(|x| numbers_in(x, out)),
        _ => {}
    }
}
fn strings_in(v: &Value, out: &mut Vec<String>) {
    match v {
        Value::String(s) => out.push(s.clone()),
        Value::Array(a) => a.iter().for_each(|x| strings_in(x, out)),
        Value::Object(o) => o
            .iter()
            .filter(|(k, _)| k.as_str() != "fact" && k.as_str() != "op")
            .for_each(|(_, x)| strings_in(x, out)),
        _ => {}
    }
}

/// Integers written in the text (with optional leading minus).
fn text_numbers(t: &str) -> Vec<i128> {
    let b = t.as_bytes();
    let mut out = vec![];
    let mut i = 0;
    while i < b.len() {
        if b[i].is_ascii_digit() {
            let s = i;
            while i < b.len() && b[i].is_ascii_digit() {
                i += 1;
            }
            let neg = s > 0 && b[s - 1] == b'-' && (s < 2 || !b[s - 2].is_ascii_alphanumeric());
            if let Ok(n) = t[s..i].parse::<i128>() {
                out.push(if neg { -n } else { n });
            }
        } else {
            i += 1;
        }
    }
    out
}

/// Double-quoted literals in the text ("Cash", "GROCERY").
fn text_quotes(t: &str) -> Vec<String> {
    t.split('"').skip(1).step_by(2).map(str::to_string).collect()
}

/// Parse + check one LLM answer. Rejects hallucinated numbers/strings.
fn check(text: &str, raw: &str) -> Option<Compiled> {
    let v = extract_json(raw)?;
    let when = v.get("when")?.clone();
    if !valid_cond(&when, 0) {
        return None;
    }
    let decision = v.get("decision")?.as_str()?.to_uppercase();
    let reason = v.get("reason")?.as_str()?.to_uppercase();
    if !DECISIONS.contains(&decision.as_str()) || !REASONS.contains(&reason.as_str()) {
        return None;
    }
    let freeze = v.get("freeze").and_then(Value::as_bool).unwrap_or(false) && decision == "DECLINE";
    let stop = v.get("stop")?.as_bool()?;
    let tn = text_numbers(text);
    let mut nums = vec![];
    numbers_in(&when, &mut nums);
    if nums.iter().any(|n| !tn.contains(n)) {
        eprintln!("compile check: number not in text {nums:?}");
        return None;
    }
    let mut strs = vec![];
    strings_in(&when, &mut strs);
    for q in text_quotes(text) {
        if !strs.contains(&q) {
            eprintln!("compile check: quoted {q:?} not used");
            return None;
        }
    }
    Some(Compiled {
        when: canon(&when),
        decision,
        reason,
        freeze,
        stop,
    })
}

fn same(a: &Compiled, b: &Compiled) -> bool {
    a == b
}

async fn ask_lane(i: usize, text: &str, deadline: Instant) -> Option<Compiled> {
    let lane = lanes().get(i)?;
    let user = format!("Rule text:\n{text}\n\nReturn only the JSON object.");
    let t0 = Instant::now();
    let r = lane.ask(SYSTEM, &user, deadline).await;
    let c = r.as_deref().and_then(|r| check(text, r));
    eprintln!(
        "compile lane={} ok={} {}ms",
        lane.name,
        c.is_some(),
        t0.elapsed().as_millis()
    );
    c
}

/// Ensemble: first two lanes in parallel; agree -> done; disagree -> tie-break lanes in order.
async fn compile_uncached(text: &str) -> Option<Compiled> {
    let ms: u64 = std::env::var("COMPILE_DEADLINE_MS")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(6500);
    let deadline = Instant::now() + Duration::from_millis(ms);
    let n = lanes().len();
    if n == 0 {
        // No LLM lane (replay mode with no cache, or every lane disabled): the deterministic
        // parser is the only way to compile a rule. Without this the rule is skipped and the
        // night answers "no rules matched", which is wrong.
        let v = crate::fallback::parse(text);
        eprintln!(
            "compile: no lanes, fallback parser {}",
            if v.is_some() { "ok" } else { "gave up" }
        );
        return v;
    }
    let (a, b) = tokio::join!(ask_lane(0, text, deadline), ask_lane(1, text, deadline));
    let mut votes: Vec<Compiled> = [a, b].into_iter().flatten().collect();
    if votes.len() == 2 && same(&votes[0], &votes[1]) {
        return votes.pop();
    }
    for i in 2..n {
        if Instant::now() + Duration::from_millis(800) >= deadline {
            break;
        }
        if let Some(c) = ask_lane(i, text, deadline).await {
            if votes.iter().any(|v| same(v, &c)) {
                return Some(c);
            }
            votes.push(c);
        }
    }
    if votes.len() > 1 {
        eprintln!("compile: no agreement, using first lane's answer: {text}");
    }
    // Every lane failed: fall back to the deterministic parser, so the rule still runs.
    match votes.into_iter().next() {
        Some(v) => Some(v),
        None => {
            let v = crate::fallback::parse(text);
            eprintln!(
                "compile: no lane answered, fallback parser {}",
                if v.is_some() { "ok" } else { "gave up" }
            );
            v
        }
    }
}

pub async fn compile_text(text: &str) -> Option<Compiled> {
    let c = cache();
    if let Some(r) = c.done.lock().get(text) {
        return Some(r.clone());
    }
    let flight = c.flights.lock().entry(text.to_string()).or_default().clone();
    let r = flight
        .get_or_init(|| async {
            let r = compile_uncached(text).await;
            if let Some(rule) = &r {
                c.done.lock().insert(text.to_string(), rule.clone());
                if let Ok(mut f) = std::fs::OpenOptions::new()
                    .create(true)
                    .append(true)
                    .open(&c.file)
                {
                    let _ = writeln!(f, "{}", json!({"text": text, "rule": rule}));
                }
            }
            r
        })
        .await
        .clone();
    c.flights.lock().remove(text);
    r
}

/// Compile a whole ruleset. Rules that fail stay in the set but never match (we always ACK).
pub async fn compile_ruleset(rs: &Value) -> Ruleset {
    let mut out = Ruleset::default_only(rs);
    let items: Vec<Value> = rs["rules"].as_array().cloned().unwrap_or_default();
    let futs = items.iter().map(|r| {
        let text = r["text"].as_str().unwrap_or("").to_string();
        async move { compile_text(&text).await }
    });
    let compiled = futures_join_all(futs).await;
    for (r, c) in items.iter().zip(compiled) {
        out.rules.push(Rule {
            id: r["id"].as_str().unwrap_or("").into(),
            priority: r["priority"].as_i64().unwrap_or(0),
            enabled: r["enabled"].as_bool().unwrap_or(true),
            text: r["text"].as_str().unwrap_or("").into(),
            c,
        });
    }
    for r in out.rules.iter().filter(|r| r.c.is_none() && r.enabled) {
        let t = r.text.clone();
        tokio::spawn(async move {
            for wait in [2u64, 5, 15, 30] {
                tokio::time::sleep(Duration::from_secs(wait)).await;
                if compile_text(&t).await.is_some() {
                    return;
                }
            }
        });
    }
    out.rules
        .sort_by(|a, b| a.priority.cmp(&b.priority).then_with(|| a.id.cmp(&b.id)));
    out
}

/// Tiny join_all without pulling in the futures crate.
async fn futures_join_all<F: std::future::Future<Output = Option<Compiled>> + Send + 'static>(
    futs: impl Iterator<Item = F>,
) -> Vec<Option<Compiled>> {
    let handles: Vec<_> = futs.map(tokio::spawn).collect();
    let mut out = vec![];
    for h in handles {
        out.push(h.await.ok().flatten());
    }
    out
}

/// Fire-and-forget precompile when a RULES_UPDATE arrives early (out of order).
pub fn prewarm(rs: &Value) {
    for r in rs["rules"].as_array().cloned().unwrap_or_default() {
        if let Some(t) = r["text"].as_str().map(str::to_string) {
            tokio::spawn(async move {
                let _ = compile_text(&t).await;
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn checks() {
        assert_eq!(text_numbers("at least 50000 Taka, -5 or 10 minutes"), vec![50000, -5, 10]);
        assert_eq!(text_quotes(r#"memo has "Cash" or "bKash""#), vec!["Cash", "bKash"]);
        let a = canon(&json!({"all":[{"all":[{"fact":"b","op":"eq","value":1}]},{"fact":"a","op":"eq","value":2}]}));
        let b = canon(&json!({"all":[{"fact":"a","op":"eq","value":2},{"fact":"b","op":"eq","value":1}]}));
        assert_eq!(a, b);
    }
}
