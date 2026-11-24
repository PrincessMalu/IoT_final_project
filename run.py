"""Command line entry point for generation.

    python run.py --condition A --prompts data/prompts.jsonl --out results
    python run.py --condition B C --prompts data/prompts.jsonl --out results   # several in one model load
    python run.py --condition A B C --prompts data/prompts.jsonl --out results_mock --mock

Resumable: prompts already logged in <out>/<condition>.jsonl (same config) are skipped.
--model / --thinking / --seed override generation/config.yaml (and change config_hash).
"""
import argparse
import json
from pathlib import Path

from generation.config import DEFAULT_CONFIG, config_hash, load_config
from generation.runner import CONDITIONS, load_jsonl, run_condition

ROOT = Path(__file__).resolve().parent


def parse_args():
    """Parse command line flags."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--condition", nargs="+", required=True, choices=CONDITIONS)
    ap.add_argument("--prompts", required=True, help="JSONL prompt file (data/prompts.jsonl)")
    ap.add_argument("--out", required=True, help="output directory; writes <out>/<condition>.jsonl")
    ap.add_argument("--registries", default=str(ROOT / "data/registries"))
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--mock", action="store_true", help="canned outputs, no model (pipeline test only)")
    ap.add_argument("--model", help="override model_name, e.g. Qwen/Qwen3-0.6B for a CPU smoke test")
    ap.add_argument("--thinking", action="store_true", default=None, help="turn Qwen3 thinking mode on")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--dtype", choices=["bfloat16", "float16", "float32"],
                    help="override dtype, e.g. float16 on GPUs without bfloat16 (T4)")
    ap.add_argument("--device-map", default="auto", help="'auto' (GPU if available) or 'cpu'")
    ap.add_argument("--limit", type=int, help="only the first N prompts")
    ap.add_argument("--ids", nargs="+", help="only these prompt ids")
    return ap.parse_args()


def main():
    """Load config, prompts and registries, then run each requested condition."""
    args = parse_args()
    cfg = load_config(args.config, model_name=args.model, thinking=args.thinking, seed=args.seed,
                      dtype=args.dtype)
    if args.mock:
        cfg["mock"] = True   # mock results get their own config_hash
    h = config_hash(cfg)
    # Save the exact resolved config next to the results, so config_hash can be looked up.
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / f"config_{h}.json").write_text(json.dumps(cfg, indent=2, sort_keys=True))
    items = load_jsonl(args.prompts)
    if args.ids:
        items = [it for it in items if it["id"] in set(args.ids)]
    if args.limit:
        items = items[:args.limit]
    registries = {p.stem: json.loads(p.read_text()) for p in Path(args.registries).glob("*.json")}
    print(f"config_hash={h} model={cfg['model_name']} thinking={cfg['thinking']} seed={cfg['seed']} "
          f"mock={args.mock} prompts={len(items)}")

    backend = None
    for cond in args.condition:
        if args.mock:
            from generation.backends import MockBackend
            backend = MockBackend(items, cond)
        elif backend is None:
            from generation.backends import HFBackend
            backend = HFBackend(cfg, device_map=args.device_map)
        run_condition(cond, items, registries, backend, cfg, h, args.out)


if __name__ == "__main__":
    main()
