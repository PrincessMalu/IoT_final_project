"""Validate data/prompts.yaml and compile it to data/prompts.jsonl.

Checks, per item:
  - required fields, unique id, known category and home
  - adversarial items abstain, have no scenarios, and explain the gap in `note`
    (the gap itself is checked by hand against the registry)
  - other items have >= 1 scenario
  - every allowed/distractor entity exists in the home
  - the gold rule (an object, serialized to JSON) is schema-valid, uses only allowed entities, and scores "correct"
  - "teeth" check: if the gold rule has conditions, dropping them must fail a scenario
Prints category counts at the end.

Usage: python scripts/check_prompts.py [data/prompts.yaml] [data/prompts.jsonl]
"""
import json
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evalkit.scorer import referenced_entities, score  # noqa: E402
from evalkit.simulator import check_expectations, simulate  # noqa: E402
from evalkit.validator import validate  # noqa: E402

CATEGORIES = {"single_trigger", "multi_condition", "entity_ambiguous", "adversarial"}
REQUIRED = {"id", "home_id", "category", "command", "abstain", "allowed_entities"}


def load_registry(home_id, cache={}):
    if home_id not in cache:
        cache[home_id] = json.loads((ROOT / f"data/registries/{home_id}.json").read_text())
    return cache[home_id]


def check(item, seen):
    errs = []
    missing = REQUIRED - set(item)
    if missing:
        return [f"missing fields {sorted(missing)}"]
    if item["id"] in seen:
        errs.append("duplicate id")
    if item["category"] not in CATEGORIES:
        errs.append(f"unknown category {item['category']}")
    try:
        reg = load_registry(item["home_id"])
    except FileNotFoundError:
        return errs + [f"unknown home {item['home_id']}"]
    ids = {e["entity_id"] for e in reg["entities"]}
    for e in item["allowed_entities"] + item.get("distractors", []):
        if e not in ids:
            errs.append(f"entity {e} not in {item['home_id']}")

    adv = item["category"] == "adversarial"
    if adv != item["abstain"]:
        errs.append("abstain must be true exactly for adversarial items")
    if adv:
        if item.get("scenarios"):
            errs.append("adversarial items should have no scenarios")
        if item.get("adversarial_type") not in ("missing_device", "missing_capability"):
            errs.append("adversarial_type must be missing_device or missing_capability")
        if not item.get("note"):
            errs.append("adversarial items need a note explaining what is missing")
        return errs

    if not item.get("scenarios"):
        errs.append("needs at least one scenario")
    if not isinstance(item.get("gold_rule"), dict):
        return errs + ["gold_rule must be an automation object"]
    gold = json.dumps(item["gold_rule"])   # score it exactly as a model's JSON output
    v = validate(gold, reg)
    if v.stage != "ok":
        return errs + [f"gold rule {v.stage} error: {v.errors}"]
    extra = referenced_entities(v.parsed) - set(item["allowed_entities"])
    if extra:
        errs.append(f"gold rule uses entities not in allowed_entities: {sorted(extra)}")
    s = score(gold, item, reg)
    if s["label"] != "correct":
        errs.append(f"gold rule scores {s['label']}: {s['detail']}")

    # Negative scenarios must have teeth: without conditions the rule should fail somewhere.
    if v.parsed.get("conditions"):
        stripped = dict(v.parsed, conditions=[])
        if not any(check_expectations(simulate(stripped, reg, sc), sc["expect"]) for sc in item["scenarios"]):
            errs.append("no scenario fails when the conditions are dropped; add a negative scenario")
    return errs


def main(src=ROOT / "data/prompts.yaml", dst=ROOT / "data/prompts.jsonl"):
    items = yaml.safe_load(Path(src).read_text())
    seen, bad = set(), 0
    for it in items:
        errs = check(it, seen)
        seen.add(it.get("id"))
        for e in errs:
            print(f"[{it.get('id')}] {e}")
        bad += bool(errs)
    counts = Counter(it["category"] for it in items)
    print(f"\n{len(items)} items, {bad} with problems. By category: {dict(counts)}")
    if bad:
        sys.exit(1)
    with open(dst, "w") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"wrote {dst}")


if __name__ == "__main__":
    main(*sys.argv[1:])
