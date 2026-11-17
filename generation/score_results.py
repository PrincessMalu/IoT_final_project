"""Score whole results files with Person 1's evalkit scorer (called unchanged).

Usage: python -m generation.score_results --results results [--prompts data/prompts.jsonl]
For each <results>/<cond>.jsonl, writes <results>/<cond>.scored.jsonl with one line per
prompt: id, condition, home_id, category, label, detail. `output` (the final answer,
without any thinking block) is what gets scored.
"""
import argparse
import json
from pathlib import Path

from evalkit.scorer import score
from generation.runner import CONDITIONS, load_jsonl

ROOT = Path(__file__).resolve().parent.parent


def score_file(path, items, registries):
    """Score every record in one results file; returns the list of scored rows."""
    rows = []
    for rec in load_jsonl(path):
        item = items[rec["id"]]
        s = score(rec["output"], item, registries[item["home_id"]])
        rows.append({"id": rec["id"], "condition": rec["condition"], "home_id": item["home_id"],
                     "category": item["category"], "label": s["label"], "detail": s["detail"]})
    return rows


def main():
    """Score each condition's results file that exists in --results."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--prompts", default=str(ROOT / "data/prompts.jsonl"))
    ap.add_argument("--registries", default=str(ROOT / "data/registries"))
    args = ap.parse_args()
    items = {it["id"]: it for it in load_jsonl(args.prompts)}
    registries = {p.stem: json.loads(p.read_text()) for p in Path(args.registries).glob("*.json")}
    for cond in CONDITIONS:
        path = Path(args.results) / f"{cond}.jsonl"
        if not path.exists():
            continue
        rows = score_file(path, items, registries)
        out = path.with_suffix(".scored.jsonl")
        out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        counts = {lab: sum(r["label"] == lab for r in rows) for lab in
                  ("correct", "syntax", "schema", "entity", "logic")}
        print(f"{cond}: {len(rows)} scored -> {out}  {counts}")


if __name__ == "__main__":
    main()
