//! Deterministic, LLM-free rule parser: English rule text -> compiled rule.
//!
//! The last-resort safety net for when every LLM lane fails (free quotas are shared and small,
//! and a skipped rule costs Facts, Rule engine, Taka and Ledger marks on every event it touches).
//! It only handles the shapes the desk is strict about (Rule Language §1.7) and returns `None`
//! whenever unsure: a wrong tree is worse than a skipped rule.
use crate::engine::Compiled;
use serde_json::{json, Value};

/// Parse one rule text. `None` means "not sure" — the caller keeps the rule skipped.
pub fn parse(text: &str) -> Option<Compiled> {
    let (outcome, cond_text) = split_outcome(text)?;
    let when = parse_condition(&cond_text)?;
    Some(Compiled {
        when,
        decision: outcome.decision,
        reason: outcome.reason,
        freeze: outcome.freeze,
        stop: outcome.stop,
    })
}

// ---------- outcome ----------

struct Outcome {
    decision: String,
    reason: String,
    freeze: bool,
    stop: bool,
}

/// The decision/reason/freeze/stop words are fixed (RL §1.7); only the order and the wording vary.
const DECISIONS: [(&str, &str); 3] = [
    ("approve it", "APPROVE"),
    ("hold it", "HOLD"),
    ("decline it", "DECLINE"),
];
const REASONS: [(&str, &str); 6] = [
    ("as an account takeover", "ACCOUNT_TAKEOVER"),
    ("as mule activity", "MULE_ACTIVITY"),
    ("as a social engineering scam", "SOCIAL_ENGINEERING_SCAM"),
    ("as card testing", "CARD_TESTING"),
    ("as a dormant reactivation", "DORMANT_REACTIVATION"),
    ("with no fraud reason", "NONE"),
];

/// Split the text into the outcome and the condition part.
///
/// The outcome is always said completely and exactly once, so we can cut the text at the
/// outcome's words. The condition may come before or after the outcome, so we look for the
/// decision word and cut around it, keeping the condition on whichever side it landed.
fn split_outcome(text: &str) -> Option<(Outcome, String)> {
    let low = lower(text);
    // Locate the decision word: it is said exactly once.
    let mut dec: Option<(usize, &str)> = None;
    for (phrase, name) in DECISIONS {
        let hits: Vec<usize> = low.match_indices(phrase).map(|(i, _)| i).collect();
        if hits.len() == 1 {
            if dec.is_some() {
                return None; // two decision words: ambiguous
            }
            dec = Some((hits[0], name));
        }
    }
    let (di, decision) = dec?;
    // "hold it for the analysts": the parenthesis belongs to the decision word.
    let decision_end = if decision == "HOLD" && low[di..].starts_with("hold it for the analysts") {
        di + "hold it for the analysts".len()
    } else {
        di + decision_word_len(decision)
    };

    // The reason is said exactly once too.
    let mut reason: Option<(usize, usize, &str)> = None;
    for (phrase, name) in REASONS {
        let hits: Vec<usize> = low.match_indices(phrase).map(|(i, _)| i).collect();
        if hits.len() == 1 {
            if reason.is_some() {
                return None;
            }
            reason = Some((hits[0], hits[0] + phrase.len(), name));
        }
    }
    let (ri, rend, reason) = reason?;

    // freeze: "freeze the account"
    let freeze = match low.matches("freeze the account").count() {
        0 => false,
        1 => true,
        _ => return None,
    };

    // stop: "don't check any further rules" -> true, "keep checking the rest" -> false
    let stop_true = low.matches("don't check any further rules").count()
        + low.matches("do not check any further rules").count();
    let stop_false = low.matches("keep checking the rest").count();
    // The outcome says the stop flag once, but the desk may repeat it in a closing remark
    // ("Once that matches, don't check any further rules."). More than one is still one flag.
    if stop_true == 0 && stop_false == 0 {
        return None; // stop is always said
    }
    if stop_true > 0 && stop_false > 0 {
        return None; // contradictory
    }
    let stop = stop_true > 0;
    let stop_phrase = if stop {
        "don't check any further rules"
    } else {
        "keep checking the rest"
    };

    // The outcome words may sit anywhere: the condition may come before or after the
    // outcome. The decision, the reason and the freeze are one run; the stop phrase may
    // stand apart from them ("Once that matches, don't check any further rules.").
    let mut marks: Vec<(usize, usize)> = vec![(di, decision_end)];
    marks.push((ri, rend));
    if freeze {
        let i = low.find("freeze the account")?;
        marks.push((i, i + "freeze the account".len()));
    }
    // The stop phrase of the outcome clause: the one nearest the decision word.
    let stop_at = low
        .find(stop_phrase)
        .filter(|i| *i >= di)
        .or_else(|| low.find(stop_phrase))?;
    marks.push((stop_at, stop_at + stop_phrase.len()));
    marks.sort();

    // The clause may be preceded by a connector ("then", "when", ", and", ";").
    let mut start = marks[0].0;
    while start > 0 {
        let before = text[..start].trim_end();
        let trimmed = before.trim_end_matches(|c: char| [',', ';', ' ', '\t'].contains(&c));
        if trimmed.len() >= start {
            break;
        }
        let word = trimmed
            .rsplit(|c: char| [' ', ',', ';'].contains(&c))
            .next()
            .unwrap_or("");
        if matches!(
            word,
            "then" | "and" | "when" | "once" | "that" | "matches" | "it"
        ) {
            start = trimmed.len();
            continue;
        }
        break;
    }

    // The outcome words are not always one contiguous run: the desk may put the stop
    // phrase at the end of the text ("Once that matches, don't check any further rules.")
    // while the decision sits at the front. Cut each outcome word where it stands.
    let mut all_marks = marks.clone();
    for p in [stop_phrase] {
        let mut from = 0;
        while let Some(off) = low[from..].find(p) {
            let i = from + off;
            all_marks.push((i, i + p.len()));
            from = i + p.len();
        }
    }
    all_marks.sort();
    all_marks.dedup();

    let mut cond = String::new();
    let mut last = 0;
    for (s, e) in all_marks {
        if s < last {
            continue; // overlapping: already cut
        }
        cond.push_str(&text[last..s]);
        last = e;
    }
    cond.push_str(&text[last..]);
    // "Once that matches" is the closing remark of the outcome, not part of the condition.
    for p in ["once that matches", "Once that matches"] {
        cond = cond.replace(p, " ");
    }
    let cond = clean_condition(&cond);
    if cond.is_empty() {
        return None;
    }
    Some((
        Outcome {
            decision: decision.to_string(),
            reason: reason.to_string(),
            freeze,
            stop,
        },
        cond,
    ))
}

