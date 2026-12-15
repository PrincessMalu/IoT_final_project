# Constrained Decoding for Smart Home Rule Generation

Code, data and results for the paper **"Constrained Decoding for Smart Home Rule
Generation"** (EN.601.716, Johns Hopkins University, Fall 2026).

We ask whether grammar-constrained decoding makes LLM-generated smart home automations
safer or only makes their failures quieter. Qwen3-8B turns 60 natural-language requests
(4 categories x 15, across 5 homes adapted from HomeBench) into Home Assistant automations
in JSON, under three conditions:

| Condition | What happens |
|---|---|
| A: unconstrained | The model generates freely from the prompt (rules + device list + request). |
| B: constrained (XGrammar) | XGrammar masks tokens with a per-home JSON Schema built from the device registry: only valid structure, real entity IDs, supported services/data, or an abstention. |
| C: validator-guided retry | Generate freely, run `evalkit.validator`, feed its errors back, and retry up to 3 times. |

Each output is scored in order: syntax → schema → entity → logic → correct.

| | schema | entity | logic | correct |
|---|---|---|---|---|
| A | 15 | 5 | 4 | 36 |
| B | 0 | 18 | 6 | 36 |
| C | 0 | 15 | 6 | 39 |

The grammar removes every schema error but no failures: the 15 outputs rejected under A
become wrong-device (entity) or wrong-timing (logic) rules under B, which run silently.
Validator-guided retry fixes 3 of them.

## Install

