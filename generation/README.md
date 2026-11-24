# Generation side (Person 2)

Generates Home Assistant automations (JSON form, SPEC.md §3) from the benchmark
prompts under three conditions, logs every run, and analyzes cost and failures.
Uses `evalkit/` (validator, scorer) unchanged.

| Condition | What happens |
|---|---|
| A: unconstrained | Model generates freely from the prompt (rules + device list + request). |
| B: constrained | XGrammar masks tokens with a per-home JSON Schema: only valid structure, real entity IDs, supported services/data, or an abstention. |
| C: check & retry | Generate freely, run `evalkit.validator`, feed its errors back, retry up to 3 times. |

The prompt is identical across conditions; C only appends a feedback turn on retries.

## Files

| Path | What it is |
|---|---|
| `generation/config.yaml` | Model, thinking flag, seed, Qwen3 sampling, token budget, retry limit, grammar whitespace |
| `generation/prompts.py` | `build_messages(registry, command)`, `retry_messages(...)` |
| `generation/grammar.py` | `home_schema(registry)` and `GrammarCache` (per-home XGrammar compile, cached) |
| `generation/grammar_check.py` | Compile time per home + gold-rule acceptance with the real tokenizer |
| `generation/backends.py` | `HFBackend` (Transformers + XGrammar) and `MockBackend` (canned outputs) |
| `generation/runner.py` | Conditions A/B/C, JSONL logging, resume |
| `run.py` | Command line entry point |
| `generation/score_results.py` | Scores whole results files with `evalkit.scorer.score` |
| `generation/analyze.py` | B vs C cost figure, retry histogram, failure-type stacked bar (PDF + PNG + CSV) |
| `generation/colab_pilot.ipynb` | Colab notebook: install, load Qwen3-8B, run the pilot, score, plot |
| `generation/requirements.txt` | Pinned versions |

## Setup (local, CPU)

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r generation/requirements.txt   # Windows; use .venv/bin/python elsewhere
.venv/Scripts/python -m pytest -q        # evalkit tests + generation tests, no model needed
```

## Running

```bash
# Real run (GPU). Several conditions share one model load.
python run.py --condition A B C --prompts data/prompts.jsonl --out results

# Pipeline test with canned outputs (no model, seconds)
python run.py --condition A B C --prompts data/prompts.jsonl --out results_mock --mock

# Real code path on CPU with a small Qwen3 (slow, ~30 s per generation; code check only)
python run.py --condition B --prompts data/prompts.jsonl --out results_smoke \
    --model Qwen/Qwen3-0.6B --device-map cpu --ids MC-01

# Score and plot
python -m generation.score_results --results results
python -m generation.analyze --results results          # figures in results/figures/
```

Flags: `--thinking` turns on Qwen3 thinking mode; `--seed`, `--model` override the
config; `--limit N` / `--ids ...` select prompts. Any override changes `config_hash`.

**Resuming.** Each finished prompt is appended to `<out>/<condition>.jsonl` and flushed
immediately. Rerunning the same command skips logged prompts and drops a half-written
last line. A results file never mixes configs: if the config hash differs, the run stops
and asks for a different `--out`.

**Modal (free GPU credits).** `generation/modal_app.py` runs the same pipeline on a Modal L4
GPU and copies the results to `results/<out>/` locally, with `environment.txt` (GPU,
versions, git commit). After `python -m modal setup` (one-time login):

```bash
python -m modal run generation/modal_app.py --only-check        # tests + grammar timing in the cloud image (CPU)
python -m modal run generation/modal_app.py --conditions B --out smoke --ids MC-01   # one prompt on the GPU
python -m modal run generation/modal_app.py --out pilot          # pilot: A, B, C on all prompts
```

Results also stay on the Modal volume `iot-results`; rerunning the same command resumes.
The model is cached on the volume `iot-hf-cache`, so it downloads once.

**Kaggle (free, no card).** `generation/kaggle_pilot.ipynb` runs the pilot on Kaggle's free
2x T4 GPUs. T4s have no bfloat16, so it passes `--dtype float16` (all conditions). A smoke
test on one prompt stops the notebook if float16 output does not parse. Results land in
`/kaggle/working/results/` (notebook output), with `environment.txt` and `config_<hash>.json`.

Every run writes `config_<hash>.json` (the exact resolved config) into its `--out` folder.

**Colab.** Open `generation/colab_pilot.ipynb` with an L4 or A100 runtime (Qwen3-8B in
bf16 needs ~17 GB; a T4 is too small). The branch must be pushed to GitHub first.

## Log format (`results/<condition>.jsonl`, one line per prompt)

SPEC.md §6 fields, unchanged:
`id, condition, output, attempts (int), prompt_tokens, completion_tokens, latency_s, retry_errors`

Extra fields:
`home_id, category, parsed_output, abstained, num_retries, seed, config_hash, attempt_history`

- `output` is the final answer (for C: the last attempt). In thinking mode the
  `<think>` block is removed from `output` and kept in `attempt_history[i].reasoning`.
- For C, `prompt_tokens`, `completion_tokens` and `latency_s` are totals over all attempts.
- `retry_errors` is a list with one list of validator errors per failed attempt that
  triggered a retry (always `[]` for A and B).
- `parsed_output` is the parsed JSON object when the output parses (even if schema-invalid), else null.
- `abstained` is true only for a schema-valid abstention.
- `attempt_history[i]`: `output, reasoning, stage, errors, prompt_tokens, completion_tokens, latency_s`.

`results/<condition>.scored.jsonl` (from `score_results`): `id, condition, home_id, category, label, detail`.

## Condition B grammar

`home_schema(registry)` mirrors `evalkit/validator.py` and imports its service table:
entity fields are enums of the home's real IDs (numeric triggers/conditions: `sensor.*`
only; action targets: matching domain, actuators only), each service lists only entities
with the needed feature, data keys only where the entity supports them, per-entity
temperature ranges and hvac modes, and the abstention form. `tests/test_grammar.py`
checks grammar vs. validator on every service × entity pair in all five homes.

Left out (all make B stricter than the validator, never looser):
fixed key order; at most 32 consecutive whitespace characters (`grammar_any_whitespace: true`,
the default, lets B indent like A and C so token counts are comparable; `false` forces
compact JSON); no empty `"data": {}` on services without data keys.

Thinking mode (off by default): stage 1 generates freely up to `</think>`, stage 2
continues from there under the grammar, within the same total token budget.
