//! Rule language runtime (Rule Language §1.3-§1.6, §2): facts, features, operators, rule evaluation.
use crate::validate::{parse_date, Ev, OUT_TYPES};
use serde_json::{json, Map, Value};
use std::collections::{HashMap, HashSet};
use unicode_normalization::UnicodeNormalization;

pub struct Hist {
    pub ty: String,
    pub ts: i64,
    pub raw: Value,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize, PartialEq)]
pub struct Compiled {
    pub when: Value,
    pub decision: String,
    pub reason: String,
    #[serde(default)]
    pub freeze: bool,
    pub stop: bool,
}

#[derive(Clone, Debug)]
pub struct Rule {
    pub id: String,
    pub priority: i64,
    pub enabled: bool,
    pub text: String,
    pub c: Option<Compiled>, // None = not compiled (yet): never matches; retried in the background
}

#[derive(Clone, Debug)]
pub struct Ruleset {
    pub default_decision: String,
    pub default_reason: String,
    pub rules: Vec<Rule>, // sorted by (priority, id)
}

impl Ruleset {
    pub fn default_only(rs: &Value) -> Ruleset {
        Ruleset {
            default_decision: rs["default"]["decision"]
                .as_str()
                .unwrap_or("APPROVE")
                .into(),
            default_reason: rs["default"]["reason"].as_str().unwrap_or("NONE").into(),
            rules: vec![],
        }
    }
}

/// Dotted path; null counts as missing. Arrays cannot be addressed.
pub fn path<'a>(v: &'a Value, p: &str) -> Option<&'a Value> {
    let mut cur = v;
    for k in p.split('.') {
        cur = cur.as_object()?.get(k)?;
    }
    (!cur.is_null()).then_some(cur)
}

pub struct Ctx<'a> {
    pub ev: &'a Ev,
    pub hist: &'a [Hist],
    pub balance: i64,
    pub confirmed: &'a HashSet<String>,
}

const DHAKA: i64 = 6 * 3600;

pub fn fact(name: &str, c: &Ctx) -> Option<Value> {
    let ev = c.ev;
    let raw = &ev.raw;
    let out = ev.is_out();
    let transfer = ev.ty == "TRANSFER";
    if let Some(p) = name.strip_prefix("event.") {
        return path(raw, p).cloned();
    }
    if let Some(f) = name.strip_prefix("f.") {
        return feature(f, c);
    }
    match name {
        "account.balance" if out => Some(json!(c.balance)),
        "txn.hour" if out => Some(json!((ev.ts + DHAKA).rem_euclid(86400) / 3600)),
        "txn.geo_is_home" if out => {
            let g = path(raw, "geo")?;
            Some(json!(Some(g) == path(raw, "customer.home_geo")))
        }
        "txn.amount_pct_of_monthly_avg" if out => {
            let avg = path(raw, "customer.avg_monthly_out")?.as_i64()?.max(1) as i128;
            Some(json!((ev.amount() as i128 * 100).div_euclid(avg) as i64))
        }
        "counterparty.is_new" if transfer => {
            Some(json!(path(raw, "counterparty.first_seen").is_none()))
        }
        "counterparty.first_seen_days" if transfer => {
            let d = parse_date(path(raw, "counterparty.first_seen")?.as_str()?)?;
            Some(json!((ev.ts + DHAKA).div_euclid(86400) - d))
        }
        "counterparty.confirmed_fraud" if transfer => {
            let cp = path(raw, "counterparty.account_id")?.as_str()?;
            Some(json!(c.confirmed.contains(cp)))
        }
        "counterparty.mins_since_beneficiary_add" if transfer => {
            let cp = path(raw, "counterparty.account_id")?;
            let cust = path(raw, "customer.id")?;
            let h = c.hist.iter().rev().find(|h| {
                h.ty == "BENEFICIARY_ADD"
                    && path(&h.raw, "customer.id") == Some(cust)
                    && path(&h.raw, "beneficiary.account_id") == Some(cp)
            })?;
            Some(json!((ev.ts - h.ts).div_euclid(60)))
        }
        _ => None,
    }
}

