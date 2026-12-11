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

/// Cache entries are tied to the prompt version: a prompt fix invalidates old compilations.
fn prompt_hash() -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in SYSTEM.bytes() {
        h = (h ^ b as u64).wrapping_mul(0x100000001b3);
    }
    format!("{h:016x}")
}

const OPS: [&str; 10] = [
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "in",
    "not_in",
    "contains_any",
    "is_missing",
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
                if v["p"].as_str() != Some(prompt_hash().as_str()) {
                    continue;
                }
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
    let (Some(_), Some(op)) = (
        o.get("fact").and_then(Value::as_str),
        o.get("op").and_then(Value::as_str),
    ) else {
        return false;
    };
    // A wrong-shaped value never fails loudly in the engine, it is just always false: reject it here so
    // the repair round / another lane is used (ontology gate, as in xgong12/policycompiler, #8).
    // Invented f.* names are a soft issue in check(): repair, else unknown.*.
    let v = o.get("value").unwrap_or(&Value::Null);
    match op {
        "gt" | "gte" | "lt" | "lte" => v.is_i64() || v.is_u64(),
        "in" | "not_in" => v.is_array(),
        "contains_any" => v.as_array().is_some_and(|a| a.iter().all(Value::is_string)),
        _ => OPS.contains(&op),
    }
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
    t.split('"')
        .skip(1)
        .step_by(2)
        .map(str::to_string)
        .collect()
}

/// Parse + check one LLM answer. Err = unusable (bad shape, hallucinated number or string).
/// Ok((c, Some(e))) = usable after deterministic cleanup, but worth one repair attempt with `e`.
fn check(text: &str, raw: &str) -> Result<(Compiled, Option<String>), String> {
    let v = extract_json(raw).ok_or("the answer is not a JSON object")?;
    let when = v.get("when").ok_or("missing \"when\"")?.clone();
    if !valid_cond(&when, 0) {
        return Err("\"when\" is not a valid condition (all / any / not / {fact, op, value} with a listed op)".into());
    }
    let field = |k: &str| {
        v.get(k)
            .and_then(Value::as_str)
            .map(str::to_uppercase)
            .unwrap_or_default()
    };
    let (decision, reason) = (field("decision"), field("reason"));
    if !DECISIONS.contains(&decision.as_str()) || !REASONS.contains(&reason.as_str()) {
        return Err("decision or reason is not one of the allowed values".into());
    }
    let freeze = v.get("freeze").and_then(Value::as_bool).unwrap_or(false) && decision == "DECLINE";
    let stop = v
        .get("stop")
        .and_then(Value::as_bool)
        .ok_or("missing boolean \"stop\"")?;
    let tn = text_numbers(text);
    let mut nums = vec![];
    numbers_in(&when, &mut nums);
    if let Some(n) = nums.iter().find(|n| !tn.contains(n)) {
        return Err(format!("the number {n} does not appear in the rule text"));
    }
    let mut strs = vec![];
    strings_in(&when, &mut strs);
    for q in text_quotes(text) {
        if !strs.contains(&q) {
            return Err(format!(
                "the quoted text \"{q}\" must be used exactly as a value"
            ));
        }
    }
    // ---- soft checks: the answer stays usable, but the model gets one repair attempt ----
    let digits = |s: &str| -> Vec<i128> {
        s.split(|c: char| !c.is_ascii_digit())
            .filter_map(|d| d.parse().ok())
            .collect()
    };
    let mut soft = vec![];
    let mut names = vec![];
    crate::engine::fact_names(&when, &mut names);
    let mut when = when;
    for f in &names {
        // A non-keyword, or a keyword whose window the text never says (nearest-window guess),
        // means "no keyword has this": the desk rule is unknown.* (it reads as missing).
        let wrong = match crate::engine::fact_numbers(f) {
            None => Some(format!("fact \"{f}\" is not a keyword")),
            Some(_) if f.starts_with("f.") => {
                digits(f).into_iter().find(|d| !tn.contains(d)).map(|d| {
                    format!("fact \"{f}\" has a {d}-unit window that the rule text never mentions")
                })
            }
            Some(_) => None,
        };
        if let Some(e) = wrong {
            soft.push(e);
            let to = format!("unknown.{}", f.trim_start_matches("f."));
            rename_fact(&mut when, f, &to);
        }
    }
    let mut names = vec![];
    crate::engine::fact_names(&when, &mut names);
    if !names.iter().any(|f| f.starts_with("unknown.")) {
        let mut covered = nums.clone();
        for s in &strs {
            covered.extend(digits(s)); // age bands "60+", "18-25"
        }
        for f in &names {
            covered.extend(crate::engine::fact_numbers(f).unwrap_or_default());
        }
        let bare: String = text.split('"').step_by(2).collect::<Vec<_>>().join(" ");
        if let Some(n) = text_numbers(&bare).iter().find(|n| !covered.contains(n)) {
            soft.push(format!("the number {n} in the rule text is not used"));
        }
    }
    let soft = (!soft.is_empty()).then(|| {
        soft.join("; ")
            + ". Every number must be a value or the window of the exact keyword; if no keyword has that window, use \"unknown.<name>\""
    });
    Ok((
        Compiled {
            when: canon(&when),
            decision,
            reason,
            freeze,
            stop,
        },
        soft,
    ))
}

