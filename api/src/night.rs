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
}

pub struct Night {
    pub sid: String,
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
    /// When the current gap opened (the last time next_seq advanced). The gap timeout measures
    /// from here, not from the arrival of the oldest pending request: a request that arrived
    /// early must not time out a seq that has not been sent yet.
    pub gap_since: Instant,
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
            sid: ev.session.clone(),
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
            gap_since: Instant::now(),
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
            return sys(
                "ACCOUNT_FROZEN",
                format!("DECLINE: account {acct} is frozen."),
            );
        }
        if avail < amt {
            return sys(
                "INSUFFICIENT_FUNDS",
                format!("DECLINE: available balance {avail} is lower than amount {amt}."),
            );
        }
        for r in self.rules.rules.iter_mut().filter(|r| r.c.is_none()) {
            r.c = crate::compiler::cached(&r.text);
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
        let internal = (ev.ty == "TRANSFER" && ev.s("rail") == "INTERNAL").then(|| {
            ev.raw["counterparty"]["account_id"]
                .as_str()
                .unwrap_or("")
                .to_string()
        });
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
            explanation =
                format!("APPROVE: hold capacity for this hour used up. Rules said {explanation}");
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::engine::{Compiled, Rule};
    use crate::validate::validate;

    const T0: &str = "2026-12-10T22:";
    fn t(m: u32) -> String {
        format!("{T0}{m:02}:00+06:00")
    }
    fn cust(id: &str) -> Value {
        json!({"id": id, "segment":"SALARIED","age_band":"26-35","account_age_days":900,"last_active_days":1,"avg_monthly_out":30000,"home_geo":"Rajshahi"})
    }
    fn ev(seq: u64, ty: &str, m: u32, extra: Value) -> Ev {
        let mut v = json!({"session_id":"S","seq":seq,"type":ty,"ts":t(m),"received_at":t(m)});
        for (k, x) in extra.as_object().unwrap() {
            v[k] = x.clone();
        }
        validate(v).unwrap_or_else(|c| panic!("seq {seq} invalid: {c}"))
    }

    #[test]
    fn features_by_hand() {
        let facts = [
            "f.failed_logins_45m",
            "f.failed_logins_20m",
            "f.failed_25m",
            "f.mins_since_fail",
            "f.mins_since_login",
            "f.mins_since_reset",
            "f.last_reset_method",
            "f.mins_since_device_change",
            "f.new_device",
            "f.mins_since_sim_swap",
            "counterparty.mins_since_beneficiary_add",
            "counterparty.is_new",
            "counterparty.first_seen_days",
            "f.devices_60m",
            "f.dev_fail_30m",
            "f.dev_people_60m",
            "f.dev_big_60m",
            "f.out_count_10m",
            "f.out_count_15m",
            "f.out_cnt_60m",
            "f.out_sum_30m",
            "f.out_sum_30m_inc",
            "f.mins_since_out",
            "f.cashouts_10m",
            "f.cash_count_60m",
            "f.cash_max_45m",
            "f.agents_90m",
            "f.card_30m",
            "f.card_max_120m",
            "f.last_memo",
            "f.last_out_memo",
            "f.cp_senders_30m",
            "f.payers_60m",
            "f.senders_15m",
            "f.cust_amt_60m",
            "f.out_new_sum_90m",
            "f.tr_max_60m",
            "txn.hour",
            "txn.geo_is_home",
            "txn.amount_pct_of_monthly_avg",
            "account.balance",
            "counterparty.confirmed_fraud",
            "f.bills_20m",
            "f.small_card_10m",
            "f.card_max_30m",
            "f.card_cnt_5m",
            "unknown.risk",
            "f.failed_logins_50m",
        ];
        let when = json!({"all": facts.iter().map(|f| json!({"fact": f, "op": "is_missing"})).collect::<Vec<_>>()});
        let start = ev(
            1,
            "SESSION_START",
            0,
            json!({"config": {"night_start": t(0), "night_end": t(59), "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
            "accounts": [{"account_id":"A-1","customer_id":"C-1","balance":100000},{"account_id":"A-2","customer_id":"C-2","balance":100000}],
            "rules": {"version":"v","default":{"decision":"APPROVE","reason":"NONE"},"rules":[]}}}),
        );
        let mut n = Night::new(&start);
        n.rules.rules.push(Rule {
            id: "R".into(),
            priority: 1,
            enabled: true,
            text: String::new(),
            c: Some(Compiled {
                when,
                decision: "HOLD".into(),
                reason: "NONE".into(),
                freeze: false,
                stop: true,
            }),
        });
        n.started(start);
        let c1 = cust("C-1");
        let login = |s, m, d: &str, ok: bool| {
            ev(
                s,
                "LOGIN",
                m,
                json!({"customer": cust("C-1"), "device_id": d, "geo": "Dhaka", "success": ok}),
            )
        };
        n.process(login(2, 0, "D-1", false));
        n.process(login(3, 5, "D-2", false));
        n.process(login(4, 10, "D-1", true));
        n.process(ev(
            5,
            "PASSWORD_RESET",
            12,
            json!({"customer": c1, "device_id": "D-1", "method": "SMS_OTP"}),
        ));
        n.process(ev(
            6,
            "DEVICE_CHANGE",
            13,
            json!({"customer": c1, "old_device_id": "D-1", "new_device_id": "D-9"}),
        ));
        n.process(ev(7, "SIM_SWAP", 14, json!({"customer": c1})));
        n.process(ev(
            8,
            "BENEFICIARY_ADD",
            15,
            json!({"customer": c1, "beneficiary": {"account_id": "X-5", "bank": "b", "name": "n"}}),
        ));
        let card = |s, m, amt: i64| {
            ev(
                s,
                "CARD_TXN",
                m,
                json!({"customer": cust("C-1"), "account_id": "A-1", "amount": amt, "card_id": "K-1",
            "merchant": {"id": "M", "category": "GROCERY", "country": "BD"}, "entry_mode": "POS"}),
            )
        };
        n.process(card(9, 16, 50));
        let (_, b10) = n.process(card(10, 18, 80));
        let f10 = &b10["facts"];
        assert_eq!(
            (
                f10["f.card_30m"].clone(),
                f10["f.card_max_120m"].clone(),
                f10["f.card_max_30m"].clone(),
                f10["f.small_card_10m"].clone(),
                f10["f.card_cnt_5m"].clone()
            ),
            (json!(1), json!(80), json!(50), json!(1), json!(1)),
            "card features {f10}"
        );
        assert_eq!(
            f10["txn.geo_is_home"],
            Value::Null,
            "card payment has no geo"
        );
        assert_eq!(f10["counterparty.is_new"], Value::Null);
        n.process(ev(11, "MFS_CASHOUT", 20, json!({"customer": c1, "account_id": "A-1", "amount": 1000, "agent_id": "AG-1", "geo": "Dhaka", "memo": "cash"})));
        let tr = |s, m, acct: &str, c: &str, amt: i64, memo: Value| {
            ev(
                s,
                "TRANSFER",
                m,
                json!({"customer": cust(c), "account_id": acct, "amount": amt, "rail": "NPSB",
            "device_id": "D-1", "geo": "Dhaka", "counterparty": {"account_id": "X-5", "bank": "b", "name": "n", "first_seen": null}, "memo": memo}),
            )
        };
        n.process(tr(12, 25, "A-2", "C-2", 12000, Value::Null));
        let (_, b) = n.process(tr(13, 30, "A-1", "C-1", 15000, json!("Gift")));
        let f = &b["facts"];
        let want = json!({
            "f.failed_logins_45m": 2, "f.failed_logins_20m": 0, "f.failed_25m": 1, "f.mins_since_fail": 25, "f.mins_since_login": 20,
            "f.mins_since_reset": 18, "f.last_reset_method": "SMS_OTP", "f.mins_since_device_change": 17, "f.new_device": "D-9",
            "f.mins_since_sim_swap": 16, "counterparty.mins_since_beneficiary_add": 15, "counterparty.is_new": true,
            "counterparty.first_seen_days": null, "f.devices_60m": 2, "f.dev_fail_30m": 1, "f.dev_people_60m": 2, "f.dev_big_60m": 1,
            "f.out_count_10m": 1, "f.out_count_15m": 3, "f.out_cnt_60m": 3, "f.out_sum_30m": 1130, "f.out_sum_30m_inc": 16130,
            "f.mins_since_out": 10, "f.cashouts_10m": 1, "f.cash_count_60m": 1, "f.cash_max_45m": 1000, "f.agents_90m": 1, "f.card_30m": null,
            "f.card_max_120m": null, "f.last_memo": null, "f.last_out_memo": "cash", "f.cp_senders_30m": 2, "f.payers_60m": 1, "f.senders_15m": 2,
            "f.cust_amt_60m": 0, "f.out_new_sum_90m": 0, "f.tr_max_60m": null, "txn.hour": 22, "txn.geo_is_home": false,
            "txn.amount_pct_of_monthly_avg": 50, "account.balance": 98870, "counterparty.confirmed_fraud": false, "f.bills_20m": 0,
            "f.small_card_10m": null, "f.card_max_30m": null, "f.card_cnt_5m": null, "unknown.risk": null, "f.failed_logins_50m": null
        });
        let mut bad = vec![];
        for (k, v) in want.as_object().unwrap() {
            if &f[k] != v {
                bad.push(format!("{k}: want {v} got {}", f[k]));
            }
        }
        assert!(bad.is_empty(), "{}", bad.join("\n"));
        assert_eq!(
            f.as_object().unwrap().len(),
            want.as_object().unwrap().len()
        );
        // HOLD reserved the amount
        assert_eq!(b["balance_after"], json!(98870 - 15000));
    }
}