#[derive(Clone, Copy)]
enum Agg {
    Count,
    Sum,
    Max,
    Distinct(&'static str),
    Last(&'static str),
    Since,
}
#[derive(Clone, Copy)]
enum Filt {
    No,
    AmtGte(i64),
    AmtLte(i64),
    Success(bool),
    FirstSeenNull,
}
struct F {
    types: &'static [&'static str],
    key: &'static str,
    win: Option<i64>,
    inc: bool,
    filt: Filt,
    agg: Agg,
}

const OUT: &[&str] = &OUT_TYPES;
const CARD: &[&str] = &["CARD_TXN"];
const CASH: &[&str] = &["MFS_CASHOUT"];
const TR: &[&str] = &["TRANSFER"];
const LOGIN: &[&str] = &["LOGIN"];
const ACC: &str = "account_id";
const CUST: &str = "customer.id";
const CARDK: &str = "card_id";
const DEV: &str = "device_id";
const CP: &str = "counterparty.account_id";


fn spec(name: &str) -> Option<F> {
    use Agg::*;
    use Filt::*;
    let f = |types, key, win: Option<i64>, inc, filt, agg| F {
        types,
        key,
        win,
        inc,
        filt,
        agg,
    };
    let w = Some;
    Some(match name {
        "agents_90m" => f(CASH, ACC, w(90), true, No, Distinct("agent_id")),
        "bills_20m" => f(&["BILL_PAY"], ACC, w(20), false, No, Count),
        "card_30m" => f(CARD, CARDK, w(30), false, No, Count),
        "card_cnt_5m" => f(CARD, CARDK, w(5), false, No, Count),
        "card_count_10m" => f(CARD, CARDK, w(10), false, No, Count),
        "card_max_120m" => f(CARD, CARDK, w(120), true, No, Max),
        "card_max_30m" => f(CARD, CARDK, w(30), false, No, Max),
        "card_txn_15m" => f(CARD, CARDK, w(15), false, No, Count),
        "cash_count_60m" => f(CASH, CUST, w(60), false, No, Count),
        "cash_max_45m" => f(CASH, ACC, w(45), false, No, Max),
        "cashouts_10m" => f(CASH, ACC, w(10), false, No, Count),
        "cp_senders_30m" => f(TR, CP, w(30), true, No, Distinct("account_id")),
        "cust_amt_60m" => f(&["TRANSFER", "LOGIN"], CUST, w(60), false, No, Sum),
        "dev_big_60m" => f(
            &["TRANSFER", "MFS_CASHOUT"],
            DEV,
            w(60),
            false,
            AmtGte(10000),
            Count,
        ),
        "dev_fail_30m" => f(LOGIN, DEV, w(30), false, Success(false), Count),
        "dev_people_60m" => f(
            &["LOGIN", "TRANSFER"],
            DEV,
            w(60),
            false,
            No,
            Distinct("customer.id"),
        ),
        "devices_60m" => f(LOGIN, CUST, w(60), false, No, Distinct("device_id")),
        "failed_25m" | "failed_logins_20m" | "failed_logins_30m" | "failed_logins_45m"
        | "failed_logins_60m" => {
            let n: i64 = name
                .trim_end_matches('m')
                .rsplit('_')
                .next()?
                .parse()
                .ok()?;
            f(LOGIN, CUST, w(n), false, Success(false), Count)
        }
        "last_memo" => f(TR, ACC, None, false, No, Last("memo")),
        "last_out_memo" => f(&["TRANSFER", "MFS_CASHOUT"], ACC, None, false, No, Last("memo")),
        "last_reset_method" => f(&["PASSWORD_RESET"], CUST, None, false, No, Last("method")),
        "mins_since_device_change" => f(&["DEVICE_CHANGE"], CUST, None, false, No, Since),
        "mins_since_fail" => f(LOGIN, CUST, None, false, Success(false), Since),
        "mins_since_login" => f(LOGIN, CUST, None, false, Success(true), Since),
        "mins_since_out" => f(OUT, ACC, None, false, No, Since),
        "mins_since_reset" => f(&["PASSWORD_RESET"], CUST, None, false, No, Since),
        "mins_since_sim_swap" => f(&["SIM_SWAP"], CUST, None, false, No, Since),
        "new_device" => f(
            &["DEVICE_CHANGE"],
            CUST,
            None,
            false,
            No,
            Last("new_device_id"),
        ),
        "out_cnt_60m" | "out_count_10m" | "out_count_15m" | "out_count_20m"
        | "out_count_25m" | "out_count_30m" => {
            let n: i64 = name
                .trim_end_matches('m')
                .rsplit('_')
                .next()?
                .parse()
                .ok()?;
            f(OUT, ACC, w(n), false, No, Count)
        }
        "out_new_sum_90m" => f(TR, ACC, w(90), false, FirstSeenNull, Sum),
        "out_sum_30m_inc" => f(OUT, ACC, w(30), true, No, Sum),
        "out_sum_15m" | "out_sum_30m" | "out_sum_60m" | "out_sum_90m" => {
            let n: i64 = name
                .trim_end_matches('m')
                .rsplit('_')
                .next()?
                .parse()
                .ok()?;
            f(OUT, ACC, w(n), false, No, Sum)
        }
        "payers_60m" => f(TR, CP, w(60), false, No, Distinct("account_id")),
        "senders_15m" => f(TR, CP, w(15), true, No, Distinct("account_id")),
        "senders_to_cp_60m" => f(TR, CP, w(60), true, No, Distinct("account_id")),
        "small_card_10m" => f(CARD, CARDK, w(10), false, AmtLte(100), Count),
        "tr_max_60m" => f(TR, ACC, w(60), false, No, Max),
        _ => return None,
    })
}

/// Numbers a fact name stands for (its window digits, a built-in amount filter); None if the
/// name is not a keyword. event.* paths and unknown.* placeholders are accepted with no numbers.
pub fn fact_numbers(name: &str) -> Option<Vec<i128>> {
    if name.starts_with("event.") || name.starts_with("unknown.") {
        return Some(vec![]);
    }
    let mut nums: Vec<i128> = name.split(|c: char| !c.is_ascii_digit()).filter_map(|d| d.parse().ok()).collect();
    if let Some(f) = name.strip_prefix("f.") {
        match spec(f)?.filt {
            Filt::AmtGte(n) | Filt::AmtLte(n) => nums.push(n as i128),
            _ => {}
        }
        return Some(nums);
    }
    const BUILTIN: [&str; 8] = [
        "account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
        "counterparty.is_new", "counterparty.first_seen_days", "counterparty.confirmed_fraud",
        "counterparty.mins_since_beneficiary_add",
    ];
    BUILTIN.contains(&name).then_some(nums)
}

fn filt_ok(f: Filt, raw: &Value) -> bool {
    let amt = || path(raw, "amount").and_then(Value::as_i64);
    match f {
        Filt::No => true,
        Filt::AmtGte(n) => amt().is_some_and(|a| a >= n),
        Filt::AmtLte(n) => amt().is_some_and(|a| a <= n),
        Filt::Success(b) => path(raw, "success") == Some(&Value::Bool(b)),
        Filt::FirstSeenNull => path(raw, "counterparty.first_seen").is_none(),
    }
}

fn feature(name: &str, c: &Ctx) -> Option<Value> {
    let s = spec(name)?; // not in the table => missing
    let key = path(&c.ev.raw, s.key)?; // current event has no key value => missing
    let t = c.ev.ts;
    let qual =
        |ty: &str, raw: &Value| s.types.contains(&ty) && path(raw, s.key) == Some(key) && filt_ok(s.filt, raw);
    match s.agg {
        Agg::Last(field) => {
            let h = c.hist.iter().rev().find(|h| qual(&h.ty, &h.raw))?;
            path(&h.raw, field).cloned()
        }
        Agg::Since => {
            let h = c.hist.iter().rev().find(|h| qual(&h.ty, &h.raw))?;
            Some(json!((t - h.ts).div_euclid(60)))
        }
        _ => {
            let lo = t - s.win.unwrap_or(0) * 60;
            let mut rows: Vec<&Value> = c
                .hist
                .iter()
                .filter(|h| h.ts >= lo && h.ts <= t && qual(&h.ty, &h.raw))
                .map(|h| &h.raw)
                .collect();
            if s.inc && qual(&c.ev.ty, &c.ev.raw) {
                rows.push(&c.ev.raw);
            }
            let amts = rows
                .iter()
                .filter_map(|r| path(r, "amount").and_then(Value::as_i64));
            match s.agg {
                Agg::Count => Some(json!(rows.len())),
                Agg::Sum => Some(json!(amts.sum::<i64>())),
                Agg::Max => amts.max().map(|m| json!(m)),
                Agg::Distinct(p) => {
                    let mut seen: Vec<&Value> = vec![];
                    for v in rows.iter().filter_map(|r| path(r, p)) {
                        if !seen.contains(&v) {
                            seen.push(v);
                        }
                    }
                    Some(json!(seen.len()))
                }
                _ => None,
            }
        }
    }
}

// ---------- operators ----------

fn int(v: &Value) -> Option<i128> {
    match v {
        Value::Number(n) => n
            .as_i64()
            .map(i128::from)
            .or_else(|| n.as_u64().map(i128::from)),
        _ => None,
    }
}

/// Same JSON type and equal. Numbers compare by value.
fn same(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Number(_), Value::Number(_)) => match (int(a), int(b)) {
            (Some(x), Some(y)) => x == y,
            _ => a.as_f64() == b.as_f64(),
        },
        (Value::String(x), Value::String(y)) => x == y,
        (Value::Bool(x), Value::Bool(y)) => x == y,
        _ => false,
    }
}
fn same_type(a: &Value, b: &Value) -> bool {
    matches!(
        (a, b),
        (Value::Number(_), Value::Number(_))
            | (Value::String(_), Value::String(_))
            | (Value::Bool(_), Value::Bool(_))
    )
}