fn rename_fact(v: &mut Value, from: &str, to: &str) {
    match v {
        Value::Object(o) => {
            if o.get("fact").and_then(Value::as_str) == Some(from) {
                o.insert("fact".into(), Value::String(to.into()));
            }
            o.iter_mut()
                .filter(|(k, _)| k.as_str() != "value")
                .for_each(|(_, x)| rename_fact(x, from, to));
        }
        Value::Array(a) => a.iter_mut().for_each(|x| rename_fact(x, from, to)),
        _ => {}
    }
}

fn same(a: &Compiled, b: &Compiled) -> bool {
    a == b
}

/// Some((answer, clean)): clean = passed every check; otherwise cleaned up after a failed repair.
async fn ask_lane(i: usize, text: &str, deadline: Instant) -> Option<(Compiled, bool)> {
    let lane = lanes().get(i)?;
    let mut user = format!("Rule text:\n{text}\n\nReturn only the JSON object.");
    let t0 = Instant::now();
    let mut usable = None; // best soft-failed answer, already cleaned up deterministically
    for repair in [false, true] {
        let Some(r) = lane.ask(SYSTEM, &user, deadline).await else {
            break;
        };
        let e = match check(text, &r) {
            Ok((c, None)) => {
                eprintln!(
                    "compile lane={} ok repair={repair} {}ms",
                    lane.name,
                    t0.elapsed().as_millis()
                );
                return Some((c, true));
            }
            Ok((c, Some(e))) => {
                usable = Some(c);
                e
            }
            Err(e) => e,
        };
        eprintln!("compile lane={} flagged (repair={repair}): {e}", lane.name);
        if repair || Instant::now() + Duration::from_millis(2500) >= deadline {
            break;
        }
        user = format!(
            "Rule text:\n{text}\n\nYour previous answer was:\n{r}\n\nIt has a problem: {e}.\nRe-read the rule text and the keyword table, then return the corrected JSON object only."
        );
    }
    usable.map(|c| (c, false))
}

/// Ensemble: available lanes in priority order, asked in parallel pairs, until two answers agree.
/// No agreement by the deadline -> the highest-priority valid answer.
async fn compile_uncached(text: &str) -> Option<Compiled> {
    let ms: u64 = std::env::var("COMPILE_DEADLINE_MS")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(6500);
    let deadline = Instant::now() + Duration::from_millis(ms);
    let mut order: Vec<usize> = (0..lanes().len())
        .filter(|&i| lanes()[i].available(deadline - Duration::from_millis(1500)))
        .collect();
    let mut votes: Vec<(usize, Compiled)> = vec![];
    // Paid primary lane alone first when it is free right now: a clean answer is accepted at once
    // (~2 s); the free lanes only vote when it fails or its answer was flagged.
    if lanes()
        .first()
        .is_some_and(|l| l.name == "azure" && l.available(Instant::now()))
    {
        order.retain(|&i| i != 0);
        match ask_lane(0, text, deadline).await {
            Some((c, true)) => return Some(c),
            Some((c, false)) => votes.push((0, c)),
            None => {}
        }
    }
    for pair in order.chunks(2) {
        if Instant::now() + Duration::from_millis(900) >= deadline {
            break;
        }
        let a = ask_lane(pair[0], text, deadline);
        let b = async {
            match pair.get(1) {
                Some(&j) => ask_lane(j, text, deadline).await,
                None => None,
            }
        };
        let (ra, rb) = tokio::join!(a, b);
        for (i, r) in [
            (pair[0], ra),
            (pair.get(1).copied().unwrap_or(usize::MAX), rb),
        ] {
            if let Some((c, _)) = r {
                if votes.iter().any(|(_, v)| same(v, &c)) {
                    return Some(c);
                }
                votes.push((i, c));
            }
        }
    }
    if votes.len() > 1 {
        eprintln!("compile: no agreement, using highest-priority answer: {text}");
    }
    votes.sort_by_key(|(i, _)| *i);
    if let Some((_, c)) = votes.into_iter().next() {
        return Some(c);
    }
    // No lane answered (none configured, all rate limited, or all failed): the deterministic
    // parser (#4) still compiles the common shapes, so the rule runs instead of being skipped.
    let v = crate::fallback::parse(text);
    eprintln!(
        "compile: no lane answered, fallback parser {}",
        if v.is_some() { "ok" } else { "gave up" }
    );
    v
}

