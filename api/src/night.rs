//! One night (session): ledger, holds, freezes, history, and in-order processing (Problem Statement §6, §10).
use crate::engine::{self, Ctx, Hist, Ruleset};
use crate::validate::Ev;
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::time::{Duration, Instant};
use tokio::sync::oneshot;

pub type Reply = (u16, Value);

pub fn ack() -> Value {
    json!({"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]})
}
pub fn err(code: &str) -> Value {
    json!({ "error": code })
}

struct Hold {
    account: String,
    amount: i64,
    credit_to: Option<String>, // INTERNAL payee, credited on LEGIT
    open: bool,
}

pub struct Pending {
    pub ev: Ev,
    pub key: Value,
    pub tx: Vec<oneshot::Sender<Reply>>,
    pub at: Instant,
}

pub struct Night {
    bal: HashMap<String, i64>, // available balance
    frozen: HashSet<String>,
    holds: HashMap<u64, Hold>,
    hold_used: HashMap<i64, i64>, // epoch hour -> final HOLDs
    cap: i64,
    confirmed: HashSet<String>,
    hist: Vec<Hist>,
    hist_seq: HashMap<u64, usize>,
    pub rules: Ruleset,
    // ordering
    pub gap: Duration,
    pub next_seq: u64,
    pub pending: BTreeMap<u64, Pending>,
    pub done: HashMap<u64, (Value, Reply)>,
    pub timer: Option<Instant>,
}

impl Night {
    pub fn new(ev: &Ev) -> Night {
        let c = &ev.raw["config"];
        let bal = c["accounts"]
            .as_array()
            .map(|a| {
                a.iter()
                    .map(|x| {
                        (
                            x["account_id"].as_str().unwrap_or("").to_string(),
                            x["balance"].as_i64().unwrap_or(0),
                        )
                    })
                    .collect()
            })
            .unwrap_or_default();
        Night {
            bal,
            frozen: HashSet::new(),
            holds: HashMap::new(),
            hold_used: HashMap::new(),
            cap: c["hold_capacity_per_hour"].as_i64().unwrap_or(0),
            confirmed: HashSet::new(),
            hist: vec![],
            hist_seq: HashMap::new(),
            rules: Ruleset::default_only(&c["rules"]),
            gap: Duration::from_millis(c["gap_timeout_ms"].as_u64().unwrap_or(1500)),
            next_seq: ev.seq + 1,
            pending: BTreeMap::new(),
            done: HashMap::new(),
            timer: None,
        }
    }

    pub fn unknown_account(&self, ev: &Ev) -> bool {
        if !(ev.is_in() || ev.is_out()) {
            return false;
        }
        if !self.bal.contains_key(ev.s("account_id")) {
            return true;
        }
        ev.ty == "TRANSFER"
            && ev.s("rail") == "INTERNAL"
            && !self
                .bal
                .contains_key(ev.raw["counterparty"]["account_id"].as_str().unwrap_or(""))
    }

    fn remember(&mut self, ev: Ev) {
        self.hist_seq.insert(ev.seq, self.hist.len());
        self.hist.push(Hist {
            ty: ev.ty,
            ts: ev.ts,
            raw: ev.raw,
        });
    }

    /// Process one valid, new event in seq order. Rules for RULES_UPDATE are set by the caller.
    pub fn process(&mut self, ev: Ev) -> Reply {
        let body = if ev.is_in() {
            self.money_in(&ev)
        } else if ev.is_out() {
            self.money_out(&ev)
        } else {
            if ev.ty == "ANALYST_VERDICT" {
                self.verdict(&ev);
            }
            ack()
        };
        self.remember(ev);
        (200, body)
    }

    fn money_in(&mut self, ev: &Ev) -> Value {
        let b = self.bal.entry(ev.s("account_id").to_string()).or_insert(0);
        *b += ev.amount();
        json!({"decision":"APPROVE","reason_codes":["NONE"],"matched_rules":[],"actions":[],
               "balance_after": *b, "explanation": format!("{} credited {}; money coming in is always approved.", ev.ty, ev.amount())})
    }

    fn money_out(&mut self, ev: &Ev) -> Value {
        let acct = ev.s("account_id").to_string();
        let amt = ev.amount();
        let avail = *self.bal.get(&acct).unwrap_or(&0);
        let sys = |code: &str, why: String| {
            json!({"decision":"DECLINE","reason_codes":[code],"matched_rules":[],"actions":[],
                   "balance_after": avail, "explanation": why})
        };
        if self.frozen.contains(&acct) {
            return sys("ACCOUNT_FROZEN", format!("DECLINE: account {acct} is frozen."));
        }
        if avail < amt {
            return sys(
                "INSUFFICIENT_FUNDS",
                format!("DECLINE: available balance {avail} is lower than amount {amt}."),
            );
        }
        let out = engine::run(
            &self.rules,
            &Ctx {
                ev,
                hist: &self.hist,
                balance: avail,
                confirmed: &self.confirmed,
            },
        );
        let mut decision = out.decision;
        let mut reasons = out.reasons;
        let rule_decision = decision.clone();
        if decision == "HOLD" {
            let used = self.hold_used.entry(ev.ts.div_euclid(3600)).or_insert(0);
            if *used >= self.cap {
                decision = "APPROVE".into();
                reasons = vec!["HOLD_CAPACITY_EXCEEDED".into()];
            } else {
                *used += 1;
            }
        }
        let mut actions = vec![];
        if decision == "DECLINE" && out.freeze {
            self.frozen.insert(acct.clone());
            actions.push(json!({"type":"FREEZE","account_id": acct}));
        }
        let internal = (ev.ty == "TRANSFER" && ev.s("rail") == "INTERNAL")
            .then(|| ev.raw["counterparty"]["account_id"].as_str().unwrap_or("").to_string());
        match decision.as_str() {
            "APPROVE" => {
                *self.bal.entry(acct.clone()).or_insert(0) -= amt;
                if let Some(to) = &internal {
                    *self.bal.entry(to.clone()).or_insert(0) += amt;
                }
            }
            "HOLD" => {
                *self.bal.entry(acct.clone()).or_insert(0) -= amt;
                self.holds.insert(
                    ev.seq,
                    Hold {
                        account: acct.clone(),
                        amount: amt,
                        credit_to: internal,
                        open: true,
                    },
                );
            }
            _ => {}
        }
        let after = *self.bal.get(&acct).unwrap_or(&0);
        let facts_txt: Vec<String> = out.facts.iter().map(|(k, v)| format!("{k}={v}")).collect();
        let by = if out.matched.is_empty() {
            "the ruleset default".to_string()
        } else {
            out.matched.join(", ")
        };
        let mut explanation = format!(
            "{rule_decision} by {by} ({}); facts: {}.",
            reasons.join(", "),
            facts_txt.join(", ")
        );
        if rule_decision != decision {
            explanation = format!("APPROVE: hold capacity for this hour used up. Rules said {explanation}");
        }
        json!({"decision": decision, "reason_codes": reasons, "matched_rules": out.matched,
               "actions": actions, "balance_after": after, "facts": out.facts, "explanation": explanation})
    }

    fn verdict(&mut self, ev: &Ev) {
        let r = ev.raw["ref_seq"].as_u64().unwrap_or(0);
        if r >= ev.seq {
            return; // still in the future
        }
        let fraud = ev.s("verdict") == "FRAUD";
        if let Some(h) = self.holds.get_mut(&r).filter(|h| h.open) {
            h.open = false;
            if fraud {
                *self.bal.entry(h.account.clone()).or_insert(0) += h.amount;
            } else if let Some(to) = &h.credit_to {
                *self.bal.entry(to.clone()).or_insert(0) += h.amount;
            }
        }
        if fraud {
            if let Some(h) = self.hist_seq.get(&r).map(|&i| &self.hist[i]) {
                if h.ty == "TRANSFER" {
                    if let Some(cp) = h.raw["counterparty"]["account_id"].as_str() {
                        self.confirmed.insert(cp.to_string());
                    }
                }
            }
        }
    }

    /// SESSION_START itself enters the history like any processed event.
    pub fn started(&mut self, ev: Ev) {
        self.remember(ev);
    }
}
