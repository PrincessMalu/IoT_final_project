"""Tests for generation/runner.py using fake backends (no model)."""
import json
from pathlib import Path

import pytest

from generation.backends import MockBackend
from generation.config import config_hash, load_config
from generation.runner import load_jsonl, run_condition, run_item

ROOT = Path(__file__).resolve().parent.parent
ITEMS = load_jsonl(ROOT / "data/prompts.jsonl")
REGS = {p.stem: json.loads(p.read_text()) for p in (ROOT / "data/registries").glob("*.json")}
CFG = load_config()
H = config_hash(CFG)
SPEC_FIELDS = {"id", "condition", "output", "attempts", "prompt_tokens", "completion_tokens",
               "latency_s", "retry_errors"}
EXTRA_FIELDS = {"home_id", "category", "parsed_output", "abstained", "num_retries", "seed",
                "config_hash", "attempt_history"}


class AlwaysBad(MockBackend):
    """Backend that never produces valid JSON."""
    def generate(self, messages, grammar=None):
        self.calls = getattr(self, "calls", []) + [messages]
        return {"text": "not json", "reasoning": None, "prompt_tokens": 10,
                "completion_tokens": 2, "latency_s": 0.5}


def test_record_has_exactly_agreed_fields():
    rec = run_item("A", ITEMS[0], REGS[ITEMS[0]["home_id"]], MockBackend(ITEMS, "A"), CFG, H)
    assert set(rec) == SPEC_FIELDS | EXTRA_FIELDS


def test_c_stops_after_retry_limit_and_sums_costs():
    be = AlwaysBad(ITEMS, "C")
    rec = run_item("C", ITEMS[0], REGS[ITEMS[0]["home_id"]], be, CFG, H)
    assert rec["attempts"] == 4 and rec["num_retries"] == 3 and len(rec["retry_errors"]) == 3
    assert rec["completion_tokens"] == 8 and rec["latency_s"] == 2.0
    assert rec["parsed_output"] is None and rec["abstained"] is False
    # Same base prompt every attempt; feedback is only appended.
    assert all(m[:2] == be.calls[0][:2] for m in be.calls) and len(be.calls[-1]) == 2 + 2 * 3


def test_a_and_b_never_retry():
    for cond in "AB":
        rec = run_item(cond, ITEMS[0], REGS[ITEMS[0]["home_id"]], AlwaysBad(ITEMS, cond), CFG, H)
        assert rec["attempts"] == 1 and rec["retry_errors"] == []


def test_resume_skips_logged_and_drops_partial_line(tmp_path):
    run_condition("A", ITEMS[:3], REGS, MockBackend(ITEMS, "A"), CFG, H, tmp_path)
    with open(tmp_path / "A.jsonl", "a") as f:
        f.write('{"id": "half-writ')            # simulated crash mid-write
    run_condition("A", ITEMS, REGS, MockBackend(ITEMS, "A"), CFG, H, tmp_path)
    ids = [r["id"] for r in load_jsonl(tmp_path / "A.jsonl")]
    assert ids == [it["id"] for it in ITEMS]   # each prompt exactly once, in order


def test_refuses_to_mix_configs(tmp_path):
    run_condition("A", ITEMS[:1], REGS, MockBackend(ITEMS, "A"), CFG, H, tmp_path)
    with pytest.raises(SystemExit):
        run_condition("A", ITEMS, REGS, MockBackend(ITEMS, "A"), CFG, "otherhash", tmp_path)


def test_cli_saves_resolved_config(tmp_path):
    import subprocess, sys
    subprocess.run([sys.executable, "run.py", "--condition", "A", "--prompts", "data/prompts.jsonl",
                    "--out", str(tmp_path), "--mock", "--dtype", "float16", "--limit", "1"],
                   cwd=ROOT, check=True, capture_output=True)
    (cfg_file,) = tmp_path.glob("config_*.json")
    saved = json.loads(cfg_file.read_text())
    assert saved["dtype"] == "float16" and saved["mock"] is True
    assert load_jsonl(tmp_path / "A.jsonl")[0]["config_hash"] == cfg_file.stem.removeprefix("config_")