Python 3.12 (the version used for the paper's runs).

```bash
python -m venv .venv
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
pip install -r generation/requirements.txt   # everything: model, grammar, scoring, figures
python -m pytest -q                          # 66 tests, no GPU or model needed
```

`requirements.txt` at the root installs only what the evaluation kit needs (scoring and
prompt checks, no model).

## Reproduce the paper's results

The paper's runs used Qwen/Qwen3-8B in bfloat16, thinking mode off, temperature 0.7,
top-p 0.8, top-k 20, seed 42 reset for every prompt, 1,024 new tokens per attempt, and up to
3 retries in Condition C. All of these are set in
[`generation/config.yaml`](generation/config.yaml); the resolved config is saved with the
results as `config_<hash>.json`.

**1. Generate** (one NVIDIA L4 GPU on [Modal](https://modal.com), as in the paper):

```bash
python -m modal setup                                        # one-time login
python -m modal run generation/modal_app.py --out rerun      # A, B, C on all 60 prompts -> results/rerun/
```

The paper's run used `--out full`. Use a new name, as above, so the committed results in
`results/full/` are not overwritten. Or run on any local GPU with about 17 GB of memory:

```bash
python run.py --condition A B C --prompts data/prompts.jsonl --out results/rerun
```

Runs are resumable. Sampling makes exact outputs depend on GPU, driver and library
versions; ours are recorded in [`results/full/environment.txt`](results/full/environment.txt).

**2. Score and analyze** the outputs (CPU only). The commands below re-score the saved
results in `results/full/`; replace the path with `results/rerun` to score a new run.

```bash
python -m generation.score_results --results results/full    # writes <cond>.scored.jsonl
python -m generation.analyze --results results/full          # figures in results/full/figures/
python scripts/analyze_failures.py --results results/full    # tables + figure in results/full/analysis/
```

To score a single output in Python:

```python
import json
from evalkit.scorer import score

items = {json.loads(l)["id"]: json.loads(l) for l in open("data/prompts.jsonl")}
item = items["MC-01"]
registry = json.load(open(f"data/registries/{item['home_id']}.json"))
print(score(model_output_text, item, registry))   # {"label": "logic", "detail": "..."}
```

## Where the results live

| Path | What it is |
|---|---|
| `results/full/{A,B,C}.jsonl` | Raw outputs used in the paper, one line per prompt (log format in [`generation/README.md`](generation/README.md)) |
| `results/full/{A,B,C}.scored.jsonl` | Scored labels |
| `results/full/analysis/` | Labels by category, loud vs silent failures, paired transitions, McNemar tests, adversarial outcomes |
| `results/full/figures/` | Cost, retry and failure-type figures |
| `results/full/config_*.json`, `environment.txt` | Exact config, GPU and library versions, git commit |
| `results/pilot/` | 8-prompt pilot run with the same settings |

## Layout

**Read [`SPEC.md`](SPEC.md) first**; it defines the output format, registries, error
classes and gold rules shared by the generation and evaluation code.

| Path | What it is |
|---|---|
| `SPEC.md` | Output format, registry format, error classes, gold format, interfaces |
| `data/registries/h*.json` | 5 homes adapted from HomeBench (+ sensors, TV, duplicates) |
| `data/prompts.yaml` | Benchmark prompts with gold rules and scenarios (edit this) |
| `data/prompts.jsonl` | Compiled from the YAML by `check_prompts.py` (don't edit) |
| `evalkit/validator.py` | Syntax + schema checks; reference for the Condition B grammar |
| `evalkit/simulator.py` | Replays scenarios against a rule |
| `evalkit/scorer.py` | Ordered scoring: syntax → schema → entity → logic → correct |
| `run.py` | Command-line entry point for generation (resumable) |
| `generation/config.yaml` | Model, thinking flag (off), seed, sampling, token budget, retry limit |
| `generation/prompts.py` | Prompt builder (identical across conditions; C appends feedback on retries) |
| `generation/grammar.py` | Per-home JSON Schema for Condition B, mirrors `evalkit/validator.py` |
| `generation/grammar_check.py` | Grammar compile time per home and gold-rule acceptance |
| `generation/backends.py`, `generation/runner.py` | Model backends (real + mock) and the A/B/C loop with JSONL logging |
| `generation/modal_app.py` | Runs the pipeline on a Modal cloud GPU |
| `generation/score_results.py` | Scores whole results files with `evalkit.scorer.score` |
| `generation/analyze.py` | B vs C cost figure, retry histogram, failure-type stacked bar |
| `scripts/check_prompts.py` | Validates prompts, compiles JSONL |
| `scripts/build_registries.py` | Rebuilds registries from HomeBench |
| `scripts/analyze_failures.py` | Failure-mode analysis: per-category labels, loud vs silent failures, paired transitions, exact McNemar tests, adversarial outcomes |
| `tests/` | Tests for the evaluation kit and the generation side |

More detail on the generation side (flags, log format, grammar design):
[`generation/README.md`](generation/README.md).

## Adding prompts

Append to `data/prompts.yaml` and run `python scripts/check_prompts.py`. Every
non-adversarial item needs a gold rule that scores `correct`. Any item with a
condition needs a **negative** scenario (one where the rule must not fire); the
checker fails the item if dropping its conditions doesn't break any scenario.

Rebuilding the registries needs a HomeBench clone:

```bash
git clone --depth 1 https://github.com/BITHLP/HomeBench.git ../HomeBench
python scripts/build_registries.py ../HomeBench/dataset/home_status_method.jsonl data/registries
```

## Credits and license

The five home registries in `data/registries/` are adapted from **HomeBench**:
Silin Li, Yuhang Guo, Jiashu Yao, Zeming Liu and Haifeng Wang. 2025. *HomeBench:
Evaluating LLMs in Smart Homes with Valid and Invalid Instructions Across Single and
Multiple Devices.* In Proceedings of ACL 2025 (Long Papers), pages 12230–12250.
[aclanthology.org/2025.acl-long.597](https://aclanthology.org/2025.acl-long.597) ·
[github.com/BITHLP/HomeBench](https://github.com/BITHLP/HomeBench).

Our code is released under the [MIT License](LICENSE). The HomeBench repository does not
state a license, so the files in `data/registries/` are not covered by our MIT license
and remain under HomeBench's terms.

## AI use

AI coding assistants (Claude Code) were used during development.