// ---------- template reuse: same sentence, different numbers / quoted values ----------

/// Text with every integer and every double-quoted literal replaced by a slot marker.
fn template_key(t: &str) -> String {
    let mut out = String::new();
    let parts: Vec<&str> = t.split('"').collect();
    for (i, p) in parts.iter().enumerate() {
        if i % 2 == 1 {
            out.push_str("\"$S\"");
            continue;
        }
        let b = p.as_bytes();
        let mut j = 0;
        while j < b.len() {
            if b[j].is_ascii_digit() {
                while j < b.len() && b[j].is_ascii_digit() {
                    j += 1;
                }
                if out.ends_with('-') && !out.ends_with("--") {
                    out.pop(); // the sign belongs to the number
                }
                out.push('#');
            } else {
                let ch = p[j..].chars().next().unwrap_or(' ');
                out.push(ch);
                j += ch.len_utf8();
            }
        }
    }
    out
}

/// Map every value in `tree` from the old text's slots to the new text's slots.
/// Gives up (None) if a value is ambiguous or a non-value slot (e.g. a window size) changed.
fn retarget(old_text: &str, new_text: &str, tree: &Value) -> Option<Value> {
    let (on, nn) = (text_numbers(old_text), text_numbers(new_text));
    let (oq, nq) = (text_quotes(old_text), text_quotes(new_text));
    if on.len() != nn.len() || oq.len() != nq.len() {
        return None;
    }
    let mut used_n = vec![false; on.len()];
    let mut used_q = vec![false; oq.len()];
    fn walk(
        v: &Value,
        on: &[i128],
        nn: &[i128],
        oq: &[String],
        nq: &[String],
        un: &mut [bool],
        uq: &mut [bool],
        is_value: bool,
    ) -> Option<Value> {
        Some(match v {
            Value::Object(o) => {
                let mut m = serde_json::Map::new();
                for (k, x) in o {
                    m.insert(
                        k.clone(),
                        walk(x, on, nn, oq, nq, un, uq, is_value || k == "value")?,
                    );
                }
                Value::Object(m)
            }
            Value::Array(a) => Value::Array(
                a.iter()
                    .map(|x| walk(x, on, nn, oq, nq, un, uq, is_value))
                    .collect::<Option<_>>()?,
            ),
            Value::Number(_) if is_value => {
                let x = v.as_i64().map(i128::from)?;
                let pos: Vec<usize> = (0..on.len()).filter(|&i| on[i] == x).collect();
                let targets: Vec<i128> = pos.iter().map(|&i| nn[i]).collect();
                if pos.is_empty() || targets.iter().any(|t| *t != targets[0]) {
                    return None;
                }
                pos.iter().for_each(|&i| un[i] = true);
                json!(targets[0] as i64)
            }
            Value::String(s) if is_value => {
                let pos: Vec<usize> = (0..oq.len()).filter(|&i| &oq[i] == s).collect();
                if pos.is_empty() {
                    return Some(v.clone()); // enum value, not a quoted literal
                }
                let targets: Vec<&String> = pos.iter().map(|&i| &nq[i]).collect();
                if targets.iter().any(|t| *t != targets[0]) {
                    return None;
                }
                pos.iter().for_each(|&i| uq[i] = true);
                json!(targets[0])
            }
            _ => v.clone(),
        })
    }
    let out = walk(tree, &on, &nn, &oq, &nq, &mut used_n, &mut used_q, false)?;
    // every slot that is not a value (window sizes, "60+" bands...) must be unchanged
    if (0..on.len()).any(|i| !used_n[i] && on[i] != nn[i])
        || (0..oq.len()).any(|i| !used_q[i] && oq[i] != nq[i])
    {
        return None;
    }
    Some(out)
}