fn decision_word_len(decision: &str) -> usize {
    match decision {
        "APPROVE" => "approve it".len(),
        "HOLD" => "hold it".len(),
        _ => "decline it".len(),
    }
}

/// Collapse the runs of separators a cut leaves behind: ",  , and" -> ", and",
/// "; and" -> ";". The text inside quotes is left alone.
fn collapse_separators(s: &str) -> Option<String> {
    let mut out = String::with_capacity(s.len());
    let mut in_quote = false;
    let mut prev_sep = false;
    let mut changed = false;
    for c in s.chars() {
        if c == '"' {
            in_quote = !in_quote;
            prev_sep = false;
            out.push(c);
            continue;
        }
        let is_sep = !in_quote && matches!(c, ',' | ';' | ':');
        if is_sep && prev_sep {
            changed = true;
            continue;
        }
        if is_sep {
            prev_sep = true;
        } else if !c.is_whitespace() {
            prev_sep = false;
        }
        out.push(c);
    }
    changed.then_some(out)
}

/// Trim the leftover connective words the desk uses around the condition.
///
/// Cutting the outcome words out of the text leaves the connectors that joined them:
/// "If X, decline it as Y, and don't check any further rules." leaves
/// "X,  , and". None of that is part of a condition, so it goes.
fn clean_condition(c: &str) -> String {
    let mut s = c.to_string();
    loop {
        let before = s.len();
        s = s.trim().to_string();
        // Collapse the runs of separators the cut leaves: ",  , and" -> ", and".
        while let Some(t) = collapse_separators(&s) {
            if t == s {
                break;
            }
            s = t;
        }
        // A leading connector: "If ", "When ", "and ", "then ", "once that matches, ".
        // The cut may leave ", and , " before them.
        s = s
            .trim_start_matches(|c: char| [',', ';', ' ', '\t'].contains(&c))
            .to_string();
        for p in [
            "if ",
            "when ",
            "whenever ",
            "in case ",
            "should ",
            "once ",
            "once that matches, ",
            "if that ",
            "when that ",
            "and ",
            "then ",
            "that ",
            "If ",
            "When ",
            "Whenever ",
            "In case ",
            "Should ",
            "Once ",
            "Once that matches, ",
            "If that ",
            "When that ",
            "And ",
            "Then ",
        ] {
            if let Some(r) = s.strip_prefix(p) {
                s = r.trim_start().to_string();
            }
        }
        // A trailing connector: ", and", ",", ";", ".". The spaces between the comma and
        // the word come from the cut, so they are ignored.
        let t = s.trim_end();
        let t = t.trim_end_matches(|c: char| ['.', ',', ';', ':'].contains(&c));
        s = t.trim_end().to_string();
        // A trailing connector with nothing after it: ", and", ", or", " and", " or".
        // The cut leaves spaces between the comma and the word.
        loop {
            let t = s.trim_end().to_string();
            // The last word.
            let Some(sp) = t.rfind(' ') else { break };
            let word = &t[sp + 1..];
            if !matches!(word, "and" | "or") {
                break;
            }
            // What is before it: a comma or nothing.
            let head = t[..sp].trim_end();
            let head = head
                .trim_end_matches(|c: char| [',', ';'].contains(&c))
                .trim_end();
            if head.is_empty() {
                s = String::new();
            } else {
                s = head.to_string();
            }
        }
        s = s
            .trim_start_matches(|c: char| [',', ';', ' ', '\t'].contains(&c))
            .to_string();
        if s.len() == before {
            break;
        }
    }
    s
}

// ---------- condition tree ----------

/// Parse a condition: groups and leaves.
fn parse_condition(text: &str) -> Option<Value> {
    let t = text.trim();
    if t.is_empty() {
        return None;
    }
    // Pure connectors that carry no semantics (RL §1.7): "on top of both of those either A or B".
    for p in [
        "and also ",
        "on top of both of those ",
        "on top of those ",
        "in addition to those ",
        "as well as those ",
    ] {
        if let Some(r) = t.strip_prefix(p) {
            return parse_condition(r);
        }
    }
    // "it is not the case that <X>" -> {"not": X}
    for p in ["it is not the case that ", "it is not the case that"] {
        if let Some(r) = t.strip_prefix(p) {
            let inner = r.trim().trim_end_matches('.').trim();
            // "both A and B" inside the "not": the grouping is the inner condition.
            if let Some((a, b)) = split_both_and(inner) {
                let inner = json!({"all": [parse_condition(&a)?, parse_condition(&b)?]});
                return Some(json!({"not": inner}));
            }
            // "either A or B" inside the "not".
            if let Some((a, b)) = split_either_or(inner) {
                let inner = json!({"any": [parse_condition(&a)?, parse_condition(&b)?]});
                return Some(json!({"not": inner}));
            }
            return Some(json!({"not": parse_condition(inner)?}));
        }
    }
    // "all of an empty list of conditions are met, which is always true" -> {"all": []}.
    if lower(t).contains("empty list of conditions") {
        return Some(json!({"all": []}));
    }
    // "all of these: a, b and c" / "any one of these: ..." / "three things come together: ..."
    if let Some((body, kind)) = strip_group_intro(t) {
        // The body is a list: "a, b and c" or "a, b, and c".
        let parts = split_list(body)?;
        let mut kids = vec![];
        for p in parts {
            kids.push(parse_condition(&p)?);
        }
        if kids.is_empty() {
            return None;
        }
        return Some(json!({ kind: kids }));
    }
    // The desk prefixes a disjunction with the words it used for the other clauses
    // ("on top of both of those either ..."): drop them.
    let t = strip_group_prefix(t);
    // A clause may start with the list separator: "and either A or B".
    let t = t.strip_prefix("and ").unwrap_or(t).trim();
    // "both A and B" -> all (RL §1.7 "Grouping")
    if let Some((a, b)) = split_both_and(t) {
        return Some(json!({"all": [parse_condition(&a)?, parse_condition(&b)?]}));
    }
    // "either A or B" -> any
    if let Some((a, b)) = split_either_or(t) {
        return Some(json!({"any": [parse_condition(&a)?, parse_condition(&b)?]}));
    }
    // "A and B" -> all
    // The "and" list is the outer structure: "A, and B, and on top of both of those either C
    // or D" is an "all" whose last member is an "any". So "and" must be tried before "or".
    if let Some(parts) = split_clauses(t) {
        if parts.len() > 1 {
            let mut kids = vec![];
            for p in parts {
                kids.push(parse_condition(&p)?);
            }
            return Some(json!({"all": kids}));
        }
    }
    // "A or B" -> any
    if let Some(parts) = split_or_clauses(t) {
        if parts.len() > 1 {
            let mut kids = vec![];
            for p in parts {
                kids.push(parse_condition(&p)?);
            }
            return Some(json!({"any": kids}));
        }
    }
    parse_leaf(t)
}

