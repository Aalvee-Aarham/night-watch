#!/usr/bin/env python3
"""Source of truth for tests/rules_corpus.jsonl (issue #2). Run: python3 tools/build_corpus.py

Each entry: the expected rule written first (L/ALL/ANY/NOT), then the text speaking it the way
Rule Language §1.7 says the desk speaks. Structural tags (ops, depth, fact kinds, outcome shape)
are derived from the tree and text so they can't drift; hand tags mark what the wording tests.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from compile_eval import BUILTINS, EVENT_FIELDS, FEATURES, depth, groups, leaves  # noqa: E402

OUT = "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"
OUT1 = "outgoing payment (a transfer, MFS cash-out, card payment or bill payment)"


def L(fact, op, value=None):
    return {"fact": fact, "op": op, "value": value}


def ALL(*c):
    return {"all": list(c)}


def ANY(*c):
    return {"any": list(c)}


def NOT(c):
    return {"not": c}


ATO, MULE, SES = "ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM"
CT, DR, NONE = "CARD_TESTING", "DORMANT_REACTIVATION", "NONE"
ROWS = []


def R(text, when, decision, reason, stop, freeze=False, tags=()):
    ROWS.append((text, when, decision, reason, stop, freeze, list(tags)))


# =========================== A. Official examples (Rule Language §1.7) ===========================
ATO02 = ALL(L("f.mins_since_sim_swap", "lte", 60), L("counterparty.is_new", "eq", True),
            ANY(L("event.amount", "gte", 50000), L("f.out_count_10m", "gte", 1)))
R("If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.",
  ATO02, "DECLINE", ATO, True, True, ["official"])
R("Decline it as an account takeover and freeze the account when three things come together: the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, don't check any further rules.",
  ATO02, "DECLINE", ATO, True, True, ["official"])
R("If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
  ALL(L("f.failed_logins_45m", "gte", 2), L("f.mins_since_sim_swap", "lte", 60)), "HOLD", ATO, False, False, ["official"])

# =========================== B. Features ===========================
# Outgoing-payment counts: 10/15/20/25/30 -> f.out_count_{N}m, 60 -> f.out_cnt_60m
R(f"If the account has made 3 or more {OUT} in the 15 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.out_count_15m", "gte", 3), "HOLD", MULE, False, tags=["window"])
R(f"Hold it for the analysts as mule activity and keep checking the rest when the number of {OUT} from the same account in the 20 minutes before this one is more than 4.",
  L("f.out_count_20m", "gt", 4), "HOLD", MULE, False, tags=["window"])
R(f"If the same account already made at least 2 {OUT} in the 25 minutes before this one, and the amount is 20000 Taka or more, decline it as an account takeover, and don't check any further rules.",
  ALL(L("f.out_count_25m", "gte", 2), L("event.amount", "gte", 20000)), "DECLINE", ATO, True, tags=["window"])
R(f"Decline it as a dormant reactivation and freeze the account when both of these hold: the account made less than 1 {OUT1} in the 30 minutes before this one, and the customer was last active 365 days or more before tonight. Once that matches, don't check any further rules.",
  ALL(L("f.out_count_30m", "lt", 1), L("event.customer.last_active_days", "gte", 365)), "DECLINE", DR, True, True, ["window"])
R(f"If the number of {OUT} from the same account in the 60 minutes before this one is 6 or more, hold it for the analysts as mule activity and keep checking the rest.",
  L("f.out_cnt_60m", "gte", 6), "HOLD", MULE, False, tags=["window", "window_collision"])
R(f"If the account made more than 2 {OUT} in the 10 minutes before this one, and it's an MFS cash-out, then decline it as mule activity and keep checking the rest.",
  ALL(L("f.out_count_10m", "gt", 2), L("event.type", "eq", "MFS_CASHOUT")), "DECLINE", MULE, False, tags=["window", "enum"])
R(f"Approve it with no fraud reason, and keep checking the rest, if the account made no more than 1 {OUT1} in the 60 minutes before this one.",
  L("f.out_cnt_60m", "lte", 1), "APPROVE", NONE, False, tags=["window", "window_collision"])
R(f"If the account made 5 or more {OUT} in the 25 minutes before this one, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("f.out_count_25m", "gte", 5), "DECLINE", MULE, True, True, ["window"])
R(f"When the account made at least 4 {OUT} in the 20 minutes before this one and what the customer could still spend from the account just before this event is less than 1000 Taka, hold it for the analysts as an account takeover. Keep checking the rest.",
  ALL(L("f.out_count_20m", "gte", 4), L("account.balance", "lt", 1000)), "HOLD", ATO, False, tags=["window"])
R(f"Hold it for the analysts as card testing when three things come together: it's a card payment, the card was used online, and the account made 2 or more {OUT} in the 30 minutes before this one. Keep checking the rest.",
  ALL(L("event.type", "eq", "CARD_TXN"), L("event.entry_mode", "eq", "ONLINE"), L("f.out_count_30m", "gte", 2)), "HOLD", CT, False, tags=["window", "enum"])
R(f"If either the account made 8 or more {OUT} in the 15 minutes before this one or it made 5 or more {OUT} in the 10 minutes before this one, decline it as mule activity and don't check any further rules.",
  ANY(L("f.out_count_15m", "gte", 8), L("f.out_count_10m", "gte", 5)), "DECLINE", MULE, True, tags=["window"])
R(f"Decline it as an account takeover, and don't check any further rules, if the account made 3 or more {OUT} in the 30 minutes before this one and the customer's latest device change was 20 minutes ago or less.",
  ALL(L("f.out_count_30m", "gte", 3), L("f.mins_since_device_change", "lte", 20)), "DECLINE", ATO, True, tags=["window"])
R(f"If the number of {OUT} from the same account in the 15 minutes before this one is less than 2, approve it with no fraud reason and keep checking the rest.",
  L("f.out_count_15m", "lt", 2), "APPROVE", NONE, False, tags=["window"])
R(f"Hold it for the analysts as mule activity when the account made 4 or more {OUT} in the 60 minutes before this one and it's sent by BEFTN. Keep checking the rest.",
  ALL(L("f.out_cnt_60m", "gte", 4), L("event.rail", "eq", "BEFTN")), "HOLD", MULE, False, tags=["window", "window_collision", "enum"])

# Outgoing-payment sums: 15/30/60/90 -> f.out_sum_{N}m; 30 including this one -> f.out_sum_30m_inc
R(f"If the total amount of {OUT} from the same account in the 15 minutes before this one is 100000 Taka or more, hold it for the analysts as an account takeover, and keep checking the rest.",
  L("f.out_sum_15m", "gte", 100000), "HOLD", ATO, False, tags=["window"])
R(f"Decline it as mule activity and don't check any further rules when the sum of the amounts of the {OUT} from this account in the 30 minutes before this one, not counting this one, is more than 250000 Taka.",
  L("f.out_sum_30m", "gt", 250000), "DECLINE", MULE, True, tags=["window", "include_flag"])
R(f"If the sum of the amounts of the {OUT} from this account in the 30 minutes before this one, counting this payment too, is 300000 Taka or more, decline it as an account takeover and freeze the account, and don't check any further rules.",
  L("f.out_sum_30m_inc", "gte", 300000), "DECLINE", ATO, True, True, ["window", "include_flag"])
R(f"If the total of the {OUT} from the same account in the 60 minutes before this one is at least 500000 Taka, and this payment is sent by RTGS, hold it for the analysts as mule activity and keep checking the rest.",
  ALL(L("f.out_sum_60m", "gte", 500000), L("event.rail", "eq", "RTGS")), "HOLD", MULE, False, tags=["window", "enum"])
R(f"Hold it for the analysts with no fraud reason and keep checking the rest if the total amount of {OUT} from the same account in the 90 minutes before this one is more than 1000000 Taka.",
  L("f.out_sum_90m", "gt", 1000000), "HOLD", NONE, False, tags=["window"])
R(f"If the total of the {OUT} from the account in the 30 minutes before this one, including this one, is less than 500 Taka, approve it with no fraud reason and keep checking the rest.",
  L("f.out_sum_30m_inc", "lt", 500), "APPROVE", NONE, False, tags=["window", "include_flag"])
R(f"If the total amount of {OUT} from the same account in the 90 minutes before this one is 5000000000 Taka or more, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("f.out_sum_90m", "gte", 5000000000), "DECLINE", MULE, True, True, ["window"])
R(f"Decline it as an account takeover and keep checking the rest when either the total of the {OUT} from the same account in the 15 minutes before this one is more than 80000 Taka or the total of the {OUT} from the same account in the 60 minutes before this one is more than 200000 Taka.",
  ANY(L("f.out_sum_15m", "gt", 80000), L("f.out_sum_60m", "gt", 200000)), "DECLINE", ATO, False, tags=["window"])
R(f"Hold it for the analysts as mule activity, and keep checking the rest, when the total of the {OUT} from the same account in the 30 minutes before this one is 150000 Taka or more and the total of the {OUT} from the same account in the 30 minutes before this one, counting this one too, is 200000 Taka or more.",
  ALL(L("f.out_sum_30m", "gte", 150000), L("f.out_sum_30m_inc", "gte", 200000)), "HOLD", MULE, False, tags=["window", "include_flag", "window_collision"])
R(f"If the total amount of {OUT} from the same account in the 60 minutes before this one is no more than 0 Taka, and the customer was last active 400 days or more before tonight, decline it as a dormant reactivation and don't check any further rules.",
  ALL(L("f.out_sum_60m", "lte", 0), L("event.customer.last_active_days", "gte", 400)), "DECLINE", DR, True, tags=["window"])
R(f"If the total amount of {OUT} from the same account in the 90 minutes before this one is at least 300000 Taka, hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("f.out_sum_90m", "gte", 300000), "HOLD", SES, False, tags=["window"])
R(f"Decline it as an account takeover and don't check any further rules if the total of the {OUT} from the same account in the 15 minutes before this one is more than 40000 Taka and the customer's latest password reset was 10 minutes ago or less.",
  ALL(L("f.out_sum_15m", "gt", 40000), L("f.mins_since_reset", "lte", 10)), "DECLINE", ATO, True, tags=["window"])

# Failed logins: 20/30/45/60 -> f.failed_logins_{N}m, 25 -> f.failed_25m, device -> f.dev_fail_30m
R("If the customer failed to log in 3 or more times in the 20 minutes before this event, hold it for the analysts as an account takeover, and keep checking the rest.",
  L("f.failed_logins_20m", "gte", 3), "HOLD", ATO, False, tags=["window"])
R("Decline it as an account takeover and don't check any further rules when the number of failed logins by this customer in the 30 minutes before this event is more than 5.",
  L("f.failed_logins_30m", "gt", 5), "DECLINE", ATO, True, tags=["window"])
R("If the customer has failed to log in at least 4 times in the 60 minutes before this event, and the hour a clock in Dhaka showed when this happened is 2 or less, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("f.failed_logins_60m", "gte", 4), L("txn.hour", "lte", 2)), "HOLD", ATO, False, tags=["window"])
R("If the customer failed to log in 2 or more times in the 25 minutes before this event, decline it as an account takeover, and keep checking the rest.",
  L("f.failed_25m", "gte", 2), "DECLINE", ATO, False, tags=["window", "window_collision"])
R("Hold it for the analysts as an account takeover when the customer failed to log in more than 1 time in the 45 minutes before this event and their latest password reset was 30 minutes ago or less. Keep checking the rest.",
  ALL(L("f.failed_logins_45m", "gt", 1), L("f.mins_since_reset", "lte", 30)), "HOLD", ATO, False, tags=["window"])
R("If either the customer failed to log in 5 or more times in the 25 minutes before this event or they failed to log in 3 or more times in the 20 minutes before this event, then hold it for the analysts as an account takeover, and keep checking the rest.",
  ANY(L("f.failed_25m", "gte", 5), L("f.failed_logins_20m", "gte", 3)), "HOLD", ATO, False, tags=["window", "window_collision"])
R("If the device used for this event had 3 or more failed logins in the 30 minutes before this event, decline it as an account takeover and don't check any further rules.",
  L("f.dev_fail_30m", "gte", 3), "DECLINE", ATO, True, tags=["window"])
R("Decline it as an account takeover, freeze the account, and don't check any further rules when both the number of failed logins from the same device in the 30 minutes before this event is 2 or more and the customer's latest successful login was 5 minutes ago or less.",
  ALL(L("f.dev_fail_30m", "gte", 2), L("f.mins_since_login", "lte", 5)), "DECLINE", ATO, True, True, ["window"])
R("If the number of failed logins from the same device in the 30 minutes before this event is at least 1, and the number of times the customer failed to log in during the 30 minutes before this event is 4 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("f.dev_fail_30m", "gte", 1), L("f.failed_logins_30m", "gte", 4)), "HOLD", ATO, False, tags=["window", "window_collision"])
R("If the customer failed to log in 6 or more times in the 60 minutes before this event, decline it as an account takeover and keep checking the rest.",
  L("f.failed_logins_60m", "gte", 6), "DECLINE", ATO, False, tags=["window"])
R("Hold it for the analysts as an account takeover and keep checking the rest if the customer failed to log in 3 or more times in the 25 minutes before this event and the amount is 10000 Taka or more.",
  ALL(L("f.failed_25m", "gte", 3), L("event.amount", "gte", 10000)), "HOLD", ATO, False, tags=["window", "window_collision"])
R("If the customer failed to log in more than 2 times in the 20 minutes before this event, decline it as an account takeover. Don't check any further rules.",
  L("f.failed_logins_20m", "gt", 2), "DECLINE", ATO, True, tags=["window"])
R("If the customer failed to log in 2 or more times in the 30 minutes before this event, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.failed_logins_30m", "gte", 2), "HOLD", ATO, False, tags=["window"])
R("Decline it as an account takeover and keep checking the rest when the customer failed to log in 3 or more times in the 45 minutes before this event.",
  L("f.failed_logins_45m", "gte", 3), "DECLINE", ATO, False, tags=["window"])

# Card payments of the same card: 5 cnt, 10 count, 15 txn, 30 card; small (<=100) 10; max 30 (excl) / 120 (incl)
R("If the same card was used for 3 or more card payments in the 5 minutes before this one, decline it as card testing and don't check any further rules.",
  L("f.card_cnt_5m", "gte", 3), "DECLINE", CT, True, tags=["window"])
R("Hold it for the analysts as card testing and keep checking the rest when the number of card payments with the same card in the 10 minutes before this one is more than 4.",
  L("f.card_count_10m", "gt", 4), "HOLD", CT, False, tags=["window"])
R("If the card made at least 6 card payments in the 15 minutes before this one, and the card was used online, decline it as card testing, and don't check any further rules.",
  ALL(L("f.card_txn_15m", "gte", 6), L("event.entry_mode", "eq", "ONLINE")), "DECLINE", CT, True, tags=["window", "enum"])
R("If the number of card payments with the same card in the 30 minutes before this one is 10 or more, hold it for the analysts as card testing, and keep checking the rest.",
  L("f.card_30m", "gte", 10), "HOLD", CT, False, tags=["window"])
R("Decline it as card testing and freeze the account when three things come together: it's a card payment, the same card made 3 or more card payments of 100 Taka or less each in the 10 minutes before this one, and the amount is 5000 Taka or more. Once that matches, don't check any further rules.",
  ALL(L("event.type", "eq", "CARD_TXN"), L("f.small_card_10m", "gte", 3), L("event.amount", "gte", 5000)), "DECLINE", CT, True, True, ["window", "enum"])
R("If the largest card payment with the same card in the 30 minutes before this one, not counting this one, is 100 Taka or less, and the amount is 20000 Taka or more, decline it as card testing and don't check any further rules.",
  ALL(L("f.card_max_30m", "lte", 100), L("event.amount", "gte", 20000)), "DECLINE", CT, True, tags=["window", "include_flag"])
R("If the largest card payment with the same card in the 120 minutes before this one, counting this one too, is 50000 Taka or more, hold it for the analysts as card testing and keep checking the rest.",
  L("f.card_max_120m", "gte", 50000), "HOLD", CT, False, tags=["window", "include_flag"])
R("If the largest amount among the card payments with the same card in the 30 minutes before this one is missing or null, and the amount is 30000 Taka or more, hold it for the analysts as card testing and keep checking the rest.",
  ALL(L("f.card_max_30m", "is_missing"), L("event.amount", "gte", 30000)), "HOLD", CT, False, tags=["window"])
R("Decline it as card testing and keep checking the rest if the same card made 2 or more card payments in the 5 minutes before this one and 5 or more card payments in the 15 minutes before this one.",
  ALL(L("f.card_cnt_5m", "gte", 2), L("f.card_txn_15m", "gte", 5)), "DECLINE", CT, False, tags=["window"])
R("If either the same card made more than 3 card payments of 100 Taka or less each in the 10 minutes before this one, or it made 8 or more card payments in the 10 minutes before this one, hold it for the analysts as card testing and keep checking the rest.",
  ANY(L("f.small_card_10m", "gt", 3), L("f.card_count_10m", "gte", 8)), "HOLD", CT, False, tags=["window", "window_collision"])
R("If the largest card payment with the same card in the 120 minutes before this one, including this one, is less than 200 Taka, and the merchant sells \"DIGITAL_GOODS\", hold it for the analysts as card testing and keep checking the rest.",
  ALL(L("f.card_max_120m", "lt", 200), L("event.merchant.category", "eq", "DIGITAL_GOODS")), "HOLD", CT, False, tags=["window", "include_flag"])
R("Hold it for the analysts as card testing when the number of card payments with the same card in the 30 minutes before this one is 5 or more and the merchant's country is none of these: \"BD\". Keep checking the rest.",
  ALL(L("f.card_30m", "gte", 5), L("event.merchant.country", "not_in", ["BD"])), "HOLD", CT, False, tags=["window"])
R("If the card was used for at least 2 card payments in the 5 minutes before this one, decline it as card testing, freeze the account, and don't check any further rules.",
  L("f.card_cnt_5m", "gte", 2), "DECLINE", CT, True, True, ["window"])
R("If the card made 3 or more card payments in the 15 minutes before this one, hold it for the analysts as card testing and keep checking the rest.",
  L("f.card_txn_15m", "gte", 3), "HOLD", CT, False, tags=["window"])
R("Decline it as card testing and keep checking the rest when the same card made at least 6 card payments in the 10 minutes before this one.",
  L("f.card_count_10m", "gte", 6), "DECLINE", CT, False, tags=["window"])
R("If the same card made at least 20 card payments in the 30 minutes before this one, decline it as card testing and don't check any further rules.",
  L("f.card_30m", "gte", 20), "DECLINE", CT, True, tags=["window"])
R("If the same card made 2 or more card payments of 100 Taka or less each in the 10 minutes before this one, hold it for the analysts as card testing and keep checking the rest.",
  L("f.small_card_10m", "gte", 2), "HOLD", CT, False, tags=["window"])
R("Hold it for the analysts as card testing, and keep checking the rest, if the largest card payment with the same card in the 30 minutes before this one is more than 40000 Taka.",
  L("f.card_max_30m", "gt", 40000), "HOLD", CT, False, tags=["window"])
R("If the largest card payment with the same card in the 120 minutes before this one, counting this one too, is 90000 Taka or more, decline it as card testing and keep checking the rest.",
  L("f.card_max_120m", "gte", 90000), "DECLINE", CT, False, tags=["window", "include_flag"])

# MFS cash-outs
R("If the account made 2 or more MFS cash-outs in the 10 minutes before this one, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.cashouts_10m", "gte", 2), "HOLD", MULE, False, tags=["window"])
R("Decline it as mule activity and don't check any further rules when the customer made more than 4 MFS cash-outs in the 60 minutes before this one.",
  L("f.cash_count_60m", "gt", 4), "DECLINE", MULE, True, tags=["window"])
R("If the largest MFS cash-out from the same account in the 45 minutes before this one is 25000 Taka or more, and the amount is 25000 Taka or more, hold it for the analysts as mule activity and keep checking the rest.",
  ALL(L("f.cash_max_45m", "gte", 25000), L("event.amount", "gte", 25000)), "HOLD", MULE, False, tags=["window"])
R("If the number of different MFS agents among the MFS cash-outs from the same account in the 90 minutes before this one, counting this one too, is 3 or more, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("f.agents_90m", "gte", 3), "DECLINE", MULE, True, True, ["window", "include_flag"])
R("Hold it for the analysts as mule activity when it's an MFS cash-out and the memo contains any of these, ignoring case: \"bkash\", \"বিকাশ\", \"cash koro\". Keep checking the rest.",
  ALL(L("event.type", "eq", "MFS_CASHOUT"), L("event.memo", "contains_any", ["bkash", "বিকাশ", "cash koro"])), "HOLD", MULE, False, tags=["enum", "bangla"])
R("If the account made 3 or more MFS cash-outs in the 10 minutes before this one and the customer made 5 or more MFS cash-outs in the 60 minutes before this one, decline it as mule activity and don't check any further rules.",
  ALL(L("f.cashouts_10m", "gte", 3), L("f.cash_count_60m", "gte", 5)), "DECLINE", MULE, True, tags=["window"])
R("If the largest MFS cash-out from the same account in the 45 minutes before this one is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("f.cash_max_45m", "is_missing"), "APPROVE", NONE, False, tags=["window"])
R("Hold it for the analysts as mule activity and keep checking the rest if the number of different MFS agents among the MFS cash-outs from the same account in the 90 minutes before this one, including this one, is more than 2 and whether this event was made in the customer's usual city or district is false.",
  ALL(L("f.agents_90m", "gt", 2), L("txn.geo_is_home", "eq", False)), "HOLD", MULE, False, tags=["window", "include_flag"])
R("If the customer made 2 or more MFS cash-outs in the 60 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.",
  L("f.cash_count_60m", "gte", 2), "HOLD", MULE, False, tags=["window"])
R("Decline it as mule activity and keep checking the rest when the account made more than 4 MFS cash-outs in the 10 minutes before this one.",
  L("f.cashouts_10m", "gt", 4), "DECLINE", MULE, False, tags=["window"])
R("If the largest MFS cash-out from the same account in the 45 minutes before this one is less than 1000 Taka and the amount is 40000 Taka or more, decline it as mule activity and don't check any further rules.",
  ALL(L("f.cash_max_45m", "lt", 1000), L("event.amount", "gte", 40000)), "DECLINE", MULE, True, tags=["window"])
R("If the number of different MFS agents among the MFS cash-outs from the same account in the 90 minutes before this one, counting this one too, is at least 4, hold it for the analysts as mule activity and keep checking the rest.",
  L("f.agents_90m", "gte", 4), "HOLD", MULE, False, tags=["window", "include_flag"])

# Payees and senders: 15 (incl), 30 (incl), 60 senders_to_cp (incl), 60 payers (excl)
R("If the number of different accounts that sent transfers to the same payee account in the 30 minutes before this one, including this transfer, is 4 or more, hold it for the analysts as mule activity and keep checking the rest.",
  L("f.cp_senders_30m", "gte", 4), "HOLD", MULE, False, tags=["window", "include_flag"])
R("Decline it as mule activity, freeze the account, and don't check any further rules when the number of different sending accounts among the transfers to the same payee account in the 15 minutes before this one, counting this one too, is at least 3.",
  L("f.senders_15m", "gte", 3), "DECLINE", MULE, True, True, ["window", "include_flag"])
R("If the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, counting this transfer too, is more than 5, hold it for the analysts as mule activity, and keep checking the rest.",
  L("f.senders_to_cp_60m", "gt", 5), "HOLD", MULE, False, tags=["window", "include_flag", "window_collision"])
R("If the number of different accounts that sent earlier transfers to the same payee account in the 60 minutes before this one, not counting this one, is 5 or more, decline it as mule activity and don't check any further rules.",
  L("f.payers_60m", "gte", 5), "DECLINE", MULE, True, tags=["window", "include_flag", "window_collision"])
R("Hold it for the analysts as mule activity and keep checking the rest if both the number of different sending accounts among the transfers to the same payee account in the 60 minutes before this one, not counting this one, is 3 or more and the number of different sending accounts among the transfers to the same payee account in the 60 minutes before this one, counting this one too, is 4 or more.",
  ALL(L("f.payers_60m", "gte", 3), L("f.senders_to_cp_60m", "gte", 4)), "HOLD", MULE, False, tags=["window", "include_flag", "window_collision"])
R("If the number of different accounts that sent transfers to the same payee account in the 15 minutes before this one, including this one, is 2 or more and it's sent internally, hold it for the analysts as mule activity and keep checking the rest.",
  ALL(L("f.senders_15m", "gte", 2), L("event.rail", "eq", "INTERNAL")), "HOLD", MULE, False, tags=["window", "include_flag", "enum"])
R("Decline it as mule activity and keep checking the rest when the number of different accounts that sent transfers to the same payee account in the 30 minutes before this one, counting this one too, is more than 6.",
  L("f.cp_senders_30m", "gt", 6), "DECLINE", MULE, False, tags=["window", "include_flag"])
R("If the number of different accounts that sent transfers to the same payee account in the 60 minutes before this one, counting this one too, is 3 or more and the payee's bank is \"Eastern Bank\", hold it for the analysts as mule activity and keep checking the rest.",
  ALL(L("f.senders_to_cp_60m", "gte", 3), L("event.counterparty.bank", "eq", "Eastern Bank")), "HOLD", MULE, False, tags=["window", "include_flag"])
R("If the number of different accounts that sent earlier transfers to the same payee account in the 60 minutes before this one, not counting this one, is more than 7, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("f.payers_60m", "gt", 7), "DECLINE", MULE, True, True, ["window", "include_flag"])
R("If the number of different accounts that sent transfers to the same payee account in the 15 minutes before this one, counting this one too, is more than 4, decline it as mule activity and keep checking the rest.",
  L("f.senders_15m", "gt", 4), "DECLINE", MULE, False, tags=["window", "include_flag"])
R("Hold it for the analysts as a social engineering scam when the number of different accounts that sent transfers to the same payee account in the 30 minutes before this one, including this transfer, is 2 or more. Keep checking the rest.",
  L("f.cp_senders_30m", "gte", 2), "HOLD", SES, False, tags=["window", "include_flag"])

# Other per-account / per-device / per-customer features
R("If the largest transfer from the same account in the 60 minutes before this one is 40000 Taka or more, and this payment is sent by NPSB, decline it as an account takeover and don't check any further rules.",
  ALL(L("f.tr_max_60m", "gte", 40000), L("event.rail", "eq", "NPSB")), "DECLINE", ATO, True, tags=["window", "enum"])
R("If the total amount of the earlier transfers from the same account to payees this customer had never paid before, in the 90 minutes before this one, is 100000 Taka or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("f.out_new_sum_90m", "gte", 100000), "HOLD", SES, False, tags=["window"])
R("Hold it for the analysts as an account takeover and keep checking the rest when the total amount of the earlier transfers or logins of the same customer in the 60 minutes before this one is more than 150000 Taka.",
  L("f.cust_amt_60m", "gt", 150000), "HOLD", ATO, False, tags=["window"])
R("If the same device made 2 or more transfers or MFS cash-outs of 10000 Taka or more each in the 60 minutes before this one, decline it as mule activity and don't check any further rules.",
  L("f.dev_big_60m", "gte", 2), "DECLINE", MULE, True, tags=["window"])
R("If the number of different customers among the logins or transfers from the same device in the 60 minutes before this one is 3 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.dev_people_60m", "gte", 3), "HOLD", ATO, False, tags=["window"])
R("Decline it as an account takeover and don't check any further rules if the number of different devices among the customer's logins in the 60 minutes before this one is more than 2.",
  L("f.devices_60m", "gt", 2), "DECLINE", ATO, True, tags=["window"])
R("If the largest transfer from the same account in the 60 minutes before this one is less than 5000 Taka and the amount is 50000 Taka or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
  ALL(L("f.tr_max_60m", "lt", 5000), L("event.amount", "gte", 50000)), "HOLD", SES, False, tags=["window"])
R("If the largest transfer from the same account in the 60 minutes before this one is missing or null, and it's a transfer to a payee this customer has never paid before, hold it for the analysts as a social engineering scam and keep checking the rest.",
  ALL(L("f.tr_max_60m", "is_missing"), L("counterparty.is_new", "eq", True)), "HOLD", SES, False, tags=["window"])
R("Decline it as a social engineering scam and don't check any further rules when the total amount of the earlier transfers from the same account to payees this customer had never paid before, in the 90 minutes before this one, is more than 200000 Taka and the customer is elderly.",
  ALL(L("f.out_new_sum_90m", "gt", 200000), L("event.customer.segment", "eq", "ELDERLY")), "DECLINE", SES, True, tags=["window", "enum"])
R("If the total amount of the earlier transfers from the same account to payees this customer had never paid before, in the 90 minutes before this one, is at least 50000 Taka, decline it as a social engineering scam and keep checking the rest.",
  L("f.out_new_sum_90m", "gte", 50000), "DECLINE", SES, False, tags=["window"])
R("If the total amount of the earlier transfers or logins of the same customer in the 60 minutes before this one is 80000 Taka or more, decline it as an account takeover and keep checking the rest.",
  L("f.cust_amt_60m", "gte", 80000), "DECLINE", ATO, False, tags=["window"])
R("Hold it for the analysts as an account takeover when both the total amount of the earlier transfers or logins of the same customer in the 60 minutes before this one is 20000 Taka or more and the customer logged in from 2 or more different devices in the 60 minutes before this one. Keep checking the rest.",
  ALL(L("f.cust_amt_60m", "gte", 20000), L("f.devices_60m", "gte", 2)), "HOLD", ATO, False, tags=["window"])
R("If the same device made at least 3 transfers or MFS cash-outs of 10000 Taka or more each in the 60 minutes before this one and the number of different customers among the logins or transfers from the same device in the 60 minutes before this one is 2 or more, decline it as mule activity, freeze the account, and don't check any further rules.",
  ALL(L("f.dev_big_60m", "gte", 3), L("f.dev_people_60m", "gte", 2)), "DECLINE", MULE, True, True, ["window"])
R("If the same device made more than 4 transfers or MFS cash-outs of 10000 Taka or more each in the 60 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.",
  L("f.dev_big_60m", "gt", 4), "HOLD", MULE, False, tags=["window"])
R("Decline it as an account takeover and keep checking the rest when the number of different customers among the logins or transfers from the same device in the 60 minutes before this one is more than 4.",
  L("f.dev_people_60m", "gt", 4), "DECLINE", ATO, False, tags=["window"])
R("If the number of different devices among the customer's logins in the 60 minutes before this one is 4 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.devices_60m", "gte", 4), "HOLD", ATO, False, tags=["window"])
R("If the number of bill payments from the same account in the 20 minutes before this one is 3 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.bills_20m", "gte", 3), "HOLD", ATO, False, tags=["window"])
R("Decline it as an account takeover and don't check any further rules when three things come together: it's a bill payment, the bill is for \"ELECTRICITY\", and the account made more than 5 bill payments in the 20 minutes before this one.",
  ALL(L("event.type", "eq", "BILL_PAY"), L("event.biller_category", "eq", "ELECTRICITY"), L("f.bills_20m", "gt", 5)), "DECLINE", ATO, True, tags=["window", "enum"])
R("If the account made at least 2 bill payments in the 20 minutes before this one and it made 4 or more {OUT} in the 20 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.".replace("{OUT}", OUT),
  ALL(L("f.bills_20m", "gte", 2), L("f.out_count_20m", "gte", 4)), "HOLD", MULE, False, tags=["window", "window_collision"])

# Latest-event features (memo, reset method, new device, minutes since)
R("If the memo of the latest earlier transfer from the same account contains any of these, ignoring case: \"lottery\", \"prize\", \"লটারি\", decline it as a social engineering scam and don't check any further rules.",
  L("f.last_memo", "contains_any", ["lottery", "prize", "লটারি"]), "DECLINE", SES, True, tags=["bangla"])
R("If the memo of the latest earlier transfer or MFS cash-out from the same account is missing or null, and the memo of this event is missing or null too, approve it with no fraud reason and keep checking the rest.",
  ALL(L("f.last_out_memo", "is_missing"), L("event.memo", "is_missing")), "APPROVE", NONE, False)
R("If the method of the customer's latest earlier password reset is \"CALL_CENTER\", and that reset was 60 minutes ago or less, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("f.last_reset_method", "eq", "CALL_CENTER"), L("f.mins_since_reset", "lte", 60)), "HOLD", ATO, False)
R("If the new device of the customer's latest earlier device change is one of these: \"D-9a01\", \"D-9a02\", decline it as an account takeover, freeze the account, and don't check any further rules.",
  L("f.new_device", "in", ["D-9a01", "D-9a02"]), "DECLINE", ATO, True, True)
R("If the customer's latest device change was 30 minutes ago or less, and their latest SIM swap was 30 minutes ago or less, decline it as an account takeover and don't check any further rules.",
  ALL(L("f.mins_since_device_change", "lte", 30), L("f.mins_since_sim_swap", "lte", 30)), "DECLINE", ATO, True)
R("Hold it for the analysts as an account takeover and keep checking the rest if the customer's latest failed login was less than 10 minutes ago.",
  L("f.mins_since_fail", "lt", 10), "HOLD", ATO, False)
R("If the customer's latest successful login was more than 720 minutes ago, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.mins_since_login", "gt", 720), "HOLD", ATO, False)
R(f"If the latest earlier {OUT1} from the same account was 1 minute ago or less, decline it as mule activity and keep checking the rest.",
  L("f.mins_since_out", "lte", 1), "DECLINE", MULE, False)
R(f"Decline it as a dormant reactivation, freeze the account, and don't check any further rules when the latest earlier {OUT1} from the same account is missing or null and the customer was last active 180 days or more before tonight.",
  ALL(L("f.mins_since_out", "is_missing"), L("event.customer.last_active_days", "gte", 180)), "DECLINE", DR, True, True)
R("If the memo of the latest earlier transfer or MFS cash-out from the same account contains any of these, ignoring case: \"urgent\", \"jaldi\", \"জরুরি\", hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("f.last_out_memo", "contains_any", ["urgent", "jaldi", "জরুরি"]), "HOLD", SES, False, tags=["bangla"])
R("If the method of the customer's latest earlier password reset is one of these: \"SMS_OTP\", \"EMAIL_LINK\", and the customer's latest device change was 15 minutes ago or less, decline it as an account takeover and don't check any further rules.",
  ALL(L("f.last_reset_method", "in", ["SMS_OTP", "EMAIL_LINK"]), L("f.mins_since_device_change", "lte", 15)), "DECLINE", ATO, True)
R("If the new device of the customer's latest earlier device change is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("f.new_device", "is_missing"), "APPROVE", NONE, False, tags=["default"])
R("Decline it as an account takeover and keep checking the rest when the customer's latest failed login was 2 minutes ago or less and their latest successful login was 1 minute ago or less.",
  ALL(L("f.mins_since_fail", "lte", 2), L("f.mins_since_login", "lte", 1)), "DECLINE", ATO, False)
R("If the memo of the latest earlier transfer from the same account is equal to \"\", hold it for the analysts with no fraud reason and keep checking the rest.",
  L("f.last_memo", "eq", ""), "HOLD", NONE, False)
R("If the memo of the latest earlier transfer or MFS cash-out from the same account is \"Cash\", hold it for the analysts as mule activity and keep checking the rest.",
  L("f.last_out_memo", "eq", "Cash"), "HOLD", MULE, False)
R("If the method of the customer's latest earlier password reset is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("f.last_reset_method", "is_missing"), "APPROVE", NONE, False)
R("If the new device of the customer's latest earlier device change is \"D-ff02\", hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.new_device", "eq", "D-ff02"), "HOLD", ATO, False)
R("If the customer's latest device change was more than 1440 minutes ago, approve it with no fraud reason and keep checking the rest.",
  L("f.mins_since_device_change", "gt", 1440), "APPROVE", NONE, False)
R("If the customer's latest failed login was 5 minutes ago or less, decline it as an account takeover and don't check any further rules.",
  L("f.mins_since_fail", "lte", 5), "DECLINE", ATO, True)
R(f"Hold it for the analysts as mule activity and keep checking the rest when the latest earlier {OUT1} from the same account was less than 3 minutes ago.",
  L("f.mins_since_out", "lt", 3), "HOLD", MULE, False)
R("If the customer's latest password reset was 5 minutes ago or less, decline it as an account takeover and don't check any further rules.",
  L("f.mins_since_reset", "lte", 5), "DECLINE", ATO, True)
R("If the customer's latest SIM swap was 120 minutes ago or less, hold it for the analysts as an account takeover and keep checking the rest.",
  L("f.mins_since_sim_swap", "lte", 120), "HOLD", ATO, False)

R("If the customer failed to log in 10 or more times in the 60 minutes before this event, decline it as an account takeover, freeze the account, and don't check any further rules.",
  L("f.failed_logins_60m", "gte", 10), "DECLINE", ATO, True, True, ["window"])
R(f"Hold it for the analysts as mule activity and keep checking the rest when both the account made 2 or more {OUT} in the 25 minutes before this one and the total of the {OUT} from the same account in the 30 minutes before this one is 60000 Taka or more.",
  ALL(L("f.out_count_25m", "gte", 2), L("f.out_sum_30m", "gte", 60000)), "HOLD", MULE, False, tags=["window"])
R("If the memo of the latest earlier transfer from the same account is missing or null, hold it for the analysts with no fraud reason and keep checking the rest.",
  L("f.last_memo", "is_missing"), "HOLD", NONE, False)

# =========================== C. Built-ins and event fields ===========================
R("If what the customer could still spend from the account just before this event is 500 Taka or less, hold it for the analysts with no fraud reason and keep checking the rest.",
  L("account.balance", "lte", 500), "HOLD", NONE, False)
R("Decline it as an account takeover and don't check any further rules when what the customer could still spend from the account just before this event is 1000000 Taka or more and the amount is 900000 Taka or more.",
  ALL(L("account.balance", "gte", 1000000), L("event.amount", "gte", 900000)), "DECLINE", ATO, True)
R("If the hour a clock in Dhaka showed when this event happened is one of these: 1, 2, 3, 4, hold it for the analysts as an account takeover and keep checking the rest.",
  L("txn.hour", "in", [1, 2, 3, 4]), "HOLD", ATO, False)
R("If the hour a clock in Dhaka showed when this event happened is more than 22, and whether this event was made in the customer's usual city or district is false, decline it as an account takeover and keep checking the rest.",
  ALL(L("txn.hour", "gt", 22), L("txn.geo_is_home", "eq", False)), "DECLINE", ATO, False)
R("If the event was made in the customer's usual city or district, approve it with no fraud reason and keep checking the rest.",
  L("txn.geo_is_home", "eq", True), "APPROVE", NONE, False, tags=["default"])
R("If the amount, as a whole percentage of the customer's average monthly outgoing amount, is 500 or more, hold it for the analysts as an account takeover and keep checking the rest.",
  L("txn.amount_pct_of_monthly_avg", "gte", 500), "HOLD", ATO, False)
R("Decline it as a dormant reactivation and don't check any further rules when the amount as a percentage of the customer's average monthly outgoing amount is more than 1000 and the customer's account was opened 3000 days or more ago.",
  ALL(L("txn.amount_pct_of_monthly_avg", "gt", 1000), L("event.customer.account_age_days", "gte", 3000)), "DECLINE", DR, True)
R("If the amount as a whole percentage of the customer's average monthly outgoing amount is less than 50, approve it with no fraud reason and keep checking the rest.",
  L("txn.amount_pct_of_monthly_avg", "lt", 50), "APPROVE", NONE, False, tags=["default"])
R("If the customer first paid this payee 2 days ago or less, and the amount is 30000 Taka or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
  ALL(L("counterparty.first_seen_days", "lte", 2), L("event.amount", "gte", 30000)), "HOLD", SES, False)
R("If the number of days since the customer first paid this payee, counted on a calendar in Dhaka, is 365 or more, approve it with no fraud reason and keep checking the rest.",
  L("counterparty.first_seen_days", "gte", 365), "APPROVE", NONE, False, tags=["default"])
R("If the number of days since the customer first paid this payee is missing or null, hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("counterparty.first_seen_days", "is_missing"), "HOLD", SES, False)
R("If the bank's analysts have confirmed this payee as a fraudster, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("counterparty.confirmed_fraud", "eq", True), "DECLINE", MULE, True, True)
R("Hold it for the analysts as a social engineering scam and keep checking the rest when both whether the bank's analysts have confirmed this payee as a fraudster is false and the customer is aged 60 or more.",
  ALL(L("counterparty.confirmed_fraud", "eq", False), L("event.customer.age_band", "eq", "60+")), "HOLD", SES, False, tags=["enum"])
R("If whether the bank's analysts have confirmed this payee as a fraudster is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("counterparty.confirmed_fraud", "is_missing"), "APPROVE", NONE, False, tags=["default"])
R("If the customer added this payee as a beneficiary 15 minutes ago or less, and the amount is 20000 Taka or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
  ALL(L("counterparty.mins_since_beneficiary_add", "lte", 15), L("event.amount", "gte", 20000)), "HOLD", SES, False)
R("Decline it as an account takeover and don't check any further rules when the full minutes since the customer last added this payee as a beneficiary are less than 5 and the customer's latest SIM swap was 60 minutes ago or less.",
  ALL(L("counterparty.mins_since_beneficiary_add", "lt", 5), L("f.mins_since_sim_swap", "lte", 60)), "DECLINE", ATO, True)
R("If the number of full minutes since the customer last added this payee as a beneficiary is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("counterparty.mins_since_beneficiary_add", "is_missing"), "APPROVE", NONE, False, tags=["default"])
R("If it's a transfer to a payee the customer has paid before, approve it with no fraud reason and keep checking the rest.",
  L("counterparty.is_new", "eq", False), "APPROVE", NONE, False, tags=["default"])
R("If the date this customer first paid this payee is missing or null, hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("event.counterparty.first_seen", "is_missing"), "HOLD", SES, False)
R("If three things come together: the customer is a student, the amount is 50000 Taka or more, and it's sent by RTGS, decline it as mule activity and don't check any further rules.",
  ALL(L("event.customer.segment", "eq", "STUDENT"), L("event.amount", "gte", 50000), L("event.rail", "eq", "RTGS")), "DECLINE", MULE, True, tags=["enum"])
R("If the customer's segment is one of these: business customers, expat family customers, approve it with no fraud reason and keep checking the rest.",
  L("event.customer.segment", "in", ["BUSINESS", "EXPAT_FAMILY"]), "APPROVE", NONE, False, tags=["enum", "default"])
R("Hold it for the analysts as mule activity and keep checking the rest when the customer is in the 18-25 age band and the customer's account was opened less than 30 days ago.",
  ALL(L("event.customer.age_band", "eq", "18-25"), L("event.customer.account_age_days", "lt", 30)), "HOLD", MULE, False, tags=["enum"])
R("If the customer's age band is none of these: 26-35, 36-45, 46-59, and the customer is salaried, approve it with no fraud reason and keep checking the rest.",
  ALL(L("event.customer.age_band", "not_in", ["26-35", "36-45", "46-59"]), L("event.customer.segment", "eq", "SALARIED")), "APPROVE", NONE, False, tags=["enum", "default"])
R("If the customer's average monthly outgoing amount is 0 Taka and the amount is 10000 Taka or more, hold it for the analysts as a dormant reactivation and keep checking the rest.",
  ALL(L("event.customer.avg_monthly_out", "eq", 0), L("event.amount", "gte", 10000)), "HOLD", DR, False)
R("If this event was made in \"Dhaka\" and the customer's usual city or district is \"Rajshahi\", hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("event.geo", "eq", "Dhaka"), L("event.customer.home_geo", "eq", "Rajshahi")), "HOLD", ATO, False)
R("If the payee's name contains any of these, ignoring case: \"traders\", \"enterprise\", and the payee's account is \"X-771\", decline it as mule activity and don't check any further rules.",
  ALL(L("event.counterparty.name", "contains_any", ["traders", "enterprise"]), L("event.counterparty.account_id", "eq", "X-771")), "DECLINE", MULE, True)
R("If the merchant's country is something other than \"BD\" and the merchant sells \"GROCERY\", hold it for the analysts as card testing and keep checking the rest.",
  ALL(L("event.merchant.country", "neq", "BD"), L("event.merchant.category", "eq", "GROCERY")), "HOLD", CT, False, tags=["neq_vs_not"])
R("If the card used is \"K-4410\" and the merchant is \"M-0091\", decline it as card testing, freeze the account, and don't check any further rules.",
  ALL(L("event.card_id", "eq", "K-4410"), L("event.merchant.id", "eq", "M-0091")), "DECLINE", CT, True, True)
R("If the card was used at a point of sale and the merchant's country is one of these: \"BD\", \"IN\", approve it with no fraud reason and keep checking the rest.",
  ALL(L("event.entry_mode", "eq", "POS"), L("event.merchant.country", "in", ["BD", "IN"])), "APPROVE", NONE, False, tags=["enum", "default"])
R("If the MFS agent who paid the cash out is \"AG-777\", decline it as mule activity and don't check any further rules.",
  L("event.agent_id", "eq", "AG-777"), "DECLINE", MULE, True)
R("If the device used is one of these: \"D-bad1\", \"D-bad2\", \"D-bad3\", decline it as an account takeover, freeze the account, and don't check any further rules.",
  L("event.device_id", "in", ["D-bad1", "D-bad2", "D-bad3"]), "DECLINE", ATO, True, True)
R("If either both it's an incoming remittance and it came from \"MY\", or both it's a salary credit and it was paid by \"Unknown Payroll Ltd\", hold it for the analysts as mule activity and keep checking the rest.",
  ANY(ALL(L("event.type", "eq", "REMITTANCE_IN"), L("event.source_country", "eq", "MY")),
      ALL(L("event.type", "eq", "SALARY_CREDIT"), L("event.source", "eq", "Unknown Payroll Ltd"))), "HOLD", MULE, False, tags=["enum"])
R("If whether the login worked is equal to false and it's a login, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("event.success", "eq", False), L("event.type", "eq", "LOGIN")), "HOLD", ATO, False, tags=["enum"])
R("If the analysts' verdict is fraud and the seq of the earlier event it is about is 5 or less, decline it as mule activity and keep checking the rest.",
  ALL(L("event.verdict", "eq", "FRAUD"), L("event.ref_seq", "lte", 5)), "DECLINE", MULE, False, tags=["enum"])
R("If three things come together: the saved payee's bank is \"City Bank\", the saved payee's name is \"Rakib Traders\", and the account saved as a payee is \"X-900\", hold it for the analysts as mule activity and keep checking the rest.",
  ALL(L("event.beneficiary.bank", "eq", "City Bank"), L("event.beneficiary.name", "eq", "Rakib Traders"), L("event.beneficiary.account_id", "eq", "X-900")), "HOLD", MULE, False)
R("If the device before the change is \"D-0001\" and the device after the change is \"D-0002\", hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("event.old_device_id", "eq", "D-0001"), L("event.new_device_id", "eq", "D-0002")), "HOLD", ATO, False)
R("If the password was reset by \"CALL_CENTER\" and the customer is \"C-113\", decline it as an account takeover and don't check any further rules.",
  ALL(L("event.method", "eq", "CALL_CENTER"), L("event.customer.id", "eq", "C-113")), "DECLINE", ATO, True)
R("If the customer's own account is \"A-113\" and the payee's account is \"A-204\", hold it for the analysts as mule activity and keep checking the rest.",
  ALL(L("event.account_id", "eq", "A-113"), L("event.counterparty.account_id", "eq", "A-204")), "HOLD", MULE, False)

# =========================== D. Operators, types, numbers, empties ===========================
R("If the transfer rail is not equal to RTGS, hold it for the analysts with no fraud reason and keep checking the rest.",
  L("event.rail", "neq", "RTGS"), "HOLD", NONE, False, tags=["enum", "neq_vs_not"])
R("If it is not the case that the transfer rail is RTGS, hold it for the analysts with no fraud reason and keep checking the rest.",
  NOT(L("event.rail", "eq", "RTGS")), "HOLD", NONE, False, tags=["enum", "neq_vs_not"])
R("If it is not the case that the merchant's country is \"BD\", and the merchant sells \"GROCERY\", hold it for the analysts as card testing and keep checking the rest.",
  ALL(NOT(L("event.merchant.country", "eq", "BD")), L("event.merchant.category", "eq", "GROCERY")), "HOLD", CT, False, tags=["neq_vs_not"])
R("If the merchant's country is none of these: \"BD\", \"IN\", decline it as card testing and keep checking the rest.",
  L("event.merchant.country", "not_in", ["BD", "IN"]), "DECLINE", CT, False, tags=["neq_vs_not"])
R("If it is not the case that the merchant's country is one of these: \"BD\", \"IN\", decline it as card testing and keep checking the rest.",
  NOT(L("event.merchant.country", "in", ["BD", "IN"])), "DECLINE", CT, False, tags=["neq_vs_not"])
R("Hold it for the analysts as a social engineering scam and keep checking the rest when it is not the case that both the customer is elderly and the amount is less than 10000 Taka.",
  NOT(ALL(L("event.customer.segment", "eq", "ELDERLY"), L("event.amount", "lt", 10000))), "HOLD", SES, False, tags=["enum"])
R("If the memo is something other than \"salary\", and it is not the case that either the customer is salaried or the customer is a business customer, hold it for the analysts as mule activity and keep checking the rest.",
  ALL(L("event.memo", "neq", "salary"), NOT(ANY(L("event.customer.segment", "eq", "SALARIED"), L("event.customer.segment", "eq", "BUSINESS")))), "HOLD", MULE, False, tags=["enum", "neq_vs_not"])
R("If whether the payee is new equals the number 1, decline it as an account takeover and don't check any further rules.",
  L("counterparty.is_new", "eq", 1), "DECLINE", ATO, True, tags=["type_named"])
R("If the amount is equal to the string \"7000\", hold it for the analysts as card testing and keep checking the rest.",
  L("event.amount", "eq", "7000"), "HOLD", CT, False, tags=["type_named"])
R("If whether the login worked is equal to the string \"false\", hold it for the analysts as an account takeover and keep checking the rest.",
  L("event.success", "eq", "false"), "HOLD", ATO, False, tags=["type_named"])
R("If the hour a clock in Dhaka showed when this event happened is one of these: the string \"2\", the string \"3\", decline it as an account takeover and keep checking the rest.",
  L("txn.hour", "in", ["2", "3"]), "DECLINE", ATO, False, tags=["type_named"])
R("If the merchant's country is the number 50, decline it as card testing and keep checking the rest.",
  L("event.merchant.country", "eq", 50), "DECLINE", CT, False, tags=["type_named"])
R("If whether the bank's analysts have confirmed this payee as a fraudster is not equal to the number 0, hold it for the analysts as mule activity and keep checking the rest.",
  L("counterparty.confirmed_fraud", "neq", 0), "HOLD", MULE, False, tags=["type_named"])
R(f"If the latest earlier {OUT1} from the same account was more than -5 minutes ago, approve it with no fraud reason and keep checking the rest.",
  L("f.mins_since_out", "gt", -5), "APPROVE", NONE, False, tags=["default"])
R("If what the customer could still spend from the account just before this event is less than -1 Taka, decline it with no fraud reason and don't check any further rules.",
  L("account.balance", "lt", -1), "DECLINE", NONE, True)
R("If the hour a clock in Dhaka showed when this event happened is -5 or more and the amount is 9007199254740993 Taka or less, approve it with no fraud reason and keep checking the rest.",
  ALL(L("txn.hour", "gte", -5), L("event.amount", "lte", 9007199254740993)), "APPROVE", NONE, False, tags=["default"])
R("If the amount is 4294967296 Taka or more, decline it as mule activity, freeze the account, and don't check any further rules.",
  L("event.amount", "gte", 4294967296), "DECLINE", MULE, True, True)
R("If the amount is equal to 7000000000 Taka, hold it for the analysts as mule activity and keep checking the rest.",
  L("event.amount", "eq", 7000000000), "HOLD", MULE, False)
R("If the transfer rail is one of an empty list of values, which is never true, decline it as mule activity and don't check any further rules.",
  L("event.rail", "in", []), "DECLINE", MULE, True, tags=["empty_in"])
R("If either the payee's bank is one of an empty list of values, which is never true, or the amount is 100000 Taka or more, hold it for the analysts as mule activity and keep checking the rest.",
  ANY(L("event.counterparty.bank", "in", []), L("event.amount", "gte", 100000)), "HOLD", MULE, False, tags=["empty_in"])
R("If both the customer's segment is one of an empty list of values, which is never true, and the amount is 1 Taka or more, decline it as an account takeover and keep checking the rest.",
  ALL(L("event.customer.segment", "in", []), L("event.amount", "gte", 1)), "DECLINE", ATO, False, tags=["empty_in"])
R("If all of an empty list of conditions are met, which is always true, approve it with no fraud reason and keep checking the rest.",
  ALL(), "APPROVE", NONE, False, tags=["empty_all", "default"])
R("Hold it for the analysts with no fraud reason and don't check any further rules when either all of an empty list of conditions are met, which is always true, or the amount is 5 Taka or less.",
  ANY(ALL(), L("event.amount", "lte", 5)), "HOLD", NONE, True, tags=["empty_all"])
R("If the amount is 1000 Taka or more and all of an empty list of conditions are met, which is always true, decline it with no fraud reason and keep checking the rest.",
  ALL(L("event.amount", "gte", 1000), ALL()), "DECLINE", NONE, False, tags=["empty_all"])
R("If any one of an empty list of conditions is met, which is never true, decline it as an account takeover and don't check any further rules.",
  ANY(), "DECLINE", ATO, True, tags=["empty_any"])
R("If the merchant's country is none of an empty list of values, which is always true, approve it with no fraud reason and keep checking the rest.",
  L("event.merchant.country", "not_in", []), "APPROVE", NONE, False, tags=["empty_not_in", "default"])
R("If the memo contains any of an empty list of values, ignoring case, which is never true, hold it for the analysts as a social engineering scam and keep checking the rest.",
  L("event.memo", "contains_any", []), "HOLD", SES, False, tags=["empty_contains"])
R("If the memo contains any of these, ignoring case: \"\", hold it for the analysts with no fraud reason and keep checking the rest.",
  L("event.memo", "contains_any", [""]), "HOLD", NONE, False)
R("If the memo contains any of these, ignoring case: \"taka pathao\", \"টাকা পাঠাও\", \"OTP\", \"ওটিপি\", and the customer is elderly, decline it as a social engineering scam and don't check any further rules.",
  ALL(L("event.memo", "contains_any", ["taka pathao", "টাকা পাঠাও", "OTP", "ওটিপি"]), L("event.customer.segment", "eq", "ELDERLY")), "DECLINE", SES, True, tags=["bangla", "enum"])
R("Hold it for the analysts as a social engineering scam and keep checking the rest when the memo contains any of these, ignoring case: \"police case\", \"পুলিশ\", \"apnar account block\".",
  L("event.memo", "contains_any", ["police case", "পুলিশ", "apnar account block"]), "HOLD", SES, False, tags=["bangla"])
R("If the memo is \"ভাড়া\", approve it with no fraud reason and keep checking the rest.",
  L("event.memo", "eq", "ভাড়া"), "APPROVE", NONE, False, tags=["bangla", "default"])
R("If the memo is missing or null and the amount is 70000 Taka or more, hold it for the analysts as an account takeover and keep checking the rest.",
  ALL(L("event.memo", "is_missing"), L("event.amount", "gte", 70000)), "HOLD", ATO, False)
R("If it is not the case that the memo is missing or null, hold it for the analysts with no fraud reason and keep checking the rest.",
  NOT(L("event.memo", "is_missing")), "HOLD", NONE, False)

# =========================== E. Nesting (2-5 levels) ===========================
R("Decline it as a social engineering scam and don't check any further rules when all of these are true: the customer is elderly, it's a transfer to a payee they have never paid before, and either the memo contains any of these, ignoring case: \"prize\", \"পুরস্কার\", or the amount, as a whole percentage of the customer's average monthly outgoing amount, is 300 or more.",
  ALL(L("event.customer.segment", "eq", "ELDERLY"), L("counterparty.is_new", "eq", True),
      ANY(L("event.memo", "contains_any", ["prize", "পুরস্কার"]), L("txn.amount_pct_of_monthly_avg", "gte", 300))), "DECLINE", SES, True, tags=["enum", "bangla"])
R("Hold it for the analysts as mule activity when any one of these is true: the number of different accounts that sent transfers to the same payee account in the 30 minutes before this one, counting this one too, is 3 or more; both the account made 2 or more MFS cash-outs in the 10 minutes before this one and the amount is 20000 Taka or more; or the bank's analysts have confirmed this payee as a fraudster. Keep checking the rest.",
  ANY(L("f.cp_senders_30m", "gte", 3), ALL(L("f.cashouts_10m", "gte", 2), L("event.amount", "gte", 20000)), L("counterparty.confirmed_fraud", "eq", True)), "HOLD", MULE, False, tags=["window", "include_flag"])
R("If both of these hold: either it's sent by NPSB or it's sent by BEFTN, and either the customer's latest SIM swap was 30 minutes ago or less or the customer's latest device change was 30 minutes ago or less, then decline it as an account takeover and freeze the account, and don't check any further rules.",
  ALL(ANY(L("event.rail", "eq", "NPSB"), L("event.rail", "eq", "BEFTN")), ANY(L("f.mins_since_sim_swap", "lte", 30), L("f.mins_since_device_change", "lte", 30))), "DECLINE", ATO, True, True, ["enum"])
R("Decline it as a dormant reactivation, freeze the account, and don't check any further rules when three things come together: the customer was last active 365 days or more before tonight, the customer's latest password reset was 60 minutes ago or less, and any one of these: the amount as a whole percentage of the customer's average monthly outgoing amount is 200 or more, or both it's sent by RTGS and the payee's bank is \"Eastern Bank\".",
  ALL(L("event.customer.last_active_days", "gte", 365), L("f.mins_since_reset", "lte", 60),
      ANY(L("txn.amount_pct_of_monthly_avg", "gte", 200), ALL(L("event.rail", "eq", "RTGS"), L("event.counterparty.bank", "eq", "Eastern Bank")))), "DECLINE", DR, True, True, ["enum"])
R("If it is not the case that either the event was made in the customer's usual city or district or both the customer's latest successful login was 60 minutes ago or less and the device used is \"D-ff02\", hold it for the analysts as an account takeover and keep checking the rest.",
  NOT(ANY(L("txn.geo_is_home", "eq", True), ALL(L("f.mins_since_login", "lte", 60), L("event.device_id", "eq", "D-ff02")))), "HOLD", ATO, False)
R("Hold it for the analysts as card testing and keep checking the rest when all of these are true: it's a card payment; the card was used online; and any one of these is true: the same card made 3 or more card payments of 100 Taka or less each in the 10 minutes before this one, or both the merchant's country is none of these: \"BD\" and it is not the case that the merchant sells one of these: \"GROCERY\", \"PHARMACY\".",
  ALL(L("event.type", "eq", "CARD_TXN"), L("event.entry_mode", "eq", "ONLINE"),
      ANY(L("f.small_card_10m", "gte", 3), ALL(L("event.merchant.country", "not_in", ["BD"]), NOT(L("event.merchant.category", "in", ["GROCERY", "PHARMACY"]))))), "HOLD", CT, False, tags=["enum", "window"])
R("Decline it as an account takeover and don't check any further rules when all of these are true: it's a transfer to a payee the customer has never paid before, and any one of these is true: the customer's latest SIM swap was 60 minutes ago or less, or all of these are true: the customer's latest device change was 60 minutes ago or less, the customer failed to log in 2 or more times in the 30 minutes before this event, and either it's sent by NPSB or the amount is 50000 Taka or more.",
  ALL(L("counterparty.is_new", "eq", True),
      ANY(L("f.mins_since_sim_swap", "lte", 60),
          ALL(L("f.mins_since_device_change", "lte", 60), L("f.failed_logins_30m", "gte", 2),
              ANY(L("event.rail", "eq", "NPSB"), L("event.amount", "gte", 50000))))), "DECLINE", ATO, True, tags=["enum", "window"])
R("If it is not the case that all of these are true: the customer is salaried, the event was made in the customer's usual city or district, and either the customer has paid this payee before or the amount is 5000 Taka or less, then hold it for the analysts as a social engineering scam. Keep checking the rest.",
  NOT(ALL(L("event.customer.segment", "eq", "SALARIED"), L("txn.geo_is_home", "eq", True),
          ANY(L("counterparty.is_new", "eq", False), L("event.amount", "lte", 5000)))), "HOLD", SES, False, tags=["enum"])
R("Hold it for the analysts as mule activity and keep checking the rest when any one of these is true: both the customer is a student and the customer's account was opened less than 60 days ago; both it's an MFS cash-out and the number of different MFS agents among the MFS cash-outs from the same account in the 90 minutes before this one, counting this one too, is 3 or more; or all of these are true: it's sent internally, the payee's account is one of these: \"A-301\", \"A-302\", and it is not the case that the memo contains any of these, ignoring case: \"rent\", \"ভাড়া\".",
  ANY(ALL(L("event.customer.segment", "eq", "STUDENT"), L("event.customer.account_age_days", "lt", 60)),
      ALL(L("event.type", "eq", "MFS_CASHOUT"), L("f.agents_90m", "gte", 3)),
      ALL(L("event.rail", "eq", "INTERNAL"), L("event.counterparty.account_id", "in", ["A-301", "A-302"]),
          NOT(L("event.memo", "contains_any", ["rent", "ভাড়া"])))), "HOLD", MULE, False, tags=["enum", "bangla", "window", "include_flag"])
R("Decline it as a social engineering scam, freeze the account, and don't check any further rules when all of these are true: the customer is aged 60 or more, and any one of these is true: the memo contains any of these, ignoring case: \"OTP\", or all of these are true: it's a transfer to a payee the customer has never paid before, the customer added this payee as a beneficiary 30 minutes ago or less, and it is not the case that it's sent internally.",
  ALL(L("event.customer.age_band", "eq", "60+"),
      ANY(L("event.memo", "contains_any", ["OTP"]),
          ALL(L("counterparty.is_new", "eq", True), L("counterparty.mins_since_beneficiary_add", "lte", 30),
              NOT(L("event.rail", "eq", "INTERNAL"))))), "DECLINE", SES, True, True, ["enum"])
R("Hold it for the analysts as card testing and keep checking the rest when any one of these is true: the same card made 5 or more card payments in the 10 minutes before this one, or all of these are true: the card was used online, the merchant's country is something other than \"BD\", and any one of these is true: the same card made 2 or more card payments in the 5 minutes before this one, or both the largest card payment with the same card in the 30 minutes before this one is 100 Taka or less and the amount is 10000 Taka or more.",
  ANY(L("f.card_count_10m", "gte", 5),
      ALL(L("event.entry_mode", "eq", "ONLINE"), L("event.merchant.country", "neq", "BD"),
          ANY(L("f.card_cnt_5m", "gte", 2), ALL(L("f.card_max_30m", "lte", 100), L("event.amount", "gte", 10000))))), "HOLD", CT, False, tags=["enum", "window"])

# =========================== F. Things the keyword table does not define ===========================
R("If the customer's risk score is 80 or more, decline it as an account takeover and don't check any further rules.",
  L("unknown.risk_score", "gte", 80), "DECLINE", ATO, True)
R("If the customer failed to log in 2 or more times in the 50 minutes before this event, hold it for the analysts as an account takeover and keep checking the rest.",
  L("unknown.failed_logins_50m", "gte", 2), "HOLD", ATO, False, tags=["window"])
R(f"If the account made 3 or more {OUT} in the 45 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.",
  L("unknown.out_count_45m", "gte", 3), "HOLD", MULE, False, tags=["window"])
R(f"If the total of the {OUT} from the same account in the 20 minutes before this one is 50000 Taka or more, decline it as mule activity and keep checking the rest.",
  L("unknown.out_sum_20m", "gte", 50000), "DECLINE", MULE, False, tags=["window"])
R(f"If the total of the {OUT} from the same account in the 60 minutes before this one, counting this one too, is 300000 Taka or more, decline it as an account takeover and don't check any further rules.",
  L("unknown.out_sum_60m_inc", "gte", 300000), "DECLINE", ATO, True, tags=["window", "include_flag"])
R("If the number of different accounts that sent earlier transfers to the same payee account in the 15 minutes before this one, not counting this one, is 2 or more, hold it for the analysts as mule activity and keep checking the rest.",
  L("unknown.senders_15m_excl", "gte", 2), "HOLD", MULE, False, tags=["window", "include_flag"])
R("If the largest card payment with the same card in the 30 minutes before this one, counting this one too, is 50000 Taka or more, hold it for the analysts as card testing and keep checking the rest.",
  L("unknown.card_max_30m_inc", "gte", 50000), "HOLD", CT, False, tags=["window", "include_flag"])
R("Hold it for the analysts as an account takeover and keep checking the rest when the customer's credit score is less than 500 and the amount is 10000 Taka or more.",
  ALL(L("unknown.credit_score", "lt", 500), L("event.amount", "gte", 10000)), "HOLD", ATO, False)
R("If the same card made 4 or more card payments in the 20 minutes before this one, decline it as card testing and don't check any further rules.",
  L("unknown.card_count_20m", "gte", 4), "DECLINE", CT, True, tags=["window"])
R("If either the customer failed to log in 3 or more times in the 10 minutes before this event or the customer failed to log in 5 or more times in the 30 minutes before this event, hold it for the analysts as an account takeover and keep checking the rest.",
  ANY(L("unknown.failed_logins_10m", "gte", 3), L("f.failed_logins_30m", "gte", 5)), "HOLD", ATO, False, tags=["window"])
R("If the number of chargebacks on the card is missing or null, approve it with no fraud reason and keep checking the rest.",
  L("unknown.card_chargebacks", "is_missing"), "APPROVE", NONE, False, tags=["default"])
R(f"If the account made 2 or more {OUT} in the 5 minutes before this one, decline it as mule activity and keep checking the rest.",
  L("unknown.out_count_5m", "gte", 2), "DECLINE", MULE, False, tags=["window"])
R("If the customer's device trust level is one of these: \"LOW\", \"NONE\", and the customer's latest SIM swap was 60 minutes ago or less, decline it as an account takeover and don't check any further rules.",
  ALL(L("unknown.device_trust_level", "in", ["LOW", "NONE"]), L("f.mins_since_sim_swap", "lte", 60)), "DECLINE", ATO, True)

# =========================== G. Outcome shapes ===========================
R("Approve it with no fraud reason, and keep checking the rest, when the customer is a business customer and the amount is 1000000 Taka or less.",
  ALL(L("event.customer.segment", "eq", "BUSINESS"), L("event.amount", "lte", 1000000)), "APPROVE", NONE, False, tags=["enum", "default"])
R("The customer is elderly and it's a transfer to a payee they have never paid before: when both of those hold, hold it for the analysts as a social engineering scam. Keep checking the rest.",
  ALL(L("event.customer.segment", "eq", "ELDERLY"), L("counterparty.is_new", "eq", True)), "HOLD", SES, False, tags=["enum"])
R("Approve it as mule activity and don't check any further rules if the payee's account is \"X-001\".",
  L("event.counterparty.account_id", "eq", "X-001"), "APPROVE", MULE, True)
R("If the customer is an expat family customer and it's an incoming remittance, approve it with no fraud reason. Once that matches, don't check any further rules.",
  ALL(L("event.customer.segment", "eq", "EXPAT_FAMILY"), L("event.type", "eq", "REMITTANCE_IN")), "APPROVE", NONE, True, tags=["enum"])
R("Decline it as a dormant reactivation. That applies when the customer was last active 730 days or more before tonight and the amount is 20000 Taka or more. Keep checking the rest.",
  ALL(L("event.customer.last_active_days", "gte", 730), L("event.amount", "gte", 20000)), "DECLINE", DR, False)
R("Hold it for the analysts as a dormant reactivation, and keep checking the rest, if the customer was last active more than 180 days before tonight and the customer's account was opened 1000 days or more ago.",
  ALL(L("event.customer.last_active_days", "gt", 180), L("event.customer.account_age_days", "gte", 1000)), "HOLD", DR, False)
R("When the customer is in the general segment and the amount is 200000 Taka or more, decline it with no fraud reason, freeze the account, and don't check any further rules.",
  ALL(L("event.customer.segment", "eq", "GENERAL"), L("event.amount", "gte", 200000)), "DECLINE", NONE, True, True, ["enum"])
R("If it's a bill payment for \"GAS\" and the amount is 50000 Taka or more, decline it as an account takeover. Once that matches, don't check any further rules.",
  ALL(L("event.type", "eq", "BILL_PAY"), L("event.biller_category", "eq", "GAS"), L("event.amount", "gte", 50000)), "DECLINE", ATO, True, tags=["enum"])


# =========================== Ambiguous (reported separately, not in the gate) ===========================
R("If the customer made 2 or more MFS cash-outs in the 10 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.",
  L("f.cashouts_10m", "gte", 2), "HOLD", MULE, False, tags=["window", "ambiguous"])


# =========================== Tagging and output ===========================
def kind(f):
    if f in FEATURES:
        return "feature"
    if f in BUILTINS:
        return "builtin"
    if f in EVENT_FIELDS:
        return "event"
    return "unknown"


def auto_tags(text, when, decision, reason, stop, freeze):
    t = set()
    for lf in leaves(when):
        t.add(kind(lf["fact"]))
        t.add(lf["op"])
        v = lf["value"]
        vals = v if isinstance(v, list) else [v]
        if any(type(x) is int and x < 0 for x in vals):
            t.add("negative")
        if any(type(x) is int and abs(x) > 2 ** 32 for x in vals):
            t.add("bignum")
        if v == [] and lf["op"] == "in":
            t.add("empty_in")
        if any(isinstance(x, str) and re.search(r"[ঀ-৿]", x) for x in vals):
            t.add("bangla")
    gs = list(groups(when))
    if any("not" in g for g in gs):
        t.add("not")
    if any(g.get("all") == [] for g in gs):
        t.add("empty_all")
    d = depth(when)
    if d >= 2:
        t.add(f"depth{d}")
    if d >= 3:
        t.add("nested")
    t.add("outcome_first" if re.match(r"(approve|hold|decline) it", text, re.I) else "outcome_last")
    if len(re.findall(r"[.!?](?:\s|$)", text)) > 1:
        t.add("two_sentences")
    if "Once that matches" in text:
        t.add("stop_phrase")
    if freeze:
        t.add("freeze")
    if decision == "APPROVE" and reason == "NONE" and not stop:
        t.add("default")
    t.add(decision.lower())
    t.add("stop" if stop else "continue")
    return t


def main():
    out = os.path.join(os.path.dirname(__file__), "..", "tests", "rules_corpus.jsonl")
    holdout = 0
    with open(out, "w", encoding="utf-8") as fh:
        for i, (text, when, dec, reason, stop, freeze, tags) in enumerate(ROWS):
            tags = set(tags) | auto_tags(text, when, dec, reason, stop, freeze)
            # Every 7th non-official line is held out: never use these as compiler few-shot examples.
            if "official" not in tags and i % 7 == 3:
                tags.add("holdout")
                holdout += 1
            row = {"text": text,
                   "expected": {"when": when, "then": {"decision": dec, "reason": reason, "freeze": freeze}, "stop": stop},
                   "tags": sorted(tags)}
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {len(ROWS)} lines ({holdout} holdout) -> tests/rules_corpus.jsonl")


if __name__ == "__main__":
    main()
