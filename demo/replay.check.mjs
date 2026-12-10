// Self-check: grading asserts, then replay every night through the page server's /_replay (the page's own path).
// usage: node demo/replay.check.mjs [server=http://127.0.0.1:5173] [stagger_ms=20]
import assert from "node:assert/strict";
import { diff, extras } from "./replay.js";

assert.deepEqual(extras(200, { decision: "A" }, 200, { decision: "A", debug: 1 }), ["extra field: debug"]);
assert.deepEqual(extras(400, { error: "X" }, 200, { decision: "A" }), []);
assert.deepEqual(extras(200, { decision: "A" }, 200, { decision: "A", explanation: "x", facts: {} }), []);
assert.deepEqual(diff(200, { decision: "HOLD" }, 200, { decision: "HOLD", extra: 1 }), []);
assert.equal(diff(400, { error: "X" }, 200, {}).length, 1);
assert.equal(diff(400, { error: "X" }, 400, { error: "Y" }).length, 1);
assert.equal(diff(200, { decision: "A", balance_after: 5 }, 200, { decision: "A" }).length, 1);
assert.equal(diff(200, { decision: "A", facts: { f: false } }, 200, { decision: "A", facts: { f: true } }).length, 1);
assert.equal(diff(200, {}, 200, "text").length, 1);
assert.deepEqual(diff(200, { actions: [{ type: "F", id: 1 }] }, 200, { actions: [{ id: 1, type: "F" }] }), []);
assert.equal(diff(200, { reason_codes: ["A", "B"] }, 200, { reason_codes: ["B", "A"] }).length, 1);

const server = process.argv[2] || "http://127.0.0.1:5173";
const stagger = Number(process.argv[3] ?? 20);
let failed = 0;
for (const f of await fetch(server + "/_nights").then((r) => r.json())) {
  const res = await fetch(server + "/_replay", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ file: f, stagger }) });
  const last = JSON.parse((await res.text()).trim().split("\n").pop());
  assert.ok(last.rows, `${f}: ${JSON.stringify(last)}`);
  const bad = last.rows.filter((x) => x.fails.length);
  const warns = [...new Set(last.rows.flatMap((x) => x.warns))];
  failed += bad.length > 0;
  console.log(`${bad.length ? "FAIL" : "PASS"} ${f} (${last.rows.length})${warns.length ? "  ⚠ " + warns.join(", ") : ""}`);
  for (const { d, fails } of bad) console.log(`  seq ${d.event?.seq} ${d.event?.type ?? "raw"}: ${fails.join("; ")}`);
}
process.exit(failed ? 1 : 0);
