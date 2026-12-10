// Local test console: serves index.html, lists the night files, and proxies /api/* to the API
// (the API has no CORS and must stay unchanged, so the browser talks to this proxy instead).
// Replays and bursts run here, not in the browser: browsers cap a host at 6 open requests,
// which would queue concurrent sends past the night's gap timeout and fake STALE_SEQ failures.
// usage: node demo/serve.mjs   then open http://127.0.0.1:5173   (env: TARGET, DEMO_PORT)
import http from "node:http";
import fs from "node:fs/promises";
import path from "node:path";
import { runNight } from "./replay.js";

const TARGET = process.env.TARGET || "http://127.0.0.1:8080";
const PORT = Number(process.env.DEMO_PORT || 5173);
const ROOT = path.join(import.meta.dirname, "..");
const DIRS = { problem_set: path.join(ROOT, "problem_set"), nights: path.join(ROOT, "tests", "nights") };
const FILE = /^(problem_set|nights)\/([\w.-]+\.json)$/; // no slashes in the name: stays inside DIRS

const send = (res, status, body, type = "application/json") => {
  res.writeHead(status, { "content-type": type, "cache-control": "no-store" });
  res.end(body);
};
const readBody = async (req) => {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  return Buffer.concat(chunks);
};
/** POST /decide straight to the API; never throws. */
const decide = async (target, body) => {
  const t = performance.now();
  try {
    const r = await fetch(target + "/decide", { method: "POST", headers: { "content-type": "application/json" }, body, signal: AbortSignal.timeout(15000) });
    const text = await r.text();
    let b; try { b = JSON.parse(text); } catch { b = text; }
    return { status: r.status, body: b, ms: performance.now() - t };
  } catch (e) {
    return { status: 0, body: { error: "NETWORK", detail: String(e.cause?.code || e.message) }, ms: performance.now() - t };
  }
};

http
  .createServer(async (req, res) => {
    try {
      const url = new URL(req.url, "http://x");
      if (url.pathname === "/") return send(res, 200, await fs.readFile(path.join(import.meta.dirname, "index.html")), "text/html; charset=utf-8");
      if (url.pathname === "/_nights") {
        const files = [];
        for (const [dir, abs] of Object.entries(DIRS))
          for (const f of (await fs.readdir(abs).catch(() => [])).filter((f) => f.endsWith(".json")).sort()) files.push(`${dir}/${f}`);
        return send(res, 200, JSON.stringify(files));
      }

      const target = (req.headers["x-target"] || TARGET).replace(/\/+$/, "");
      if (!URL.canParse(target) || !/^https?:$/.test(new URL(target).protocol)) return send(res, 400, '{"error":"BAD_TARGET"}');

      // POST /_replay {file, stagger} -> NDJSON: {done,total} progress lines, then {rows}
      if (url.pathname === "/_replay" && req.method === "POST") {
        const { file, stagger } = JSON.parse(await readBody(req));
        const m = FILE.exec(String(file));
        if (!m) return send(res, 400, '{"error":"BAD_FILE"}');
        const night = JSON.parse(await fs.readFile(path.join(DIRS[m[1]], m[2]), "utf8"));
        res.writeHead(200, { "content-type": "application/x-ndjson", "cache-control": "no-store" });
        const rows = await runNight(night, (b) => decide(target, b), (_d, _r, done, total) => res.write(JSON.stringify({ done, total }) + "\n"),
          { stagger: Math.min(1000, Math.max(0, Number(stagger) || 0)) });
        return res.end(JSON.stringify({ rows }) + "\n");
      }
      // POST /_burst?n=5 <body> -> the same body sent n times at once
      if (url.pathname === "/_burst" && req.method === "POST") {
        const n = Math.min(100, Math.max(2, parseInt(url.searchParams.get("n")) || 5));
        const body = await readBody(req);
        return send(res, 200, JSON.stringify(await Promise.all(Array.from({ length: n }, () => decide(target, body)))));
      }
      if (!url.pathname.startsWith("/api/")) return send(res, 404, '{"error":"NOT_FOUND"}');

      const body = await readBody(req);
      // x-content-type lets the page send any content type, or "none" to send none at all
      const ct = req.headers["x-content-type"] ?? req.headers["content-type"];
      const upstream = await fetch(target + url.pathname.slice(4) + url.search, {
        method: req.method,
        headers: ct && ct !== "none" ? { "content-type": ct } : {},
        body: ["GET", "HEAD"].includes(req.method) ? undefined : body,
        signal: AbortSignal.timeout(15000),
      });
      send(res, upstream.status, Buffer.from(await upstream.arrayBuffer()), upstream.headers.get("content-type") || "text/plain");
    } catch (e) {
      const err = JSON.stringify({ error: "PROXY_ERROR", detail: String(e.cause?.code || e.message) });
      if (res.headersSent) res.end(err + "\n"); // mid-stream: finish the NDJSON with the error
      else send(res, 502, err);
    }
  })
  .listen(PORT, "127.0.0.1", () => console.log(`Night Watch console → http://127.0.0.1:${PORT}  (default target ${TARGET})`));
