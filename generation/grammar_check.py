"""Compile every home's grammar with the real tokenizer, time it, and sanity-check it.

Usage: python -m generation.grammar_check [--model Qwen/Qwen3-8B]
Prints schema size, compile time and cache-hit time per home, and checks that each
prompt's gold rule (and an abstention) is accepted by its home's grammar.
"""
import argparse
import json
import time
from pathlib import Path

import xgrammar as xg
from transformers import AutoTokenizer

from generation.config import load_config
from generation.grammar import GrammarCache, home_schema

ROOT = Path(__file__).resolve().parent.parent


def accepts(compiled, text):
    """True if the grammar accepts text as a complete output."""
    m = xg.GrammarMatcher(compiled, terminate_without_stop_token=True)
    return m.accept_string(text) and m.is_terminated()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3-8B")
    args = ap.parse_args()
    tok = AutoTokenizer.from_pretrained(args.model)
    cfg = load_config()
    cache = GrammarCache(tok, any_whitespace=cfg["grammar_any_whitespace"],
                         max_whitespace=cfg["grammar_max_whitespace"])
    print(f"grammar_any_whitespace={cfg['grammar_any_whitespace']}")
    regs = {p.stem: json.loads(p.read_text()) for p in sorted((ROOT / "data/registries").glob("*.json"))}
    print(f"xgrammar {__import__('importlib.metadata').metadata.version('xgrammar')}, tokenizer {args.model}")
    print(f"{'home':5} {'entities':>8} {'schema KB':>9} {'compile s':>9} {'cached s':>9}")
    for home, reg in regs.items():
        size = len(json.dumps(home_schema(reg))) / 1024
        cache.get(reg)
        t0 = time.perf_counter()
        cache.get(reg)
        hit = time.perf_counter() - t0
        print(f"{home:5} {len(reg['entities']):>8} {size:>9.1f} {cache.compile_seconds[home]:>9.2f} {hit:>9.5f}")

    abst = json.dumps({"unsupported": {"reason": "No such device."}})
    for line in (ROOT / "data/prompts.jsonl").read_text().splitlines():
        item = json.loads(line)
        g = cache.get(regs[item["home_id"]])
        ok_abst = accepts(g, abst)
        ok_gold = accepts(g, json.dumps(item["gold_rule"])) if item.get("gold_rule") else None
        print(f"{item['id']:7} gold accepted={ok_gold} abstention accepted={ok_abst}")


if __name__ == "__main__":
    main()