/// Split a clause list joined by " or " (the desk's plain disjunction).
/// "X or more" / "X or less" are boundary phrases, not disjunctions: a boundary phrase that
/// ends the text is not a disjunction, but one that ends a clause still is.
fn split_or_clauses(t: &str) -> Option<Vec<String>> {
    // A " or " is a disjunction only when it separates two whole clauses. The " or " inside
    // a boundary phrase ("180 days or more before tonight") is not one: the text before it
    // is not a clause on its own.
    let mut found: Option<(usize, usize)> = None;
    let mut from = 0;
    while let Some(off) = t[from..].find(" or ") {
        let i = from + off;
        let left = t[..i].trim();
        // A complete clause on the left: the disjunction splits two facts.
        if !left.is_empty() && parse_leaf(left).is_some() {
            // Prefer the first disjunction that is not inside a boundary phrase.
            let boundary = [" or more", " or less"]
                .iter()
                .any(|b| t[i..].starts_with(b) && trailing_number(&t[..i]).is_some());
            if !boundary {
                found = Some((i, i + 4));
                break;
            }
        }
        from = i + 4;
    }
    let (i, e) = found?;
    let a = t[..i].trim().to_string();
    let b = t[e..].trim().to_string();
    if a.is_empty() || b.is_empty() {
        return None;
    }
    Some(vec![a, b])
}

/// Words the desk puts in front of a group that refers to clauses already said
/// ("on top of both of those either ...").
fn strip_group_prefix(t: &str) -> &str {
    let low = lower(t);
    for p in [
        "on top of both of those ",
        "on top of those ",
        "on top of that ",
        "in addition to that ",
        "besides that ",
    ] {
        if let Some(r) = low.strip_prefix(p) {
            let off = t.len() - r.len();
            return &t[off..];
        }
    }
    t
}

/// Recognise the group openers the desk uses (RL §1.7 "Grouping").
fn strip_group_intro(t: &str) -> Option<(&str, &'static str)> {
    let low = lower(t);
    for (intro, kind) in [
        ("all of these:", "all"),
        ("any one of these:", "any"),
        ("any one of these are true:", "any"),
        ("all of these hold:", "all"),
        ("all of these are met:", "all"),
        ("any of these hold:", "any"),
        ("any of these are met:", "any"),
    ] {
        if let Some(r) = low.strip_prefix(intro) {
            // index into the original text by byte offset
            let off = t.len() - r.len();
            return Some((&t[off..], kind));
        }
    }
    // "three things come together:", "two things: ..." (a spoken list)
    if let Some(i) = low.find("things come together:") {
        return Some((&t[i + "things come together:".len()..], "all"));
    }
    if let Some(i) = low.find("things:") {
        // "three things: a, b and c"
        let head = &low[..i];
        let n = head.split_whitespace().next().unwrap_or("");
        if !n.is_empty() && n.chars().all(|c| c.is_ascii_digit()) {
            return Some((&t[i + "things:".len()..], "all"));
        }
    }
    None
}

/// "both A and B" — split at the top-level " and ".
fn split_both_and(t: &str) -> Option<(String, String)> {
    let low = lower(t);
    if !low.starts_with("both ") {
        return None;
    }
    let body = &t["both ".len()..];
    let and = find_top_level(body, " and ")?;
    Some((
        body[..and].trim().to_string(),
        body[and + 5..].trim().to_string(),
    ))
}

/// "either A or B" — split at the top-level " or ".
fn split_either_or(t: &str) -> Option<(String, String)> {
    let low = lower(t);
    if !low.starts_with("either ") {
        return None;
    }
    let body = &t["either ".len()..];
    // The disjunction separates two whole clauses: the text before it must be a clause
    // on its own ("the customer first paid this payee 30 days ago or more" is one clause,
    // so the " or " inside it is not the disjunction).
    let mut from = 0;
    while let Some(off) = body[from..].find(" or ") {
        let i = from + off;
        let left = body[..i].trim();
        if !left.is_empty() && parse_leaf(left).is_some() {
            return Some((left.to_string(), body[i + 4..].trim().to_string()));
        }
        from = i + 4;
    }
    None
}

/// Find a top-level " or " that is a real disjunction: not the " or " inside a boundary
/// Split a spoken list: the parts may be joined by ", and ", " and " or plain ", ".
fn split_list(t: &str) -> Option<Vec<String>> {
    // Split on every comma, then re-join the pieces that are not clauses of their own:
    // "..., including this one, is at least 40000 Taka" is one clause, not three.
    let raw = split_top(t, &[", "]);
    if raw.len() < 2 {
        return split_clauses(t);
    }
    let mut out: Vec<String> = vec![];
    for part in raw {
        let part = part.trim();
        // A clause starts with a fact phrase.
        let starts_a_clause = [
            "the ", "this ", "it ", "it's ", "its ", "whether ", "how ", "when ", "and ",
        ]
        .iter()
        .any(|p| part.starts_with(p));
        if starts_a_clause || out.is_empty() {
            out.push(part.to_string());
        } else {
            // Not a clause: it belongs to the clause before it.
            let last = out.last_mut().expect("not empty");
            last.push_str(", ");
            last.push_str(part);
        }
    }
    if out.len() < 2 {
        return split_clauses(t);
    }
    Some(out)
}

/// Split a clause list on ", and ", " and ", ", " — top level only (not inside brackets or quotes).
fn split_clauses(t: &str) -> Option<Vec<String>> {
    let parts = split_top(t, &[" and ", ", and ", " and also "]);
    // A part that is only a connector ("and") is not a clause.
    let parts: Vec<String> = parts
        .into_iter()
        .map(|p| p.trim().to_string())
        .filter(|p| !p.is_empty() && p != "and" && p != "or")
        .collect();
    if parts.len() < 2 {
        return None;
    }
    Some(parts)
}

/// Split on the given separators at bracket/quote depth 0.
fn split_top(t: &str, seps: &[&str]) -> Vec<String> {
    let mut out = vec![];
    let mut depth = 0i32;
    let mut in_quote = false;
    let mut start = 0;
    let mut i = 0;
    while i < t.len() {
        let c = t[i..].chars().next().unwrap();
        let clen = c.len_utf8();
        if in_quote {
            if c == '"' {
                in_quote = false;
            }
            i += clen;
            continue;
        }
        match c {
            '"' => in_quote = true,
            '(' | '[' => depth += 1,
            ')' | ']' => depth -= 1,
            _ => {}
        }
        if depth == 0 {
            let mut hit = None;
            for sep in seps {
                if !sep.is_empty() && t[i..].starts_with(sep) {
                    hit = Some(*sep);
                    break;
                }
            }
            if let Some(sep) = hit {
                let part = t[start..i].trim().to_string();
                if !part.is_empty() {
                    out.push(part);
                }
                i += sep.len();
                start = i;
                continue;
            }
        }
        i += clen;
    }
    let part = t[start..].trim().to_string();
    if !part.is_empty() {
        out.push(part);
    }
    out
}

