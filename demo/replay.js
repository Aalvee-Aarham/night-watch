// Night replay + grading, ported from tools/replay.py so the browser and CLI agree on PASS/FAIL.
export const GRADED = ["decision", "reason_codes", "matched_rules", "actions", "balance_after"];
// key order doesn't matter (Python dict ==), array order does
const canon = (v) => (Array.isArray(v) ? v.map(canon) : v && typeof v === "object" ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, canon(v[k])])) : v);
const eq = (a, b) => JSON.stringify(canon(a)) === JSON.stringify(canon(b));
const show = (v) => (v === undefined ? "∅" : JSON.stringify(v));

export function diff(expStatus, exp, gotStatus, got) {
  if (expStatus !== gotStatus) return [`status: expected ${expStatus}, got ${gotStatus}`];
  if (typeof got !== "object" || got === null) return [`non-JSON body ${show(got)}`];
  if ("error" in exp) return exp.error === got.error ? [] : [`error: expected ${exp.error}, got ${got.error}`];
  const out = GRADED.filter((f) => !eq(exp[f], got[f])).map((f) => `${f}: expected ${show(exp[f])}, got ${show(got[f])}`);
  for (const [k, v] of Object.entries(exp.facts || {}))
    if (!eq((got.facts || {})[k], v)) out.push(`facts.${k}: expected ${show(v)}, got ${show((got.facts || {})[k])}`);
  return out;
}

// Spec response fields (official Night 0 shows explanation + facts; synthetic nights omit them).
const KNOWN = new Set([...GRADED, "facts", "explanation", "error"]);
/** Keys the API sent that are neither expected nor spec fields (spec: no extra fields). Warning, not a fail. */
export function extras(expStatus, exp, gotStatus, got) {
  if (expStatus !== gotStatus || !got || typeof got !== "object" || Array.isArray(got)) return [];
  return Object.keys(got).filter((k) => !(k in exp) && !KNOWN.has(k)).map((k) => `extra field: ${k}`);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** call(body) -> {status, body, ms}. Every session id gets a per-run suffix so reruns start fresh and stay isolated.
 *  stagger: ms between concurrent "ooo" sends (replay.py uses 50). */
export async function runNight(night, call, onResult = () => {}, { stagger = 50 } = {}) {
  const tag = Math.random().toString(36).slice(2, 7);
  const payload = (d) => {
    if (d.raw !== undefined) return d.raw; // deliberately malformed bodies go out verbatim
    const ev = structuredClone(d.event);
    if (typeof ev.session_id === "string" && ev.session_id) ev.session_id += "-" + tag;
    return JSON.stringify(ev);
  };
  const dels = night.deliveries;
  const results = new Map();
  const send = async (d) => {
    const r = await call(payload(d));
    results.set(d, r);
    onResult(d, r, results.size, dels.length);
  };

  const blocks = new Map();
  for (const d of dels) if (d.wave === "ooo") blocks.set(d.block ?? 0, [...(blocks.get(d.block ?? 0) || []), d]);
  const orders = (night.waves || []).filter((w) => w.kind === "ooo").map((w) => w.order);
  const done = new Set();

  for (const d of dels) {
    if (d.wave !== "ooo") {
      await send(d);
      continue;
    }
    const b = d.block ?? 0;
    if (done.has(b)) continue;
    done.add(b);
    // an "ooo" block fires concurrently, `stagger` ms apart, in the wave's scrambled order
    const group = blocks.get(b);
    const order = orders[b] ?? group.map((g) => g.event?.seq);
    const sent = order.flatMap((s) => group.filter((g) => g.event?.seq === s));
    const fired = [...sent, ...group.filter((g) => !sent.includes(g))];
    const inflight = [];
    for (const g of fired) {
      inflight.push(send(g));
      await sleep(stagger);
    }
    await Promise.all(inflight);
  }

  return dels.map((d) => {
    const r = results.get(d);
    const fails = diff(d.status, d.body, r.status, r.body);
    if (r.ms > 7500) fails.push(`slow: ${(r.ms / 1000).toFixed(1)}s`);
    return { d, r, fails, warns: extras(d.status, d.body, r.status, r.body) };
  });
}
