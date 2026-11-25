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
| `scripts/analyze_failures.py` | Failure-mode analysis of scored results: per-category labels, loud vs silent failures, paired transitions, exact McNemar tests, adversarial outcomes |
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

## Generation side (Person 2)

Generates automations for every prompt under three conditions and logs each run.
Uses `evalkit/` unchanged. Full details: [`generation/README.md`](generation/README.md).

| Condition | What happens |
|---|---|
| A: unconstrained | Qwen3-8B generates freely from the prompt (rules + device list + request). |
| B: constrained | XGrammar masks tokens with a per-home JSON Schema built from the registry: only valid structure, real entity IDs, supported services/data, or an abstention. |
| C: check & retry | Generate freely, run `evalkit.validator`, feed its errors back, retry up to 3 times. |

Added files:

| Path | What it is |
|---|---|
| `run.py` | Command line entry point for generation (resumable) |
| `generation/config.yaml` | Model, thinking flag (off), seed, Qwen3 sampling, token budget, retry limit |
| `generation/prompts.py` | Prompt builder (identical across conditions; C appends feedback on retries) |
| `generation/grammar.py` | Per-home JSON Schema for Condition B, mirrors `evalkit/validator.py` |
| `generation/backends.py`, `generation/runner.py` | Model backends (real + mock) and the A/B/C loop with JSONL logging |
| `generation/score_results.py` | Scores whole results files with `evalkit.scorer.score` |
| `generation/analyze.py` | B vs C cost figure, retry histogram, failure-type stacked bar |
| `generation/kaggle_pilot.ipynb` | Kaggle notebook (free 2x T4, float16): smoke test, pilot, score, plot |
| `generation/modal_app.py` | Runs the pipeline on a Modal cloud GPU (free credits); `python -m modal run generation/modal_app.py` |
| `generation/colab_pilot.ipynb` | Colab notebook (L4/A100): install, load Qwen3-8B, run pilot, score, plot |
| `generation/requirements.txt` | Pinned versions for the generation side |
| `tests/test_{config,prompts,grammar,runner,analysis}.py` | Tests for the above (no model needed) |

```bash
pip install -r generation/requirements.txt
python -m pytest -q                                                             # all tests
python run.py --condition A B C --prompts data/prompts.jsonl --out results      # GPU
python run.py --condition A B C --prompts data/prompts.jsonl --out results_mock --mock   # no model
python -m generation.score_results --results results
python -m generation.analyze --results results                                  # figures in results/figures/
python scripts/analyze_failures.py --results results                            # tables + figure in results/analysis/
```

Results go to `results/<condition>.jsonl`, one line per prompt, with the SPEC §6 fields
unchanged (`id, condition, output, attempts, prompt_tokens, completion_tokens, latency_s,
retry_errors`) plus `home_id, category, parsed_output, abstained, num_retries, seed,
config_hash, attempt_history`. For C, tokens and latency are totals over all attempts and
`retry_errors` holds one list of validator errors per failed attempt (`[]` for A and B).