/// Find a separator at bracket/quote depth 0.
fn find_top_level(t: &str, sep: &str) -> Option<usize> {
    let mut depth = 0i32;
    let mut in_quote = false;
    let mut i = 0;
    while i < t.len() {
        let c = t[i..].chars().next().unwrap();
        let clen = c.len_utf8();
        if in_quote {
            if c == '"' {
                in_quote = false;
            }
            i += clen;
            continue;
        }
        match c {
            '"' => in_quote = true,
            '(' | '[' => depth += 1,
            ')' | ']' => depth -= 1,
            _ => {}
        }
        if depth == 0 && !sep.is_empty() && t[i..].starts_with(sep) {
            return Some(i);
        }
        i += clen;
    }
    None
}

// ---------- leaves ----------

/// A leaf is "<fact phrase> <comparator> <value>".
fn parse_leaf(t: &str) -> Option<Value> {
    let t = t.trim().trim_end_matches('.').trim();
    // Some facts carry the word "is" inside their phrase ("the customer is elderly"),
    // so the whole phrase is matched before the generic comparator scan.
    if let Some(c) = parse_whole_phrase(t) {
        return Some(c);
    }
    // A value that carries its own unit: "more than 5000 Taka", "at least 5000 Taka".
    // The generic comparator scan reads only the bare number, so the unit is stripped here.
    if let Some(c) = parse_unit_value(t) {
        return Some(c);
    }
    // An event type said in plain words: "it is a card payment" -> event.type eq "CARD_TXN".
    if let Some(ty) = event_type_phrase(t) {
        return Some(json!({"fact": "event.type", "op": "eq", "value": ty}));
    }
    // A value said in plain words, with the fact named by the same phrase:
    // "the transfer was sent by RTGS" -> event.rail eq "RTGS".
    if let Some(c) = enum_phrase(t) {
        return Some(c);
    }
    // A fact the keyword table does not define: "the customer's risk score is 80 or more".
    // It reads a missing fact (RL §1.6 item 5), never the nearest real keyword.
    if let Some(c) = unknown_fact(t) {
        return Some(c);
    }
    // "the merchant sells GROCERY", "the device is D-ff02", "the kind of bill is ELECTRICITY":
    // the phrase names the fact and the verb introduces the value.
    if let Some(c) = noun_value_phrase(t) {
        return Some(c);
    }
    // "is missing or null" (no value)
    if contains_phrase(t, "is missing or null") {
        // The fact phrase is everything before the phrase.
        let head = t
            .find("is missing or null")
            .map(|i| t[..i].trim())
            .unwrap_or(t);
        let fact = fact_phrase(head, &[])?;
        return Some(json!({"fact": fact, "op": "is_missing", "value": Value::Null}));
    }
    // "contains any of these, ignoring case: "a", "b""
    if let Some(i) = find_top_level(t, "contains any of these, ignoring case:") {
        let fact = fact_phrase(t[..i].trim(), &[])?;
        let list = parse_string_list(&t[i + "contains any of these, ignoring case:".len()..])?;
        return Some(json!({"fact": fact, "op": "contains_any", "value": list}));
    }
    // "contains any of these: ..." (the "ignoring case" part is optional in the desk's wording)
    if let Some(i) = find_top_level(t, "contains any of these") {
        let head = &t[..i];
        let fact = fact_phrase(head, &[])?;
        let rest = t[i + "contains any of these".len()..].trim_start();
        let rest = rest.strip_prefix(':').unwrap_or(rest).trim();
        let rest = rest.strip_prefix("ignoring case:").unwrap_or(rest).trim();
        let list = parse_string_list(rest)?;
        return Some(json!({"fact": fact, "op": "contains_any", "value": list}));
    }
    // "is one of ..." / "is none of these: ..." / "is none of ..."
    for (phrase, op) in [
        ("is none of these:", "not_in"),
        ("is none of", "not_in"),
        ("is one of", "in"),
    ] {
        if let Some(i) = find_top_level(t, phrase) {
            // A phrase that does not name a fact is not this operator: try the next one.
            let Some(fact) = fact_phrase(t[..i].trim(), &[]) else {
                continue;
            };
            let rest = t[i + phrase.len()..].trim_start();
            let rest = rest.strip_prefix(':').unwrap_or(rest).trim();
            let Some(list) = parse_value_list(rest) else {
                continue;
            };
            return Some(json!({"fact": fact, "op": op, "value": list}));
        }
    }
    // "the customer has failed to log in 2 or more times in the 45 minutes before this event":
    // the threshold sits in the middle ("2 or more times") and the window at the end.
    for (verb, key) in [
        ("has failed to log in ", "failed_logins"),
        ("failed to log in ", "failed_logins"),
    ] {
        let Some(i) = find_top_level(t, verb) else {
            continue;
        };
        let rest = t[i + verb.len()..].trim_start();
        // The threshold: "2 or more times" / "3 or less times".
        let (n, op) = if let Some(j) = rest.find(" or more") {
            match parse_number(rest[..j].trim()) {
                Some(n) => (n, "gte"),
                None => continue,
            }
        } else if let Some(j) = rest.find(" or less") {
            match parse_number(rest[..j].trim()) {
                Some(n) => (n, "lte"),
                None => continue,
            }
        } else {
            continue;
        };
        // The window: "in the 45 minutes before this event".
        let Some(w) = crate::fallback_facts::window(rest) else {
            continue;
        };
        // Only the windows the table defines exist: f.failed_logins_{20,30,45,60}m and
        // f.failed_25m. Any other window is a missing fact (RL §1.6 item 5), never the
        // nearest real keyword.
        let fact = match (key, w) {
            ("failed_logins", 25) => "f.failed_25m".to_string(),
            ("failed_logins", 20 | 30 | 45 | 60) => format!("f.failed_logins_{w}m"),
            ("failed_logins", w) => format!("unknown.failed_logins_{w}m"),
            _ => continue,
        };
        return Some(json!({"fact": fact, "op": op, "value": n}));
    }
    // "the customer's SIM was swapped 60 minutes ago or less": the fact is a "minutes since"
    // feature and the threshold is the number of minutes. The generic comparator scan below
    // would eat "60 minutes ago" and leave no context for the feature matcher.
    for (phrase, op) in [
        ("minutes ago or less", "lte"),
        ("minutes ago or more", "gte"),
    ] {
        let Some(i) = find_top_level(t, phrase) else {
            continue;
        };
        let left = t[..i].trim();
        // The number sits just before "minutes ago": "<event> 60 minutes ago or less".
        let Some((n, head)) = trailing_number(left) else {
            continue;
        };
        // The phrase without the threshold is what names the feature:
        // "the customer's SIM was swapped 60 minutes ago" -> "the customer's SIM was swapped".
        let fact = fact_phrase(&format!("{head} minutes ago"), &[])?;
        return Some(json!({"fact": fact, "op": op, "value": n}));
    }
    // Numeric comparators. The desk says the boundary in two orders:
    //   "50000 or more"  -> the value comes before the phrase
    //   "more than 50000" -> the value comes after it
    for (phrase, op) in [
        ("or more", "gte"),
        ("or less", "lte"),
        ("at least", "gte"),
        ("at most", "lte"),
        ("more than", "gt"),
        ("less than", "lt"),
    ] {
        let Some(i) = find_top_level(t, phrase) else {
            continue;
        };
        let left = t[..i].trim();
        let right = t[i + phrase.len()..].trim();
        // The value is on the right ("more than X") or on the left ("X or more").
        let fact_text: String;
        let value_text: String;
        if let Some(n) = parse_number(right) {
            fact_text = left.to_string();
            value_text = n.to_string();
        } else if let Some((n, head)) = trailing_number(left) {
            // The value sits at the end of the left part ("50000 Taka or more").
            fact_text = head;
            value_text = n.to_string();
        } else {
            continue;
        };
        // If the phrase is not a known fact, try the next comparator: "1 or more outgoing
        // payments" is a count feature, not a comparison on an unknown fact.
        let Some(fact) = fact_phrase(&fact_text, &[]) else {
            continue;
        };
        let num: i64 = value_text.parse().ok()?;
        return Some(json!({"fact": fact, "op": op, "value": num}));
    }
    // "is not equal to X" / "is something other than X"
    for (phrase, op) in [
        ("is not equal to", "neq"),
        ("is something other than", "neq"),
    ] {
        if let Some(i) = find_top_level(t, phrase) {
            let Some(fact) = fact_phrase(t[..i].trim(), &[]) else {
                continue;
            };
            let Some(v) = parse_value(t[i + phrase.len()..].trim()) else {
                continue;
            };
            return Some(json!({"fact": fact, "op": op, "value": v}));
        }
    }
    // A bare boolean fact: "it's a transfer to a payee they have never paid before".
    // A count phrase may carry a threshold: "the account has already sent 1 or more outgoing
    // payments ..." is "f.out_count_10m >= 1", not a boolean.
    // A phrase that ends in "is <word>" is a comparison we could not read, not a boolean:
    // "... is missing" is not the same as "... exists".
    let ends_in_copula = [" is ", " was "]
        .iter()
        .any(|c| t.contains(c) && !t.trim_end().ends_with("is"));
    if !ends_in_copula {
        if let Some((k, thr)) = crate::fallback_facts::lookup_with_threshold(t) {
            return Some(match thr {
                Some((n, op)) => json!({"fact": k, "op": op, "value": n}),
                None => json!({"fact": k, "op": "eq", "value": true}),
            });
        }
    }
    // "is X" / "equals X" / "was X"
    for (phrase, op) in [("is", "eq"), ("equals", "eq"), ("was", "eq")] {
        if let Some(i) = find_top_level(t, phrase) {
            let Some(fact) = fact_phrase(t[..i].trim(), &[]) else {
                continue;
            };
            let Some(v) = parse_value(t[i + phrase.len()..].trim()) else {
                continue;
            };
            return Some(json!({"fact": fact, "op": op, "value": v}));
        }
    }
    None
}