fn norm(s: &str) -> String {
    s.nfc().collect::<String>().to_lowercase()
}

pub fn leaf(op: &str, fact: Option<&Value>, value: &Value) -> bool {
    let fact = fact.filter(|f| !f.is_null());
    if op == "is_missing" {
        return fact.is_none();
    }
    let Some(f) = fact else { return false };
    match op {
        "eq" => same_type(f, value) && same(f, value),
        "neq" => same_type(f, value) && !same(f, value),
        "gt" | "gte" | "lt" | "lte" => {
            let (Some(a), Some(b)) = (int(f), int(value)) else {
                return false;
            };
            match op {
                "gt" => a > b,
                "gte" => a >= b,
                "lt" => a < b,
                _ => a <= b,
            }
        }
        "in" | "not_in" => {
            let Some(arr) = value.as_array() else { return false };
            let hit = arr.iter().any(|e| same(f, e));
            if op == "in" {
                hit
            } else {
                !hit
            }
        }
        "contains_any" => {
            let (Some(s), Some(arr)) = (f.as_str(), value.as_array()) else {
                return false;
            };
            let s = norm(s);
            arr.iter()
                .filter_map(Value::as_str)
                .any(|e| s.contains(&norm(e)))
        }
        _ => false,
    }
}

pub fn eval(c: &Value, facts: &HashMap<String, Option<Value>>) -> bool {
    if let Some(a) = c.get("all") {
        return a
            .as_array()
            .is_some_and(|a| a.iter().all(|x| eval(x, facts)));
    }
    if let Some(a) = c.get("any") {
        return a
            .as_array()
            .is_some_and(|a| a.iter().any(|x| eval(x, facts)));
    }
    if let Some(n) = c.get("not") {
        return !eval(n, facts);
    }
    let name = c.get("fact").and_then(Value::as_str).unwrap_or("");
    let op = c.get("op").and_then(Value::as_str).unwrap_or("");
    let null = Value::Null;
    let v = c.get("value").unwrap_or(&null);
    leaf(op, facts.get(name).and_then(Option::as_ref), v)
}

