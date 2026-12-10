#!/usr/bin/env python3
"""Self-test for nightsim.py, no real server needed: py -3 tools/test_nightsim.py

An oracle server answers each delivery with its expected response (found via the X-Nightsim-Delivery header),
so every night must PASS; a night with one corrupted expectation must FAIL; every night file must lint clean,
and a night whose duplicate expects a different answer must fail the lint.
"""
import copy
import glob
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nightsim  # noqa: E402

ROOT = os.path.join(HERE, "..")
PATHS = [os.path.join(ROOT, "problem_set", "Night_Watch_Night_0.json")] + sorted(
    glob.glob(os.path.join(ROOT, "tests", "nights", "*.json")))
NIGHTS = {}
TMP = []


class Oracle(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        name, idx = self.headers["X-Nightsim-Delivery"].rsplit("#", 1)
        d = NIGHTS[name]["deliveries"][int(idx)]
        time.sleep(d.get("min_latency_ms", 0) / 1000)
        data = json.dumps(d["body"]).encode()
        self.send_response(d["status"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def write_tmp(night):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(night, f)
    f.close()
    TMP.append(f.name)
    return f.name


def main():
    assert len(PATHS) >= 13, "expected Night 0 plus at least 12 synthetic nights"
    for p in PATHS:
        with open(p, encoding="utf-8") as f:
            n = json.load(f)
        assert n["night"] not in NIGHTS, "night names must be unique: " + n["night"]
        NIGHTS[n["night"]] = n
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Oracle)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"

    assert nightsim.main(["--lint"] + PATHS) == 0, "night files must lint clean"
    assert nightsim.main(["--url", url, "--parallel", "4"] + PATHS) == 0, "oracle must pass every night"

    # one wrong expectation must be caught: oracle answers from the original, the file expects otherwise
    bad = copy.deepcopy(NIGHTS["N06-ledger"])
    bad["night"] = "CORRUPT"
    NIGHTS["CORRUPT"] = NIGHTS["N06-ledger"]
    bad["deliveries"][2]["body"]["balance_after"] += 1
    assert nightsim.main(["--url", url, write_tmp(bad)]) == 1, "a corrupted expectation must FAIL"

    # a duplicate that expects a different answer is a hand-computation bug the lint must catch
    bad = copy.deepcopy(NIGHTS["N01-duplicates"])
    bad["deliveries"][3]["body"]["balance_after"] = 1
    assert nightsim.main(["--lint", write_tmp(bad)]) == 1, "lint must catch inconsistent duplicates"

    # Night 0's wave order [4, 3] must put seq 4 first
    n0 = NIGHTS["P-03"]
    block = next(s for s in nightsim.steps(n0) if len(s) > 1)
    assert [nightsim.seq_of(n0["deliveries"][i]) for i in block] == [4, 3]
    srv.shutdown()
    for p in TMP:
        os.unlink(p)
    print("self-test OK")


if __name__ == "__main__":
    main()