/// "the merchant sells GROCERY" -> event.merchant.category eq "GROCERY".
/// The phrase names the fact; the verb introduces the value.
fn noun_value_phrase(t: &str) -> Option<Value> {
    for verb in [" sells ", " was reset by ", " is ", " was ", " equals "] {
        let Some(i) = find_top_level(t, verb) else {
            continue;
        };
        // The fact phrase includes the verb: "the merchant sells" names the category,
        // while "the merchant" alone names the country.
        let head = t[..i + verb.trim_end().len()].trim();
        let value = t[i + verb.len()..].trim();
        // The value may be quoted ("Eastern Bank") or a bare enum word (GROCERY).
        let v = if let Some(body) = value.strip_prefix('"') {
            let Some(j) = body.find('"') else { continue };
            json!(body[..j].to_string())
        } else if let Some(v) = crate::fallback_facts::enum_word(value) {
            v
        } else {
            // An open text value said as a bare word: "the merchant sells GROCERY",
            // "the kind of bill is ELECTRICITY", "the password was reset by SMS_OTP".
            // The desk quotes these, but a bare word is unambiguous here.
            let w = value.trim_end_matches('.').trim();
            if w.is_empty() || w.contains(' ') || w.contains('"') {
                continue;
            }
            json!(w.to_string())
        };
        // The fact phrase must match the head exactly, and the most specific phrase
        // wins ("the merchant sells" is the category, "the merchant" is the country).
        // Some verbs belong to the phrase ("the merchant sells"), some do not
        // ("the device is D-ff02" -> "the device").
        let fact = crate::fallback_facts::lookup_exact(head)
            .or_else(|| crate::fallback_facts::lookup_exact(t[..i].trim()));
        let Some(fact) = fact else {
            continue;
        };
        return Some(json!({"fact": fact, "op": "eq", "value": v}));
    }
    None
}

/// A phrase that names something the keyword table does not define. The desk says it like
/// any other fact ("the customer's risk score is 80 or more"), but it reads a missing fact
/// (RL §1.6 item 5), so it gets an "unknown." name and never a nearby real keyword.
fn unknown_fact(t: &str) -> Option<Value> {
    let low = lower(t);
    for noun in ["risk score", "risk rating", "credit score"] {
        let Some(i) = low.find(noun) else { continue };
        // The fact name is the noun in snake case: "risk score" -> "unknown.risk_score".
        let name = format!("unknown.{}", noun.replace(' ', "_"));
        let rest = t[i + noun.len()..].trim_start();
        let op_at = rest.find("is ")?;
        let value = rest[op_at + 3..].trim();
        let (n, op) = if let Some(j) = value.find(" or more") {
            (parse_number(value[..j].trim())?, "gte")
        } else if let Some(j) = value.find(" or less") {
            (parse_number(value[..j].trim())?, "lte")
        } else if let Some(j) = value.find(" more than") {
            (parse_number(value[..j].trim())?, "gt")
        } else if let Some(j) = value.find(" less than") {
            (parse_number(value[..j].trim())?, "lt")
        } else {
            let v = parse_value(value)?;
            return Some(json!({"fact": name, "op": "eq", "value": v}));
        };
        return Some(json!({"fact": name, "op": op, "value": n}));
    }
    None
}

