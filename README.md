# Smart Home Rule Generation: Evaluation Kit

Data and evaluation code for testing whether grammar-constrained decoding turns
deployment failures into silent misbehavior. **Read `SPEC.md` first**; it is the
contract between the data/evaluation side and the generation side.

## Layout

| Path | What it is |
|---|---|---|
| `SPEC.md` | Output format, registry format, error classes, gold format, interfaces |
| `data/registries/h*.json` | 5 homes adapted from HomeBench (+ sensors, TV, duplicates) |
| `data/prompts.yaml` | Benchmark prompts with gold rules and scenarios (edit this) |
| `data/prompts.jsonl` | Compiled from the YAML by `check_prompts.py` (don't edit) |
| `evalkit/validator.py` | Syntax + schema checks; reference for the Condition B grammar |
| `evalkit/simulator.py` | Replays scenarios against a rule |
| `evalkit/scorer.py` | Ordered scoring: syntax → schema → entity → logic → correct |
| `scripts/build_registries.py` | Rebuilds registries from HomeBench |
| `scripts/check_prompts.py` | Validates prompts, compiles JSONL |
| `tests/` | Tests for validator, simulator, scorer |

## Setup

```bash
pip install -r requirements.txt
python -m pytest -q                      # 17 tests
python scripts/check_prompts.py          # validates prompts, writes data/prompts.jsonl
```

Rebuilding the registries needs a HomeBench clone:

```bash
git clone --depth 1 https://github.com/BITHLP/HomeBench.git ../HomeBench
python scripts/build_registries.py ../HomeBench/dataset/home_status_method.jsonl data/registries
```

## Scoring a model output

```python
import json
from evalkit.scorer import score

items = {json.loads(l)["id"]: json.loads(l) for l in open("data/prompts.jsonl")}
item = items["MC-01"]
registry = json.load(open(f"data/registries/{item['home_id']}.json"))
print(score(model_output_text, item, registry))   # {"label": "logic", "detail": "..."}
```

## Adding prompts

Append to `data/prompts.yaml` and run `scripts/check_prompts.py`. Every
non-adversarial item needs a gold rule that scores `correct`. Any item with a
condition needs a **negative** scenario (one where the rule must not fire); the
checker fails the item if dropping its conditions doesn't break any scenario.