pub fn fact_names(c: &Value, out: &mut Vec<String>) {
    match c {
        Value::Object(o) => {
            if let Some(f) = o.get("fact").and_then(Value::as_str) {
                if !out.iter().any(|x| x == f) {
                    out.push(f.to_string());
                }
            }
            for (k, v) in o {
                if k != "value" {
                    fact_names(v, out);
                }
            }
        }
        Value::Array(a) => a.iter().for_each(|x| fact_names(x, out)),
        _ => {}
    }
}

pub struct Outcome {
    pub decision: String,
    pub reasons: Vec<String>,
    pub matched: Vec<String>,
    pub freeze: bool,
    pub facts: Map<String, Value>,
}

fn severity(d: &str) -> u8 {
    match d {
        "DECLINE" => 2,
        "HOLD" => 1,
        _ => 0,
    }
}

pub fn run(rs: &Ruleset, ctx: &Ctx) -> Outcome {
    let live: Vec<(&Rule, &Compiled)> = rs
        .rules
        .iter()
        .filter(|r| r.enabled)
        .filter_map(|r| r.c.as_ref().map(|c| (r, c)))
        .collect();
    let mut names = vec![];
    for (_, c) in &live {
        fact_names(&c.when, &mut names);
    }
    let values: HashMap<String, Option<Value>> =
        names.iter().map(|n| (n.clone(), fact(n, ctx))).collect();
    let mut matched: Vec<(&Rule, &Compiled)> = vec![];
    for (r, c) in &live {
        if eval(&c.when, &values) {
            matched.push((r, c));
            if c.stop {
                break;
            }
        }
    }
    let mut facts = Map::new();
    for n in &names {
        if !n.starts_with("event.") {
            facts.insert(n.clone(), values[n].clone().unwrap_or(Value::Null));
        }
    }
    if matched.is_empty() {
        return Outcome {
            decision: rs.default_decision.clone(),
            reasons: vec![rs.default_reason.clone()],
            matched: vec![],
            freeze: false,
            facts,
        };
    }
    let decision = matched
        .iter()
        .map(|(_, c)| c.decision.as_str())
        .max_by_key(|d| severity(d))
        .unwrap_or("APPROVE")
        .to_string();
    let mut reasons: Vec<String> = vec![];
    for (_, c) in &matched {
        if c.reason != "NONE" && !reasons.contains(&c.reason) {
            reasons.push(c.reason.clone());
        }
    }
    if reasons.is_empty() {
        reasons.push("NONE".into());
    }
    Outcome {
        freeze: matched
            .iter()
            .any(|(_, c)| c.decision == "DECLINE" && c.freeze),
        decision,
        reasons,
        matched: matched.iter().map(|(r, _)| r.id.clone()).collect(),
        facts,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ops() {
        let s = json!("Invest Bonus");
        assert!(leaf("contains_any", Some(&s), &json!(["bonus"])));
        assert!(!leaf("contains_any", Some(&s), &json!([])));
        assert!(leaf("contains_any", Some(&s), &json!([""])));
        assert!(!leaf("neq", None, &json!(5)));
        assert!(!leaf("not_in", None, &json!(["a"])));
        assert!(leaf("not_in", Some(&json!("b")), &json!([])));
        assert!(!leaf("eq", Some(&json!(true)), &json!(1)));
        assert!(!leaf("gt", Some(&json!(true)), &json!(0)));
        assert!(leaf("gte", Some(&json!(50000)), &json!(50000)));
        assert!(leaf("is_missing", Some(&Value::Null), &Value::Null));
        assert!(!leaf("in", Some(&json!(1)), &json!(["1"])));
        assert!(eval(&json!({"all": []}), &HashMap::new()));
        assert!(!eval(&json!({"any": []}), &HashMap::new()));
        assert!(eval(
            &json!({"not": {"fact": "x", "op": "neq", "value": 1}}),
            &HashMap::new()
        ));
    }
}