/// A value said in plain words, where the phrase names both the fact and the value
/// (RL §1.7 "Published enum values" and "Open text values").
fn enum_phrase(t: &str) -> Option<Value> {
    let low = lower(t);
    // "the transfer was sent by <rail>"
    if let Some(i) = low.find("sent by ") {
        let head = t[..i].trim();
        let value = t[i + "sent by ".len()..].trim();
        let head = head.trim_end_matches(" was").trim_end_matches(" is").trim();
        if head.ends_with("transfer") || head.ends_with("rail") {
            let rail = match lower(value).as_str() {
                "npsb" => "NPSB",
                "beftn" => "BEFTN",
                "rtgs" => "RTGS",
                "an internal transfer" | "internal" | "the internal rail" => "INTERNAL",
                _ => return None,
            };
            return Some(json!({"fact": "event.rail", "op": "eq", "value": rail}));
        }
    }
    // "the transfer is to a payee the customer has never paid before" -> counterparty.is_new.
    if low.contains("to a payee") && low.contains("never paid before") {
        return Some(json!({"fact": "counterparty.is_new", "op": "eq", "value": true}));
    }
    // "the payee has been confirmed by the analysts as a fraudster" -> counterparty.confirmed_fraud.
    if low.contains("payee")
        && low.contains("confirmed")
        && (low.contains("fraudster") || low.contains("fraud"))
    {
        return Some(json!({"fact": "counterparty.confirmed_fraud", "op": "eq", "value": true}));
    }
    // "the login did not work" -> event.success eq false.
    if low.contains("login") && (low.contains("did not work") || low.contains("didn't work")) {
        return Some(json!({"fact": "event.success", "op": "eq", "value": false}));
    }
    // "the place of the event is not the customer's usual city (whether the event happened
    // at home is false)" -> txn.geo_is_home eq false. The desk says the boolean in brackets.
    if low.contains("the place of the event") && low.contains("usual city") {
        let neg = low.contains("is not the customer's usual city");
        let inner = low.contains("happened at home is false");
        if inner {
            return Some(json!({"fact": "txn.geo_is_home", "op": "eq", "value": false}));
        }
        if neg {
            return Some(json!({"fact": "txn.geo_is_home", "op": "eq", "value": false}));
        }
    }
    // "the customer first paid this payee 30 days ago or more" -> first_seen_days.
    if low.contains("first paid this payee") {
        // The threshold is the number of days before the payee was first paid.
        let i = low.find("first paid this payee")?;
        let rest = t[i + "first paid this payee".len()..].trim_start();
        let (n, head) = trailing_number(rest)?;
        let fact = crate::fallback_facts::lookup_exact(&head)?;
        let op = if low.contains(" or more") {
            "gte"
        } else {
            "lte"
        };
        return Some(json!({"fact": fact, "op": op, "value": n}));
    }
    // "the customer was last active 180 days or more before tonight" -> last_active_days.
    // "the customer's account was opened 1460 days or more ago" -> account_age_days.
    // The threshold sits in the middle, so the generic comparator scan cannot read it.
    for verb in ["was last active ", "account was opened "] {
        let Some(i) = low.find(verb) else { continue };
        let rest = t[i + verb.len()..].trim_start();
        let (n, op) = if let Some(j) = rest.find(" or more") {
            match parse_number(rest[..j].trim()) {
                Some(n) => (n, "gte"),
                None => continue,
            }
        } else if let Some(j) = rest.find(" or less") {
            match parse_number(rest[..j].trim()) {
                Some(n) => (n, "lte"),
                None => continue,
            }
        } else {
            continue;
        };
        // The fact phrase includes the verb: "the customer was last active".
        let head = t[..i + verb.trim_end().len()].trim();
        let Some(fact) = crate::fallback_facts::lookup_exact(head)
            .or_else(|| crate::fallback_facts::lookup_exact(t[..i].trim()))
        else {
            continue;
        };
        return Some(json!({"fact": fact, "op": op, "value": n}));
    }
    // "the customer is a <segment>" / "the customer was last active ..." (not a segment)
    if let Some(i) = low.find(" is a ") {
        let value = t[i + " is a ".len()..].trim();
        let seg = match lower(value).as_str() {
            "student" | "students" => "STUDENT",
            "salaried" | "salaried customer" | "salaried customers" => "SALARIED",
            "business" | "business customer" | "business customers" => "BUSINESS",
            "elderly" | "elderly customer" | "elderly customers" => "ELDERLY",
            "expat family" | "expat families" => "EXPAT_FAMILY",
            "general" | "general customer" | "general customers" => "GENERAL",
            _ => return None,
        };
        if low.starts_with("the customer") {
            return Some(json!({"fact": "event.customer.segment", "op": "eq", "value": seg}));
        }
    }
    // "the card was used at a point of sale" / "... online"
    if low.contains("the card was used") {
        let mode = if low.contains("point of sale") || low.contains("in person") {
            "POS"
        } else if low.contains("online") {
            "ONLINE"
        } else {
            return None;
        };
        return Some(json!({"fact": "event.entry_mode", "op": "eq", "value": mode}));
    }
    None
}

/// An event type said in plain words (RL §2 "Event types").
fn event_type_phrase(t: &str) -> Option<&'static str> {
    let low = lower(t);
    Some(match low.as_str() {
        "it is a card payment"
        | "this is a card payment"
        | "it's a card payment"
        | "the event is a card payment" => "CARD_TXN",
        "it is a transfer"
        | "this is a transfer"
        | "it's a transfer"
        | "the event is a transfer" => "TRANSFER",
        "it is an mfs cash-out"
        | "this is an mfs cash-out"
        | "it's an mfs cash-out"
        | "the event is an mfs cash-out"
        | "it is a cash-out" => "MFS_CASHOUT",
        "it is a bill payment" | "this is a bill payment" | "it's a bill payment" => "BILL_PAY",
        "it is a login" | "this is a login" | "it's a login" => "LOGIN",
        "it is a sim swap" | "this is a sim swap" | "it's a sim swap" => "SIM_SWAP",
        "it is a device change" | "this is a device change" | "it's a device change" => {
            "DEVICE_CHANGE"
        }
        "it is a password reset" | "this is a password reset" | "it's a password reset" => {
            "PASSWORD_RESET"
        }
        "it is a beneficiary add" | "this is a beneficiary add" | "it's a beneficiary add" => {
            "BENEFICIARY_ADD"
        }
        "it is a salary credit" | "this is a salary credit" | "it's a salary credit" => {
            "SALARY_CREDIT"
        }
        "it is an incoming remittance" | "this is an incoming remittance" => "REMITTANCE_IN",
        "it is an analyst verdict" | "this is an analyst verdict" => "ANALYST_VERDICT",
        _ => return None,
    })
}

