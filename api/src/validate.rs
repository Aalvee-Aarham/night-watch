//! Request validation (Problem Statement §7, §8.4). Returns the error code; status is always 400.
use serde_json::{Map, Value};

pub const OUT_TYPES: [&str; 4] = ["TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"];
pub const IN_TYPES: [&str; 2] = ["SALARY_CREDIT", "REMITTANCE_IN"];
const TYPES: [&str; 15] = [
    "ANALYST_VERDICT",
    "BENEFICIARY_ADD",
    "BILL_PAY",
    "CARD_TXN",
    "DEVICE_CHANGE",
    "LOGIN",
    "MFS_CASHOUT",
    "PASSWORD_RESET",
    "REMITTANCE_IN",
    "RULES_UPDATE",
    "SALARY_CREDIT",
    "SESSION_END",
    "SESSION_START",
    "SIM_SWAP",
    "TRANSFER",
];

pub type Code = &'static str;
const MISSING: Code = "MISSING_FIELD";
const INVALID: Code = "INVALID_FIELD";

pub struct Ev {
    pub session: String,
    pub seq: u64,
    pub ty: String,
    pub ts: i64,
    pub raw: Value,
}

impl Ev {
    pub fn is_out(&self) -> bool {
        OUT_TYPES.contains(&self.ty.as_str())
    }
    pub fn is_in(&self) -> bool {
        IN_TYPES.contains(&self.ty.as_str())
    }
    pub fn s(&self, k: &str) -> &str {
        self.raw.get(k).and_then(Value::as_str).unwrap_or("")
    }
    pub fn amount(&self) -> i64 {
        self.raw.get("amount").and_then(Value::as_i64).unwrap_or(0)
    }
}

fn get<'a>(o: &'a Map<String, Value>, k: &str) -> Result<&'a Value, Code> {
    match o.get(k) {
        None | Some(Value::Null) => Err(MISSING),
        Some(v) => Ok(v),
    }
}
fn str_<'a>(o: &'a Map<String, Value>, k: &str) -> Result<&'a str, Code> {
    get(o, k)?.as_str().ok_or(INVALID)
}
fn int(o: &Map<String, Value>, k: &str, min: i64) -> Result<i64, Code> {
    let v = get(o, k)?;
    let n = v.as_i64().ok_or(INVALID)?; // floats, bools, strings, > i64 => invalid
    if n < min {
        return Err(INVALID);
    }
    Ok(n)
}
fn bool_(o: &Map<String, Value>, k: &str) -> Result<bool, Code> {
    get(o, k)?.as_bool().ok_or(INVALID)
}
fn obj<'a>(o: &'a Map<String, Value>, k: &str) -> Result<&'a Map<String, Value>, Code> {
    get(o, k)?.as_object().ok_or(INVALID)
}
fn enum_(o: &Map<String, Value>, k: &str, allowed: &[&str]) -> Result<(), Code> {
    let s = str_(o, k)?;
    if allowed.contains(&s) {
        Ok(())
    } else {
        Err(INVALID)
    }
}
fn ts(o: &Map<String, Value>, k: &str) -> Result<i64, Code> {
    parse_ts(str_(o, k)?).ok_or(INVALID)
}

/// Days since 1970-01-01 for a proleptic Gregorian date (Howard Hinnant's algorithm).
pub fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let mp = (m + 9) % 12;
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}

fn num(s: &str) -> Option<i64> {
    if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok()
}

/// "YYYY-MM-DD" -> days since epoch.
pub fn parse_date(s: &str) -> Option<i64> {
    let b = s.as_bytes();
    if b.len() != 10 || b[4] != b'-' || b[7] != b'-' {
        return None;
    }
    let (y, m, d) = (num(&s[0..4])?, num(&s[5..7])?, num(&s[8..10])?);
    let leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
    let dim = [
        31,
        if leap { 29 } else { 28 },
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ];
    if !(1..=12).contains(&m) || d < 1 || d > dim[(m - 1) as usize] {
        return None;
    }
    Some(days_from_civil(y, m, d))
}

/// "YYYY-MM-DDTHH:MM:SS(+HH:MM|Z)" -> unix seconds.
pub fn parse_ts(s: &str) -> Option<i64> {
    if s.len() < 20 || !s.is_char_boundary(10) || !s.is_char_boundary(19) {
        return None;
    }
    let days = parse_date(&s[0..10])?;
    let b = s.as_bytes();
    if b[10] != b'T' || b[13] != b':' || b[16] != b':' {
        return None;
    }
    let (h, mi, se) = (num(&s[11..13])?, num(&s[14..16])?, num(&s[17..19])?);
    if h > 23 || mi > 59 || se > 59 {
        return None;
    }
    let tz = &s[19..];
    let off = if tz == "Z" {
        0
    } else {
        let t = tz.as_bytes();
        if t.len() != 6 || !(t[0] == b'+' || t[0] == b'-') || t[3] != b':' {
            return None;
        }
        let (oh, om) = (num(&tz[1..3])?, num(&tz[4..6])?);
        if oh > 23 || om > 59 {
            return None;
        }
        let o = oh * 3600 + om * 60;
        if t[0] == b'-' {
            -o
        } else {
            o
        }
    };
    Some(days * 86400 + h * 3600 + mi * 60 + se - off)
}

