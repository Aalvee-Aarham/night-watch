#!/usr/bin/env python3
"""Find and sample public Hugging Face datasets. Stdlib only; no API key for public datasets.

  py scripts/dataset_scout.py search "sentiment tweets" [--limit 10]
  py scripts/dataset_scout.py sample <org/name> [--config C] [--split S] [--n 100] [--out tests/data/x.jsonl]
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

HUB = "https://huggingface.co/api/datasets"
ROWS = "https://datasets-server.huggingface.co"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "dataset-scout/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def tags(d, prefix):
    return [t.split(":", 1)[1] for t in d.get("tags", []) if t.startswith(prefix)]


def search(a):
    q = urllib.parse.urlencode({"search": a.query, "limit": a.limit, "sort": "downloads", "direction": -1})
    for d in get(f"{HUB}?{q}"):
        lic = (tags(d, "license:") or ["?"])[0]
        tasks = ",".join(tags(d, "task_categories:")) or "-"
        print(f"{d['id']}  downloads={d.get('downloads', 0)} likes={d.get('likes', 0)} license={lic} tasks={tasks}")


def sample(a):
    q = urllib.parse.urlencode({"dataset": a.dataset})
    splits = get(f"{ROWS}/splits?{q}")["splits"]
    pick = [s for s in splits if a.config in (None, s["config"]) and a.split in (None, s["split"])]
    if not pick:
        sys.exit(f"no matching split; available: {[(s['config'], s['split']) for s in splits]}")
    s = next((x for x in pick if x["split"] == "train"), pick[0])
    q = urllib.parse.urlencode(
        {"dataset": a.dataset, "config": s["config"], "split": s["split"], "offset": 0, "length": min(a.n, 100)}
    )
    rows = [r["row"] for r in get(f"{ROWS}/rows?{q}")["rows"]]
    print(f"{a.dataset} config={s['config']} split={s['split']} rows={len(rows)}", file=sys.stderr)
    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        print(f"wrote {a.out}", file=sys.stderr)
    else:
        for r in rows[:3]:
            print(json.dumps(r, ensure_ascii=False)[:300])


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=10)
    s.set_defaults(fn=search)
    m = sub.add_parser("sample")
    m.add_argument("dataset")
    m.add_argument("--config")
    m.add_argument("--split")
    m.add_argument("--n", type=int, default=100)
    m.add_argument("--out")
    m.set_defaults(fn=sample)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