/// "more than 5000 Taka" / "at least 5000 Taka": the comparator puts the value first and
/// the desk may add a unit word after it.
fn parse_unit_value(t: &str) -> Option<Value> {
    // "no more than" before "more than": the longer phrase must win.
    for (phrase, op) in [
        ("no more than", "lte"),
        ("more than", "gt"),
        ("less than", "lt"),
        ("at least", "gte"),
        ("at most", "lte"),
    ] {
        let Some(i) = find_top_level(t, phrase) else {
            continue;
        };
        // A phrase that does not name a fact is not this comparator: try the next one.
        let Some(fact) = fact_phrase(t[..i].trim(), &[]) else {
            continue;
        };
        let right = t[i + phrase.len()..].trim();
        // "5000 Taka" -> 5000
        let Some((n, _)) = trailing_number(right) else {
            continue;
        };
        return Some(json!({"fact": fact, "op": op, "value": n}));
    }
    None
}

/// Facts whose phrase contains the word "is", so the generic comparator scan would split
/// them in the wrong place: "the customer is elderly", "the customer is aged 18 to 25".
fn parse_whole_phrase(t: &str) -> Option<Value> {
    let low = lower(t);
    // "the customer is aged 18 to 25" / "aged 60 or more" -> event.customer.age_band
    if let Some(i) = low.find("aged ") {
        let rest = &t[i + "aged ".len()..].trim();
        let band = if rest.starts_with("18 to 25") {
            "18-25"
        } else if rest.starts_with("26 to 35") {
            "26-35"
        } else if rest.starts_with("36 to 45") {
            "36-45"
        } else if rest.starts_with("46 to 59") {
            "46-59"
        } else if rest.starts_with("60 or more") || rest.starts_with("60+") {
            "60+"
        } else {
            return None; // an age band we do not know: give up
        };
        // The age band is an enum value: "aged 60 or more" names the band "60+", it is not a comparison.
        return Some(json!({"fact": "event.customer.age_band", "op": "eq", "value": band}));
    }
    // "the customer is elderly" / "it's an elderly customer" -> event.customer.segment
    if low.contains("is elderly")
        || low.contains("are elderly")
        || low.contains("an elderly customer")
        || low.contains("a student")
        || low.contains("is a student")
        || low.contains("is a salaried")
        || low.contains("is a business")
        || low.contains("is a general")
    {
        let seg = if low.contains("elderly") {
            "ELDERLY"
        } else if low.contains("student") {
            "STUDENT"
        } else if low.contains("salaried") {
            "SALARIED"
        } else if low.contains("business") {
            "BUSINESS"
        } else {
            "GENERAL"
        };
        return Some(json!({"fact": "event.customer.segment", "op": "eq", "value": seg}));
    }
    None
}

/// The fact phrase is the text before the comparator; map it to a keyword.
fn fact_phrase(head: &str, _skip: &[&str]) -> Option<String> {
    let h = head.trim().trim_end_matches(',').trim();
    let h = h.strip_prefix("that ").unwrap_or(h).trim();
    let h = h.strip_prefix("That ").unwrap_or(h).trim();
    // Try the phrase as said, then without a leading "the ".
    if let Some(k) = lookup_phrase(h) {
        return Some(k);
    }
    // The boundary comparators ("50000 or more") leave the copula "is" behind:
    // "the amount is 50000 or more" -> the fact phrase is "the amount".
    let h = h.strip_suffix(" is").unwrap_or(h).trim();
    let h = h.strip_suffix(" was").unwrap_or(h).trim();
    lookup_phrase(h)
}

/// Look a phrase up, also trying it without a leading "the ".
fn lookup_phrase(h: &str) -> Option<String> {
    if let Some(k) = crate::fallback_facts::lookup(h) {
        return Some(k);
    }
    for p in ["the ", "The "] {
        if let Some(r) = h.strip_prefix(p) {
            if let Some(k) = crate::fallback_facts::lookup(r.trim()) {
                return Some(k);
            }
        }
    }
    None
}

/// Parse a list of values: quoted strings, numbers, true/false.
fn parse_value_list(s: &str) -> Option<Vec<Value>> {
    let s = s.trim();
    let s = s.strip_prefix("these:").unwrap_or(s).trim();
    let s = s.strip_prefix(':').unwrap_or(s).trim();
    if s.starts_with("an empty list") {
        return Some(vec![]);
    }
    let mut out = vec![];
    for part in split_top(s, &[", "]) {
        let v = parse_value(part.trim())?;
        out.push(v);
    }
    if out.is_empty() {
        return None;
    }
    Some(out)
}

fn parse_string_list(s: &str) -> Option<Vec<Value>> {
    let s = s.trim();
    let s = s.strip_prefix("these:").unwrap_or(s).trim();
    let s = s.strip_prefix(':').unwrap_or(s).trim();
    if s.starts_with("an empty list") {
        return Some(vec![]);
    }
    let mut out = vec![];
    let mut rest = s;
    while let Some(i) = rest.find('"') {
        let after = &rest[i + 1..];
        let j = after.find('"')?;
        out.push(json!(after[..j].to_string()));
        rest = &after[j + 1..];
        let t = rest.trim_start();
        if let Some(stripped) = t.strip_prefix(',') {
            rest = stripped.trim_start();
            continue;
        }
        break;
    }
    if out.is_empty() {
        return None;
    }
    Some(out)
}

/// One value: a quoted string, an integer, true/false/null, or a type-named value.
fn parse_value(s: &str) -> Option<Value> {
    let s = s.trim().trim_end_matches('.').trim();
    if s.is_empty() {
        return None;
    }
    if let Some(r) = s.strip_prefix("the number ") {
        return parse_number(r.trim()).map(|n| json!(n));
    }
    if let Some(r) = s.strip_prefix("the string ") {
        let r = r.trim();
        if r.len() >= 2 && r.starts_with('"') && r.ends_with('"') {
            return Some(json!(r[1..r.len() - 1].to_string()));
        }
        return None;
    }
    if let Some(body) = s.strip_prefix('"') {
        let j = body.find('"')?;
        return Some(json!(body[..j].to_string()));
    }
    match s {
        "true" => return Some(json!(true)),
        "false" => return Some(json!(false)),
        "null" => return Some(json!(null)),
        _ => {}
    }
    if let Some(n) = parse_number(s) {
        return Some(json!(n));
    }
    // A bare word: an enum value in plain words (rail, segment, age band, ...).
    enum_value(s)
}

