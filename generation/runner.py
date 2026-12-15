"""Run one condition (A, B or C) over a prompt file and append JSONL results.

Log line = SPEC section 6 fields, plus extra fields agreed with the evaluation side:
  id, condition, output, attempts, prompt_tokens, completion_tokens, latency_s,
  retry_errors,                                   # SPEC 6
  home_id, category, parsed_output, abstained, num_retries, seed, config_hash,
  attempt_history                                 # extras
For C, the token counts and latency are totals over all attempts, and `output`
is the last attempt's answer. Each attempt_history entry holds that attempt's
output, reasoning (null unless thinking mode), validator stage and errors,
token counts and latency.
"""
import json
import os
from pathlib import Path

from evalkit.validator import validate
from generation.prompts import build_messages, retry_messages

CONDITIONS = ("A", "B", "C")


def load_jsonl(path):
    """Read a JSONL file into a list of dicts."""
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def load_done(path, cfg_hash):
    """IDs already logged in path. Drops a trailing half-written line from a crash and
    refuses to mix results from a different config into the same file."""
    path = Path(path)
    if not path.exists():
        return set()
    good, dropped = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            good.append(json.loads(line))
        except json.JSONDecodeError:
            dropped += 1
    if dropped:
        print(f"[resume] dropping {dropped} unreadable line(s) from {path}")
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in good), encoding="utf-8")
    other = {r["config_hash"] for r in good} - {cfg_hash}
    if other:
        raise SystemExit(f"{path} holds results from config(s) {sorted(other)}, current config is "
                         f"{cfg_hash}. Use a different --out directory.")
    return {r["id"] for r in good}


def append_record(path, record):
    """Append one JSON line and flush it to disk immediately (crash safe)."""
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def run_item(condition, item, registry, backend, cfg, cfg_hash):
    """Generate (and for C, validate and retry) one prompt; return its log record."""
    messages = build_messages(registry, item["command"])
    grammar = backend.grammar(registry) if condition == "B" else None
    max_attempts = 1 + cfg["retry_limit"] if condition == "C" else 1
    backend.set_seed(cfg["seed"])   # per prompt, so results do not depend on run order or resumes
    history = []
    for _ in range(max_attempts):
        g = backend.generate(messages, grammar)
        v = validate(g["text"], registry)
        history.append({"output": g["text"], "reasoning": g["reasoning"], "stage": v.stage,
                        "errors": v.errors, "prompt_tokens": g["prompt_tokens"],
                        "completion_tokens": g["completion_tokens"], "latency_s": g["latency_s"]})
        if condition != "C" or v.stage == "ok":
            break
        messages = retry_messages(messages, g["text"], v.errors)
    return {
        "id": item["id"],
        "condition": condition,
        "output": history[-1]["output"],
        "attempts": len(history),
        "prompt_tokens": sum(h["prompt_tokens"] for h in history),
        "completion_tokens": sum(h["completion_tokens"] for h in history),
        "latency_s": round(sum(h["latency_s"] for h in history), 4),
        "retry_errors": [h["errors"] for h in history[:-1]],
        "home_id": item["home_id"],
        "category": item["category"],
        "parsed_output": v.parsed,
        "abstained": v.abstained,
        "num_retries": len(history) - 1,
        "seed": cfg["seed"],
        "config_hash": cfg_hash,
        "attempt_history": history,
    }


def run_condition(condition, items, registries, backend, cfg, cfg_hash, out_dir):
    """Run every not-yet-logged item for one condition; returns the results file path."""
    assert condition in CONDITIONS
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{condition}.jsonl"
    done = load_done(path, cfg_hash)
    todo = [it for it in items if it["id"] not in done]
    print(f"[{condition}] {len(done)} already logged, {len(todo)} to run -> {path}")
    if condition == "B":   # compile grammars up front so compile time is not in any latency
        for home in sorted({it["home_id"] for it in todo}):
            backend.grammar(registries[home])
    for n, item in enumerate(todo, 1):
        rec = run_item(condition, item, registries[item["home_id"]], backend, cfg, cfg_hash)
        append_record(path, rec)
        final = rec["attempt_history"][-1]["stage"]
        print(f"[{condition}] {n}/{len(todo)} {item['id']}: stage={final} attempts={rec['attempts']} "
              f"tokens={rec['completion_tokens']} {rec['latency_s']:.1f}s")
    return path