fn customer(o: &Map<String, Value>) -> Result<(), Code> {
    let c = obj(o, "customer")?;
    str_(c, "id")?;
    enum_(
        c,
        "segment",
        &[
            "STUDENT",
            "SALARIED",
            "BUSINESS",
            "ELDERLY",
            "EXPAT_FAMILY",
            "GENERAL",
        ],
    )?;
    enum_(c, "age_band", &["18-25", "26-35", "36-45", "46-59", "60+"])?;
    int(c, "account_age_days", 0)?;
    int(c, "last_active_days", 0)?;
    int(c, "avg_monthly_out", 0)?;
    str_(c, "home_geo")?;
    Ok(())
}

fn memo(o: &Map<String, Value>) -> Result<(), Code> {
    match o.get("memo") {
        None | Some(Value::Null) | Some(Value::String(_)) => Ok(()),
        _ => Err(INVALID),
    }
}

pub fn validate(v: Value) -> Result<Ev, Code> {
    let o = v.as_object().ok_or("MALFORMED_JSON")?;
    let session = str_(o, "session_id")?.to_string();
    let seq = int(o, "seq", 1)? as u64;
    let ty = str_(o, "type")?.to_string();
    if !TYPES.contains(&ty.as_str()) {
        return Err("UNKNOWN_TYPE");
    }
    let t = ts(o, "ts")?;
    ts(o, "received_at")?;
    let money = OUT_TYPES.contains(&ty.as_str()) || IN_TYPES.contains(&ty.as_str());
    if !matches!(
        ty.as_str(),
        "ANALYST_VERDICT" | "RULES_UPDATE" | "SESSION_START" | "SESSION_END"
    ) {
        customer(o)?;
    }
    if money {
        str_(o, "account_id")?;
        int(o, "amount", 1)?;
    }
    match ty.as_str() {
        "ANALYST_VERDICT" => {
            int(o, "ref_seq", 1)?;
            enum_(o, "verdict", &["FRAUD", "LEGIT"])?;
        }
        "BENEFICIARY_ADD" => {
            let b = obj(o, "beneficiary")?;
            str_(b, "account_id")?;
            str_(b, "bank")?;
            str_(b, "name")?;
        }
        "BILL_PAY" => {
            str_(o, "biller_category")?;
        }
        "CARD_TXN" => {
            str_(o, "card_id")?;
            let m = obj(o, "merchant")?;
            str_(m, "id")?;
            str_(m, "category")?;
            str_(m, "country")?;
            enum_(o, "entry_mode", &["ONLINE", "POS"])?;
        }
        "DEVICE_CHANGE" => {
            str_(o, "old_device_id")?;
            str_(o, "new_device_id")?;
        }
        "LOGIN" => {
            str_(o, "device_id")?;
            str_(o, "geo")?;
            bool_(o, "success")?;
        }
        "MFS_CASHOUT" => {
            str_(o, "agent_id")?;
            str_(o, "geo")?;
            memo(o)?;
        }
        "PASSWORD_RESET" => {
            str_(o, "device_id")?;
            str_(o, "method")?;
        }
        "REMITTANCE_IN" => {
            str_(o, "source_country")?;
        }
        "SALARY_CREDIT" => {
            str_(o, "source")?;
        }
        "RULES_UPDATE" => {
            obj(o, "rules")?;
        }
        "SESSION_START" => {
            let c = obj(o, "config")?;
            ts(c, "night_start")?;
            ts(c, "night_end")?;
            int(c, "hold_capacity_per_hour", 0)?;
            int(c, "gap_timeout_ms", 0)?;
            let accts = get(c, "accounts")?.as_array().ok_or(INVALID)?;
            for a in accts {
                let a = a.as_object().ok_or(INVALID)?;
                str_(a, "account_id")?;
                str_(a, "customer_id")?;
                int(a, "balance", i64::MIN)?;
            }
            obj(c, "rules")?;
        }
        "TRANSFER" => {
            enum_(o, "rail", &["NPSB", "BEFTN", "RTGS", "INTERNAL"])?;
            str_(o, "device_id")?;
            str_(o, "geo")?;
            let cp = obj(o, "counterparty")?;
            str_(cp, "account_id")?;
            str_(cp, "bank")?;
            str_(cp, "name")?;
            match cp.get("first_seen") {
                None => return Err(MISSING), // key required, null allowed
                Some(Value::Null) => {}
                Some(Value::String(s)) if parse_date(s).is_some() => {}
                _ => return Err(INVALID),
            }
            memo(o)?;
        }
        _ => {}
    }
    Ok(Ev {
        session,
        seq,
        ty,
        ts: t,
        raw: v,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn time() {
        assert_eq!(parse_ts("1970-01-01T06:00:00+06:00"), Some(0));
        assert_eq!(parse_ts("2026-12-10T23:20:00+06:00"), Some(1_796_923_200));
        assert!(parse_ts("2026-02-30T00:00:00+06:00").is_none());
        assert!(parse_ts("yesterday").is_none());
        assert_eq!(parse_date("2026-12-10"), Some(20797));
    }
}