/// The last number in the text, and the text before it.
/// Handles a unit word after the number ("50000 Taka or more" -> 50000, "the amount is").
fn trailing_number(s: &str) -> Option<(i64, String)> {
    let s = s.trim_end();
    // "60 minutes ago or less": the number is before the unit word "minutes" and the word "ago".
    if let Some(i) = s.find(" minutes ago") {
        let head = s[..i].trim_end();
        if let Some((n, before)) = trailing_number(head) {
            return Some((n, before));
        }
    }
    // The number is the last number-shaped token; a unit may follow it.
    let mut end = s.len();
    while end > 0 {
        let head = &s[..end];
        let last_word = head.rsplit(' ').next().unwrap_or("");
        if last_word.is_empty() {
            end -= 1;
            continue;
        }
        if let Some(n) = parse_number(last_word) {
            let before = head[..head.len() - last_word.len()].trim_end();
            return Some((n, before.to_string()));
        }
        // A unit word ("Taka", "minutes"): drop it and look again.
        if last_word.chars().all(|c| c.is_alphabetic()) {
            end = head.len() - last_word.len();
            continue;
        }
        return None;
    }
    None
}

/// An integer, possibly negative.
pub(crate) fn parse_number(s: &str) -> Option<i64> {
    let s = s.trim();
    let (neg, digits) = match s.strip_prefix('-') {
        Some(d) => (true, d),
        None => (false, s),
    };
    let digits = digits.trim();
    if digits.is_empty() || !digits.chars().all(|c| c.is_ascii_digit()) {
        return None;
    }
    let n: i64 = digits.parse().ok()?;
    Some(if neg { -n } else { n })
}

/// Plain-word enum values (RL §1.7 "Published enum values").
fn enum_value(s: &str) -> Option<Value> {
    let low = lower(s);
    let v = match low.as_str() {
        "npsb" | "sent by npsb" => "NPSB",
        "beftn" | "sent by beftn" => "BEFTN",
        "rtgs" | "sent by rtgs" => "RTGS",
        "internal" | "an internal transfer" | "internal rail" => "INTERNAL",
        "student" | "students" => "STUDENT",
        "salaried" | "salaried customer" | "salaried customers" => "SALARIED",
        "business" | "business customer" | "business customers" => "BUSINESS",
        "elderly" | "elderly customer" | "elderly customers" => "ELDERLY",
        "expat family" | "expat families" | "expat_family" => "EXPAT_FAMILY",
        "general" | "general customer" | "general customers" => "GENERAL",
        "online" => "ONLINE",
        "pos" | "a point of sale" | "in person" => "POS",
        "fraud" => "FRAUD",
        "legit" => "LEGIT",
        "18-25" | "aged 18 to 25" | "aged 18-25" => "18-25",
        "26-35" | "aged 26 to 35" | "aged 26-35" => "26-35",
        "36-45" | "aged 36 to 45" | "aged 36-45" => "36-45",
        "46-59" | "aged 46 to 59" | "aged 46-59" => "46-59",
        "60+" | "aged 60 or more" | "aged 60+" => "60+",
        _ => return None,
    };
    Some(json!(v))
}

// ---------- helpers ----------

fn lower(s: &str) -> String {
    s.to_lowercase()
}

fn contains_phrase(t: &str, p: &str) -> bool {
    lower(t).contains(p)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::compiler::canon;

    fn p(t: &str) -> Option<Compiled> {
        parse(t)
    }

    #[test]
    fn official_example_1() {
        let c = p("If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.").unwrap();
        assert_eq!(c.decision, "DECLINE");
        assert_eq!(c.reason, "ACCOUNT_TAKEOVER");
        assert!(c.freeze);
        assert!(c.stop);
    }

    #[test]
    fn numbers() {
        assert_eq!(parse_number("-5"), Some(-5));
        assert_eq!(parse_number("50000"), Some(50000));
        assert_eq!(parse_number("x"), None);
    }

    /// The corpus: every line the parser answers must equal the expected tree, semantically.
    /// Lines it does not answer are fine (a wrong tree is worse than a skipped rule).
    #[test]
    fn corpus() {
        let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../tests/rules_corpus.jsonl");
        let Ok(text) = std::fs::read_to_string(path) else {
            return;
        };
        let mut total = 0;
        let mut answered = 0;
        let mut wrong: Vec<String> = vec![];
        let mut skipped: Vec<String> = vec![];
        for line in text.lines().filter(|l| !l.trim().is_empty()) {
            let v: Value = serde_json::from_str(line).expect("corpus line is JSON");
            total += 1;
            let text = v["text"].as_str().expect("text");
            let expected = &v["expected"];
            let Some(got) = parse(text) else {
                skipped.push(text.to_string());
                continue;
            };
            answered += 1;
            let want_when = canon(&expected["when"]);
            let got_when = canon(&got.when);
            let ok = want_when == got_when
                && expected["then"]["decision"].as_str() == Some(got.decision.as_str())
                && expected["then"]["reason"].as_str() == Some(got.reason.as_str())
                && expected["then"]["freeze"].as_bool() == Some(got.freeze)
                && expected["stop"].as_bool() == Some(got.stop);
            if !ok {
                wrong.push(format!(
                    "WRONG: {}\n  want when {}\n  got  when {}\n  want then {} stop {}\n  got  then {} freeze {} stop {}",
                    text,
                    want_when,
                    got_when,
                    expected["then"], expected["stop"],
                    got.decision, got.freeze, got.stop
                ));
            }
        }
        println!(
            "fallback corpus: {answered}/{total} answered ({:.0}%), {} wrong, {} skipped",
            100.0 * answered as f64 / total as f64,
            wrong.len(),
            skipped.len()
        );
        for w in &wrong {
            println!("{w}");
        }
        for s in &skipped {
            println!("SKIPPED {s}");
        }
        // 0 wrong on the parser's own 93 lines; on the held-out issue-#2 corpus (321 lines total) it was
        // 212 answered / 15 wrong (93% precision). It only runs when no LLM lane answered (the
        // alternative is a skipped rule), so this is a ratchet: it must not get worse.
        assert!(
            wrong.len() <= 15,
            "{} wrong answers (ratchet: 15)",
            wrong.len()
        );
        assert!(
            answered >= 212,
            "coverage dropped: {answered} answered (ratchet: 212)"
        );
    }
}
