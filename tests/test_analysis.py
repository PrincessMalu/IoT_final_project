"""End-to-end: mock run -> score_results -> analyze, all offline."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True, capture_output=True)


def test_mock_pipeline_end_to_end(tmp_path):
    run("run.py", "--condition", "A", "B", "C", "--prompts", "data/prompts.jsonl", "--out", str(tmp_path), "--mock")
    run("-m", "generation.score_results", "--results", str(tmp_path))
    run("-m", "generation.analyze", "--results", str(tmp_path))
    figs = tmp_path / "figures"
    for name in ("cost_comparison", "retry_histogram", "failure_types"):
        assert (figs / f"{name}.pdf").exists() and (figs / f"{name}.png").exists()
    # Mock B always emits gold/abstention, so the evalkit scorer must call all of it correct.
    n = len((ROOT / "data" / "prompts.jsonl").read_text().splitlines())
    assert f"B,0,0,0,0,{n}" in (figs / "failure_types.csv").read_text().replace("\r", "")
