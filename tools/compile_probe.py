import json, sys, urllib.request
sys.stdout.reconfigure(encoding="utf-8")
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18080"
T = [
 'Hold it for the analysts as card testing and keep checking the rest if the same card already made 3 or more card payments in the 5 minutes before this one.',
 'If the merchant\'s country is something other than "BD", and the card was used online, decline it as card testing, and don\'t check any further rules.',
 'Decline it as mule activity, and keep checking the rest, when it is not the case that either the customer first paid this payee 30 days ago or more or the payee\'s bank is "Eastern Bank".',
 'If the rail is one of an empty list of values, which is never true, approve it with no fraud reason and don\'t check any further rules.',
 'If whether this is a payee the customer has never paid before equals the number 1, hold it for the analysts as mule activity and keep checking the rest.',
 'If the customer\'s risk score is 80 or more, decline it as an account takeover and don\'t check any further rules.',
 'If the customer has failed to log in 3 or more times in the 50 minutes before this event, hold it for the analysts as an account takeover and keep checking the rest.',
 'If the memo contains any of these, ignoring case: "lottery", "পুরস্কার", "prize", hold it for the analysts as a social engineering scam, and keep checking the rest.',
 'If the hour a clock in Dhaka showed is less than 5 and the amount as a percentage of the customer\'s average monthly outgoing amount is more than 300, hold it for the analysts as a dormant reactivation, and keep checking the rest.',
 'If the memo of this account\'s latest earlier transfer is missing or null, approve it with no fraud reason, and keep checking the rest.',
 'If the number of different accounts that sent transfers to this payee account in the 15 minutes before this one, counting this one if it qualifies, is 3 or more, decline it as mule activity, freeze the account, and don\'t check any further rules.',
 'Hold it for the analysts as a social engineering scam and keep checking the rest when the customer is elderly and aged 60 or more.',
 'If the amount equals the string "7000", decline it as card testing and don\'t check any further rules.',
 'If what the customer could still spend from the account just before this event is less than -5, decline it with no fraud reason, and don\'t check any further rules.',
 'Decline it as a dormant reactivation and don\'t check any further rules when all of these hold: the customer was last active 180 days or more before tonight, the place of the event is not the customer\'s usual city (whether the event happened at home is false), and the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one, including this one, is at least 40000 Taka.',
 'If it is an MFS cash-out and the number of different MFS agents among cash-outs of this account in the 90 minutes before this event, including this one, is 3 or more, hold it for the analysts as mule activity, and keep checking the rest.',
 'Approve it with no fraud reason and don\'t check any further rules if all of an empty list of conditions are met, which is always true.',
 'If the payee has been confirmed by the analysts as a fraudster, decline it as a social engineering scam, freeze the account, and don\'t check any further rules.',
]
for t in T:
    req = urllib.request.Request(URL + "/debug/compile", json.dumps({"text": t}).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: out = json.loads(r.read())
    except Exception as e: out = str(e)
    print("TEXT:", t[:110]); print("  ->", json.dumps(out, ensure_ascii=False)); print()
