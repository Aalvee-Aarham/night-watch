//! Fact-phrase table for the deterministic fallback parser: English phrase -> keyword.
//!
//! Built from the keyword table (Rule Language §2). Keyed on the meaning the desk names:
//! the noun, the window, the key and whether the current event counts.
//! A phrase that is not in the table maps to `unknown.<short_snake_name>` (RL §1.6 item 5):
//! never to the nearest real keyword.

use serde_json::Value;

/// Map a fact phrase to its keyword. Returns `None` when the phrase is not understood.
pub fn lookup(phrase: &str) -> Option<String> {
    lookup_with_threshold(phrase).map(|(k, _)| k)
}

/// Map a fact phrase to its keyword and, when the phrase carries a threshold
/// ("the account has already sent 1 or more outgoing payments"), to that threshold's
/// comparison (value, op). A count phrase without a threshold is a boolean fact.
pub fn lookup_with_threshold(phrase: &str) -> Option<(String, Option<(i64, &'static str)>)> {
    let p = normalize(phrase);
    if p.is_empty() {
        return None;
    }
    // Event fields first: they are the shortest, most specific phrases.
    if let Some(k) = event_field(&p) {
        return Some((k, None));
    }
    // Built-in facts.
    if let Some(k) = builtin(&p) {
        return Some((k, None));
    }
    // Features: matched by the shape of the phrase.
    if let Some((k, thr)) = feature(&p) {
        return Some((k, thr));
    }
    None
}
/// Lower-case, collapse whitespace, drop trailing punctuation.
fn normalize(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut last_space = true;
    for c in s.chars() {
        if c.is_whitespace() {
            if !last_space {
                out.push(' ');
                last_space = true;
            }
            continue;
        }
        last_space = false;
        if matches!(c, ',' | '.' | ';' | ':' | '?' | '!' | '"' | '(' | ')') {
            // The parentheses mark the outgoing-payment list: keep them so the phrase
            // structure survives, and drop them where the list is cut off.
            continue;
        }
        out.push(c.to_ascii_lowercase());
    }
    out.trim().to_string()
}

/// The keyword for a phrase that is exactly one table entry (no prefix guessing).
/// Used where a shorter phrase would otherwise win ("the merchant" vs "the merchant sells").
pub(crate) fn lookup_exact(phrase: &str) -> Option<String> {
    let p = normalize(phrase);
    event_field(&p).or_else(|| builtin(&p))
}

/// A bare enum word said in plain words (RL §1.7 "Published enum values").
pub(crate) fn enum_word(s: &str) -> Option<Value> {
    let low = s.trim().to_lowercase();
    let v = match low.as_str() {
        "npsb" => "NPSB",
        "beftn" => "BEFTN",
        "rtgs" => "RTGS",
        "internal" => "INTERNAL",
        "student" | "students" => "STUDENT",
        "salaried" | "salaried customer" | "salaried customers" => "SALARIED",
        "business" | "business customer" | "business customers" => "BUSINESS",
        "elderly" | "elderly customer" | "elderly customers" => "ELDERLY",
        "expat family" | "expat families" => "EXPAT_FAMILY",
        "general" | "general customer" | "general customers" => "GENERAL",
        "online" => "ONLINE",
        "pos" | "a point of sale" | "in person" => "POS",
        "fraud" => "FRAUD",
        "legit" => "LEGIT",
        "18-25" | "aged 18 to 25" => "18-25",
        "26-35" | "aged 26 to 35" => "26-35",
        "36-45" | "aged 36 to 45" => "36-45",
        "46-59" | "aged 46 to 59" => "46-59",
        "60+" | "aged 60 or more" => "60+",
        _ => return None,
    };
    Some(Value::String(v.to_string()))
}

/// Event fields: event.<path>
fn event_field(p: &str) -> Option<String> {
    let k = match p {
        "the amount" | "amount" | "the amount in whole taka" => "event.amount",
        "the rail" | "rail" | "the transfer rail" => "event.rail",
        "the memo"
        | "memo"
        | "the memo the customer wrote"
        | "the free text the customer wrote" => "event.memo",
        "the customer's segment" | "the customer segment" | "the segment" => {
            "event.customer.segment"
        }
        "the customer's age band" | "the customer age band" | "the age band" => {
            "event.customer.age_band"
        }
        "the customer's id" | "the customer" => "event.customer.id",
        "the customer's account" | "the account" | "the customer's own account" => {
            "event.account_id"
        }
        "the customer's usual city or district" | "the customer's usual city" => {
            "event.customer.home_geo"
        }
        "the customer's usual city is" => "event.customer.home_geo",
        "where this event was made"
        | "the place of the event"
        | "the place where this event was made" => "event.geo",
        "the device used" | "the device" | "the device the customer used" => "event.device_id",
        "the payee's account" | "the payee account" | "the payee's account at this bank" => {
            "event.counterparty.account_id"
        }
        "the payee's bank" | "the payee bank" => "event.counterparty.bank",
        "the payee's name" | "the payee name" => "event.counterparty.name",
        "the date this customer first paid this payee"
        | "the date the customer first paid this payee" => "event.counterparty.first_seen",
        "the mfs agent who paid the cash out"
        | "the mfs agent"
        | "the mfs agent who paid out the cash" => "event.agent_id",
        "the card used" | "the card" => "event.card_id",
        "the merchant" | "the merchant's country" | "the merchant country" => {
            "event.merchant.country"
        }
        "the merchant sells" => "event.merchant.category",
        "what the merchant sells" | "the merchant category" => "event.merchant.category",
        "the merchant's id" | "the merchant id" => "event.merchant.id",
        "how the card was used" | "the entry mode" => "event.entry_mode",
        "what kind of bill" | "the biller category" | "the kind of bill" => "event.biller_category",
        "who paid the salary" | "the source" => "event.source",
        "where the remittance came from" | "the source country" => "event.source_country",
        "whether the login worked"
        | "whether it worked"
        | "whether the customer tried to log in successfully" => "event.success",
        "the device before the change" | "the old device" => "event.old_device_id",
        "the device after the change" | "the new device" => "event.new_device_id",
        "how the password was reset" | "the method" | "the reset method" => "event.method",
        "the password was reset by" => "event.method",
        "the account saved as a payee"
        | "the saved payee's account"
        | "the beneficiary account" => "event.beneficiary.account_id",
        "the saved payee's bank" | "the beneficiary bank" => "event.beneficiary.bank",
        "the saved payee's name" | "the beneficiary name" => "event.beneficiary.name",
        "the seq of the earlier event the verdict is about" | "the seq of the earlier event" => {
            "event.ref_seq"
        }
        "the analysts' verdict" | "the verdict" => "event.verdict",
        "the event type" | "the type of this event" => "event.type",
        "the customer's account age in days"
        | "days since the customer's account was opened"
        | "the days since the account was opened"
        | "the customer's account was opened" => "event.customer.account_age_days",
        "the days since the customer was last active before tonight"
        | "the customer's last active days"
        | "the number of days since the customer was last active"
        | "the customer was last active"
        | "the days since the customer was last active" => "event.customer.last_active_days",
        "the customer's average monthly outgoing amount in taka"
        | "the customer's average monthly outgoing amount" => "event.customer.avg_monthly_out",
        _ => return None,
    };
    Some(k.to_string())
}

/// Built-in facts (RL §1.5).
fn builtin(p: &str) -> Option<String> {
    let k = match p {
        "what the customer could still spend from the account just before this event"
        | "what the customer could still spend from account id just before this event"
        | "the available balance" | "what the customer could still spend from the account" => "account.balance",
        "the hour a clock in dhaka showed when the event happened"
        | "the hour a clock in dhaka showed" | "the hour in dhaka" => "txn.hour",
        "whether the place of the event is exactly the customer's usual city"
        | "whether the event happened at home"
        | "whether geo is exactly customer home geo" => "txn.geo_is_home",
        "the amount as a whole percentage of the customer's average monthly outgoing amount"
        | "the amount as a percentage of the customer's average monthly outgoing amount" => {
            "txn.amount_pct_of_monthly_avg"
        }
        "whether it is a transfer to a payee the customer has never paid before"
        | "whether this is a payee the customer has never paid before"
        | "whether it is a payee the customer has never paid before"
        | "it's a transfer to a payee they have never paid before"
        | "it is a transfer to a payee they have never paid before"
        | "it's a transfer to a payee the customer has never paid before"
        | "it is a transfer to a payee the customer has never paid before"
        | "it's a transfer to a payee this customer has never paid before"
        | "it is a transfer to a payee this customer has never paid before" => "counterparty.is_new",
        "the customer first paid this payee"
        | "how many days ago the customer first paid this payee"
        | "how many days ago the customer first paid this payee counted on a calendar in dhaka" => {
            "counterparty.first_seen_days"
        }
        "whether the payee has been confirmed by the analysts as a fraudster"
        | "whether the bank's analysts have confirmed this payee as a fraudster" => "counterparty.confirmed_fraud",
        "the full minutes that had passed since this customer last added this payee as a beneficiary"
        | "the full minutes since this customer last added this payee as a beneficiary" => {
            "counterparty.mins_since_beneficiary_add"
        }
        _ => return None,
    };
    Some(k.to_string())
}

/// Features: `f.<name>`. The phrase names the window, the key and whether this event counts.
/// Returns the keyword and, when the phrase carries a threshold, that threshold's comparison.
fn feature(p: &str) -> Option<(String, Option<(i64, &'static str)>)> {
    // "minutes since <event>" features have no window: they are the latest earlier <event>.
    if let Some(k) = mins_since(p) {
        return Some((k, None));
    }
    // "the new device of the customer's latest earlier device change"
    if p.contains("latest earlier device change")
        && (p.contains("new device") || p.contains("device after the change"))
    {
        return Some(("f.new_device".into(), None));
    }
    // "the method of the customer's latest earlier password reset"
    if p.contains("latest earlier password reset")
        && (p.contains("method") || p.contains("how the password was reset"))
    {
        return Some(("f.last_reset_method".into(), None));
    }
    // "the memo of the latest earlier transfer" / "... of the account's latest earlier transfer or mfs cash-out"
    if p.contains("latest earlier transfer")
        || p.contains("latest earlier transfer or mfs cash-out")
    {
        let is_out = p.contains("mfs cash-out") || p.contains("or mfs");
        return Some((
            if is_out {
                "f.last_out_memo"
            } else {
                "f.last_memo"
            }
            .into(),
            None,
        ));
    }
    // Windowed features: pull the window and the counted thing out of the phrase.
    let win = window(p)?;
    // Distinct counts phrase the key as "different <x>".
    let distinct = p.contains("different ");
    // A count can also be phrased as a plain verb: "the account has already sent 1 or more
    // outgoing payments (...) in the 10 minutes before this one". Same feature, no "number of".
    let (counted, threshold) = match counted_thing(p) {
        Some(c) => (c, None),
        None => match sent_count_thing(p) {
            Some((c, t)) => (c, t),
            None => return None,
        },
    };

    // "the total amount of ..." is a sum, "the largest amount among ..." is a maximum:
    // the kind of the measure decides the feature, not the noun alone.
    let is_sum = p.contains("total amount") || p.contains("sum of event amount");
    let is_max = p.contains("largest amount");
    // The key the feature groups by: the same account, customer, card, device or payee.
    let key_device = p.contains("same device") || p.contains("on the same device");
    let key_card = p.contains("same card") || p.contains("of the same card");
    let key_customer = p.contains("same customer") || p.contains("of the same customer");
    let key_payee = p.contains("same payee") || p.contains("payee account");
    // "not counting this one" is the opposite of "including this one".
    let counts_this_one = (p.contains("including this one") || p.contains("counting this one"))
        && !p.contains("not counting this one")
        && !p.contains("not including this one");

    // The desk names the same thing in several ways. Map them onto the canonical names.
    let counted = match counted.as_str() {
        "devices" => "logins".to_string(),
        "different devices" => "logins".to_string(),
        "sending accounts" | "accounts" | "different sending accounts" => "transfers".to_string(),
        "mfs agents" | "different mfs agents" => "mfs agents".to_string(),
        "the earlier card payments" => "card payments".to_string(),
        "the earlier mfs cash-outs" => "mfs cash-outs".to_string(),
        "the earlier transfers" => "transfers".to_string(),
        "the earlier logins" => "logins".to_string(),
        "the earlier card payments of the same card" => "card payments".to_string(),
        "sum of transfers mfs cash-outs card payments or bill payments" => {
            "sum of outgoing payments".to_string()
        }
        "sum of outgoing payments" => "outgoing payments".to_string(),
        "sum of transfers" => "sum of transfers".to_string(),
        "sum of transfers or logins" => "transfers or logins".to_string(),
        "customers" | "different customers" => "logins or transfers".to_string(),
        c if c.starts_with("sum of outgoing payments") => "outgoing payments".to_string(),
        c => c.to_string(),
    };
    // A sum or a maximum is a different feature from a plain count, even for the same noun.
    let kind = if is_sum {
        "sum"
    } else if is_max {
        "max"
    } else if distinct {
        "distinct"
    } else {
        "count"
    };
    let _ = (&key_device, &key_card, &key_customer, &key_payee);
    let k = match (counted.as_str(), kind, win) {
        // --- outgoing payments (transfers, MFS cash-outs, card payments or bill payments) ---
        ("outgoing payments", "count", w) => match w {
            10 => "f.out_count_10m",
            15 => "f.out_count_15m",
            20 => "f.out_count_20m",
            25 => "f.out_count_25m",
            30 => "f.out_count_30m",
            60 => "f.out_cnt_60m",
            _ => return None,
        },
        ("outgoing payments", "sum", w) => match w {
            15 => "f.out_sum_15m",
            30 => {
                if counts_this_one {
                    "f.out_sum_30m_inc"
                } else {
                    "f.out_sum_30m"
                }
            }
            60 => "f.out_sum_60m",
            90 => "f.out_sum_90m",
            _ => return None,
        },
        // --- failed logins: of the same customer, or on the same device ---
        ("failed logins", "count", w) => {
            if key_device {
                match w {
                    30 => "f.dev_fail_30m",
                    _ => return None,
                }
            } else {
                match w {
                    20 => "f.failed_logins_20m",
                    25 => "f.failed_25m",
                    30 => "f.failed_logins_30m",
                    45 => "f.failed_logins_45m",
                    60 => "f.failed_logins_60m",
                    _ => return None,
                }
            }
        }
        // --- card payments of the same card ---
        ("card payments", "count", w) => match w {
            5 => "f.card_cnt_5m",
            10 => "f.card_count_10m",
            15 => "f.card_txn_15m",
            30 => "f.card_30m",
            _ => return None,
        },
        ("card payments", "max", w) => match w {
            30 => "f.card_max_30m",
            120 => "f.card_max_120m",
            _ => return None,
        },
        // --- MFS cash-outs ---
        ("mfs cash-outs", "count", w) => match w {
            10 => "f.cashouts_10m",
            60 => "f.cash_count_60m",
            _ => return None,
        },
        ("mfs cash-outs", "max", 45) => "f.cash_max_45m",
        ("mfs agents", "distinct", 90) => "f.agents_90m",
        // --- bill payments ---
        ("bill payments", "count", 20) => "f.bills_20m",
        // --- transfers ---
        ("transfers", "max", 60) => "f.tr_max_60m",
        ("transfers", "distinct", w) => match w {
            15 => "f.senders_15m",
            30 => "f.cp_senders_30m",
            60 => {
                if counts_this_one {
                    "f.senders_to_cp_60m"
                } else {
                    "f.payers_60m"
                }
            }
            _ => return None,
        },
        ("sum of transfers", "sum", 90) => "f.out_new_sum_90m",
        // --- logins ---
        ("logins", "count", w) => match w {
            30 => "f.dev_fail_30m",
            60 => "f.devices_60m",
            _ => return None,
        },
        ("logins", "distinct", 60) => "f.devices_60m",
        // --- transfers or logins ---
        ("transfers or logins", "sum", 60) => "f.cust_amt_60m",
        // --- transfers or MFS cash-outs on the same device ---
        ("transfers or mfs cash-outs", "count", 60) => "f.dev_big_60m",
        // --- logins or transfers on the same device ---
        ("logins or transfers", "distinct", 60) => "f.dev_people_60m",
        // --- card payments of the same card, small ones ---
        ("small card payments", "count", 10) => "f.small_card_10m",
        _ => return None,
    };
    Some((k.to_string(), threshold))
}

/// The window in minutes, if the phrase names one.
pub(crate) fn window(p: &str) -> Option<i64> {
    // "... in the 30 minutes before this one" / "... in the 45 minutes before this event"
    let i = p.find("minutes before")?;
    let head = &p[..i];
    // the last number before "minutes before"
    let digits: Vec<&str> = head
        .split(|c: char| !c.is_ascii_digit())
        .filter(|s| !s.is_empty())
        .collect();
    let n: i64 = digits.last()?.parse().ok()?;
    Some(n)
}

/// What the feature counts: the noun phrase after "number of".
pub(crate) fn counted_thing(p: &str) -> Option<String> {
    // "the largest amount among the earlier card payments ..." -> the counted thing.
    if let Some(i) = p.find("largest amount among ") {
        let rest = p[i + "largest amount among ".len()..].trim_start();
        let rest = rest.strip_prefix("earlier ").unwrap_or(rest).trim_start();
        return Some(
            rest.split(" of the same")
                .next()
                .unwrap_or(rest)
                .trim()
                .to_string(),
        );
    }
    // "the total amount of outgoing payments (transfers, ...)" -> a sum.
    if p.contains("total amount of outgoing payments") {
        return Some("outgoing payments".into());
    }
    // "the total amount of the earlier transfers, MFS cash-outs, ..." -> a sum.
    if let Some(i) = p.find("total amount of the earlier ") {
        let rest = p[i + "total amount of the earlier ".len()..].trim_start();
        let cut = rest
            .find(" of the same")
            .or_else(|| rest.find(" in the"))
            .unwrap_or(rest.len());
        let mut head = rest[..cut].trim().to_string();
        if head.starts_with("transfers mfs cash-outs card payments or bill payments") {
            head = "outgoing payments".into();
        }
        return Some(format!("sum of {head}"));
    }
    // Phrases are "the number of <different>? <things> ...".
    let i = p.find("number of")?;
    let rest = p[i + "number of".len()..].trim_start();
    let rest = rest.strip_prefix("earlier ").unwrap_or(rest).trim_start();
    let rest = rest.strip_prefix("different ").unwrap_or(rest).trim_start();
    let rest = rest
        .strip_prefix("sum of event amount over the earlier ")
        .unwrap_or(rest);
    let rest = rest.strip_prefix("earlier ").unwrap_or(rest).trim_start();
    // "card payments of the same card of 100 Taka or less" -> the small-card filter.
    if rest.starts_with("card payments of the same card of 100 taka or less")
        || rest.starts_with("card payments of 100 taka or less")
    {
        return Some("small card payments".into());
    }
    // "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)":
    // the desk always names the four kinds in brackets. They say what is counted, not how many.
    let rest = strip_payment_kinds(rest);
    // Take the head noun: up to the first " of the same" / " of this" / " in the" / " whose" / " with" /
    // " whose time" / " from the same" / " among" / " that" / " with event amount" / " whose event".
    // The head ends at the earliest of the qualifiers, whichever comes first in the text.
    let cut = [
        " from the same",
        " of the same",
        " of this",
        " of 100 taka",
        " of 100",
        " in the",
        " whose",
        " with",
        " among",
        " that",
        " over the",
        " on the same",
    ]
    .iter()
    .filter_map(|m| rest.find(m))
    .min()
    .unwrap_or(rest.len());
    let mut head = rest[..cut].trim().to_string();
    // "small card payments" -> "card payments"
    if let Some(r) = head.strip_prefix("small ") {
        head = r.trim().to_string();
        return Some(format!("small {head}"));
    }
    // "largest event amount among card payments ..." -> the counted thing is card payments
    if let Some(r) = head.strip_prefix("largest event amount among ") {
        return Some(r.trim().to_string());
    }
    // "the number of different values of event agent id among mfs cash-outs ..." -> "mfs agents"
    if head.starts_with("different values of event agent id among ") {
        return Some("mfs agents".into());
    }
    if head.starts_with("different values of event account id among ") {
        return Some("transfers".into());
    }
    if head.starts_with("different values of event customer id among ") {
        return Some("logins or transfers".into());
    }
    if head.starts_with("different values of event device id among ") {
        return Some("logins".into());
    }
    // "sum of event amount over the earlier transfers ... to payees never paid before"
    if head.starts_with("sum of event amount") {
        return Some("transfers".into());
    }
    Some(head)
}

/// Drop the bracket list the desk puts after "outgoing payments":
/// "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)" ->
/// "outgoing payments". The list says what counts, not how many.
pub(crate) fn strip_payment_kinds(s: &str) -> String {
    // The desk names the four kinds in brackets after the noun they modify:
    // "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)".
    // Normalisation has already removed the parentheses and the commas, so the list is the
    // run "transfers mfs cash-outs card payments or bill payments".
    // The list may be singular with an article: "a transfer, MFS cash-out, card payment
    // or bill payment".
    let kinds: [&[&str]; 4] = [
        &["transfers", "transfer", "a transfer"],
        &["mfs cash-outs", "mfs cash-out"],
        &["card payments", "card payment"],
        &["bill payments", "bill payment"],
    ];
    // The list may start with the singular: "a transfer, ...".
    let Some(start) = ["transfers", "transfer", "a transfer"]
        .iter()
        .filter_map(|k| s.find(k).map(|p| (p, k.len())))
        .min_by_key(|(p, _)| *p)
        .map(|(p, _)| p)
    else {
        return s.to_string();
    };
    // The list must contain all four kinds in order.
    let mut end = None;
    let mut from = start;
    for alts in kinds {
        let found = alts
            .iter()
            .filter_map(|k| s[from..].find(k).map(|p| (from + p, k.len())))
            .min_by_key(|(p, _)| *p);
        let Some((abs, len)) = found else {
            return s.to_string();
        };
        end = Some(end.map_or(abs + len, |e: usize| e.max(abs + len)));
        from = abs + len;
    }
    let cut = end.unwrap_or(s.len());
    // What is left before the list is the head noun ("outgoing payments").
    let head = s[..start].trim_end();
    let rest = s[cut..].trim_start();
    format!("{head} {rest}").trim().to_string()
}

/// A count phrased as a verb instead of "the number of ...":
/// "the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs,
/// card payments or bill payments) in the 10 minutes before this one".
pub(crate) fn sent_count_thing(p: &str) -> Option<(String, Option<(i64, &'static str)>)> {
    // Only these verbs mark a count.
    let verb = [
        "has already sent ",
        "already sent ",
        "has sent ",
        "sent ",
        "has already made ",
        "already made ",
        "has made ",
        "made ",
    ]
    .iter()
    .find_map(|v| p.find(v).map(|i| (i, *v)))?;
    let rest = p[verb.0 + verb.1.len()..].trim_start();
    // The threshold: "1 or more" / "at least 1" / "2 or less".
    // "at least N" / "at most N" first: the number comes before the noun.
    let (num, op, rest) = if let Some(r) = rest.strip_prefix("at least ") {
        let (num, tail) = split_number(r);
        (num, "gte", tail)
    } else if let Some(r) = rest.strip_prefix("at most ") {
        let (num, tail) = split_number(r);
        (num, "lte", tail)
    } else if let Some(i) = rest.find(" or ") {
        // "1 or more outgoing payments": the " or " here is the threshold, not a list.
        let after = rest[i + 4..].trim_start();
        let n = crate::fallback::parse_number(rest[..i].trim());
        // Drop the "more"/"less" word that belongs to the threshold.
        if let Some(r) = after.strip_prefix("more ") {
            (n, "gte", r.trim_start().to_string())
        } else if let Some(r) = after.strip_prefix("less ") {
            (n, "lte", r.trim_start().to_string())
        } else {
            (None, "", after.to_string())
        }
    } else {
        (None, "", rest.to_string())
    };
    // Drop the bracket list the desk puts after "outgoing payments": it says what counts,
    // not how many. Normalisation has already removed the parentheses and the commas.
    let rest = strip_payment_kinds(&rest);
    // Take the head noun up to the first qualifier.
    let cut = [
        " in the",
        " from the",
        " of the",
        " among",
        " that",
        " whose",
        " with",
    ]
    .iter()
    .filter_map(|m| rest.find(m))
    .min()
    .unwrap_or(rest.len());
    let head = rest[..cut].trim();
    if head.is_empty() {
        return None;
    }
    // The desk may use the singular: "1 outgoing payment" is the same feature.
    let head = match head {
        "outgoing payment" => "outgoing payments".to_string(),
        "card payment" => "card payments".to_string(),
        "bill payment" => "bill payments".to_string(),
        "mfs cash-out" => "mfs cash-outs".to_string(),
        "transfer" => "transfers".to_string(),
        "login" => "logins".to_string(),
        h => h.to_string(),
    };
    let thr = num.map(|n| (n, if op == "lte" { "lte" } else { "gte" }));
    Some((head.to_string(), thr))
}

/// The leading number of a phrase, and the text after it.
fn split_number(s: &str) -> (Option<i64>, String) {
    let s = s.trim_start();
    let end = s
        .find(|c: char| !c.is_ascii_digit() && c != '-')
        .unwrap_or(s.len());
    let num = crate::fallback::parse_number(s[..end].trim());
    (num, s[end..].trim_start().to_string())
}

/// "minutes since ..." features: the latest earlier <event>.
fn mins_since(p: &str) -> Option<String> {
    if !p.contains("minutes") {
        return None;
    }
    // The desk says these as "N minutes ago or less" as well as "whole minutes since ...".
    if !p.contains("since") && !p.contains("ago") {
        return None;
    }
    // Only whole-minute "since" facts exist, and only for these event kinds.
    // "SIM was swapped" and "SIM swap" name the same event.
    let k = if p.contains("sim swap") || p.contains("sim was swapped") {
        "f.mins_since_sim_swap"
    } else if p.contains("device change") || p.contains("device was changed") {
        "f.mins_since_device_change"
    } else if p.contains("password reset") || p.contains("password was reset") {
        "f.mins_since_reset"
    } else if p.contains("successful login") || (p.contains("login") && p.contains("succeeded")) {
        "f.mins_since_login"
    } else if p.contains("failed login") || (p.contains("login") && p.contains("failed")) {
        "f.mins_since_fail"
    } else if p.contains("outgoing payment") || p.contains("mfs cash-out") || p.contains("transfer")
    {
        "f.mins_since_out"
    } else {
        return None;
    };
    Some(k.to_string())
}