fn from_template(text: &str) -> Option<Compiled> {
    let key = template_key(text);
    let done = cache().done.lock();
    for (t, c) in done.iter() {
        if template_key(t) == key {
            if let Some(when) = retarget(t, text, &c.when) {
                return Some(Compiled {
                    when: canon(&when),
                    ..c.clone()
                });
            }
        }
    }
    None
}

/// One whole line per write, one writer at a time: the rules of a ruleset compile in parallel, and
/// `writeln!` with a formatted `Value` issues many small writes that interleaved into corrupt lines.
fn append_line(file: &str, line: &str) {
    static W: Mutex<()> = Mutex::new(());
    let _g = W.lock();
    if let Ok(mut f) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(file)
    {
        let _ = f.write_all(format!("{line}\n").as_bytes());
    }
}

pub async fn compile_text(text: &str) -> Option<Compiled> {
    let c = cache();
    if let Some(r) = c.done.lock().get(text) {
        return Some(r.clone());
    }
    if let Some(r) = from_template(text) {
        eprintln!("compile: template hit");
        c.done.lock().insert(text.to_string(), r.clone());
        return Some(r);
    }
    let flight = c
        .flights
        .lock()
        .entry(text.to_string())
        .or_default()
        .clone();
    let r = flight
        .get_or_init(|| async {
            let r = compile_uncached(text).await;
            if let Some(rule) = &r {
                c.done.lock().insert(text.to_string(), rule.clone());
                append_line(
                    &c.file,
                    &json!({"p": prompt_hash(), "text": text, "rule": rule}).to_string(),
                );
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
    fn cache_append_keeps_whole_lines() {
        let p = std::env::temp_dir().join(format!("nw-cache-append-{}.jsonl", std::process::id()));
        let _ = std::fs::remove_file(&p);
        let file = p.to_string_lossy().to_string();
        let pad = "x".repeat(5000); // bigger than one atomic pipe-sized write
        std::thread::scope(|s| {
            for t in 0..16 {
                let (file, pad) = (&file, &pad);
                s.spawn(move || {
                    for i in 0..50 {
                        append_line(file, &json!({"t": t, "i": i, "pad": pad}).to_string());
                    }
                });
            }
        });
        let text = std::fs::read_to_string(&p).unwrap_or_default();
        let _ = std::fs::remove_file(&p);
        assert_eq!(text.lines().count(), 800);
        assert!(text
            .lines()
            .all(|l| serde_json::from_str::<Value>(l).is_ok()));
    }
    #[test]
    fn checks() {
        assert_eq!(
            text_numbers("at least 50000 Taka, -5 or 10 minutes"),
            vec![50000, -5, 10]
        );
        assert_eq!(
            text_quotes(r#"memo has "Cash" or "bKash""#),
            vec!["Cash", "bKash"]
        );
        let a = canon(
            &json!({"all":[{"all":[{"fact":"b","op":"eq","value":1}]},{"fact":"a","op":"eq","value":2}]}),
        );
        let b = canon(
            &json!({"all":[{"fact":"a","op":"eq","value":2},{"fact":"b","op":"eq","value":1}]}),
        );
        assert_eq!(a, b);
        let t1 = r#"If the amount is 50000 Taka or more and 1 or more payments in the 10 minutes before, and memo has "gift", hold"#;
        let t2 = r#"If the amount is 70000 Taka or more and 2 or more payments in the 10 minutes before, and memo has "prize", hold"#;
        let t3 = r#"If the amount is 70000 Taka or more and 2 or more payments in the 15 minutes before, and memo has "prize", hold"#;
        assert_eq!(template_key(t1), template_key(t2));
        let tree = json!({"all":[{"fact":"event.amount","op":"gte","value":50000},{"fact":"f.out_count_10m","op":"gte","value":1},{"fact":"event.memo","op":"contains_any","value":["gift"]}]});
        let got = retarget(t1, t2, &tree).unwrap();
        assert_eq!(
            got,
            json!({"all":[{"fact":"event.amount","op":"gte","value":70000},{"fact":"f.out_count_10m","op":"gte","value":2},{"fact":"event.memo","op":"contains_any","value":["prize"]}]})
        );
        assert!(
            retarget(t1, t3, &tree).is_none(),
            "window changed -> must not reuse"
        );
        let t4 = "If the amount is -5 or more";
        assert_eq!(template_key(t4), "If the amount is # or more");
    }

    /// The deterministic checks must accept every hand-labelled answer in the corpus
    /// (a false rejection would skip a correct rule), and reject the known LLM slips.
    #[test]
    fn checks_accept_corpus_answers() {
        let corpus = include_str!("../../tests/rules_corpus.jsonl");
        let mut bad = vec![];
        for (i, line) in corpus
            .lines()
            .enumerate()
            .filter(|(_, l)| !l.trim().is_empty())
        {
            let v: Value = serde_json::from_str(line).unwrap();
            let e = &v["expected"];
            let answer = json!({"when": e["when"], "decision": e["then"]["decision"], "reason": e["then"]["reason"],
                                "freeze": e["then"]["freeze"], "stop": e["stop"]});
            match check(v["text"].as_str().unwrap(), &answer.to_string()) {
                Ok((c, None)) if c.when == canon(&e["when"]) => {}
                other => bad.push(format!("line {}: {other:?}", i + 1)),
            }
        }
        assert!(
            bad.is_empty(),
            "{} corpus answers flagged or changed:\n{}",
            bad.len(),
            bad.join("\n")
        );
        // nearest-window guess: flagged, and the leaf becomes unknown.* (reads as missing)
        let t = "Hold it as card testing when the account made 1 or more outgoing payments in the 45 minutes before this one.";
        let near = json!({"when":{"fact":"f.out_cnt_60m","op":"gte","value":1},"decision":"HOLD","reason":"CARD_TESTING","freeze":false,"stop":false});
        let (c, e) = check(t, &near.to_string()).unwrap();
        assert!(e.unwrap().contains("60-unit window"));
        assert_eq!(c.when["fact"], "unknown.out_cnt_60m");
        let invented = json!({"when":{"fact":"f.out_cnt_45m","op":"gte","value":1},"decision":"HOLD","reason":"CARD_TESTING","freeze":false,"stop":false});
        assert!(check(t, &invented.to_string())
            .unwrap()
            .1
            .unwrap()
            .contains("not a keyword"));
        let dropped = json!({"when":{"fact":"event.amount","op":"gte","value":1},"decision":"HOLD","reason":"CARD_TESTING","freeze":false,"stop":false});
        assert!(check(t, &dropped.to_string())
            .unwrap()
            .1
            .unwrap()
            .contains("number 45"));
    }

    #[test]
    fn leaf_shape_gate() {
        // #8: wrong-shaped values compile to a leaf that is silently always false. (Invented f.* names are
        // handled by check()'s soft path: repair, else unknown.*; see checks_accept_corpus_answers.)
        let bad = [
            json!({"fact":"event.amount","op":"gte","value":"50000"}),
            json!({"fact":"event.amount","op":"gt","value":1.5}),
            json!({"fact":"event.channel","op":"in","value":"APP"}),
            json!({"fact":"event.memo","op":"contains_any","value":["gift", 1]}),
        ];
        for c in &bad {
            assert!(!valid_cond(c, 0), "accepted {c}");
        }
        assert!(valid_cond(
            &json!({"fact":"unknown.risk_score","op":"gte","value":80}),
            0
        ));
        assert!(valid_cond(
            &json!({"fact":"f.out_count_10m","op":"is_missing","value":null}),
            0
        ));
        // every known-good tree in the corpus and the hand-compiled cache must still pass
        for l in include_str!("../../tests/rules_corpus.jsonl")
            .lines()
            .chain(include_str!("../../tests/compiled_rules.jsonl").lines())
        {
            let Ok(v) = serde_json::from_str::<Value>(l) else {
                continue;
            };
            let when = v.get("rule").or(v.get("expected")).map(|r| &r["when"]);
            assert!(
                when.is_some_and(|w| valid_cond(w, 0)),
                "rejected good tree: {l}"
            );
        }
    }
}
