"""Run the generation pipeline on a Modal cloud GPU (free Starter plan credits).

    python -m modal run generation/modal_app.py                      # pilot: A, B, C on all prompts
    python -m modal run generation/modal_app.py --conditions B --out pilot --ids MC-01

What happens:
  - Modal builds a Linux image with generation/requirements.txt (pinned versions) and
    uploads this repo (minus .venv, .git, results*).
  - One L4 GPU (24 GB) runs `run.py` once per condition. Results are written to the
    Modal volume "iot-results" under <out>/ and committed after every condition, so a
    crash or timeout loses at most the prompt in progress; rerunning the same command
    resumes (run.py skips logged prompts).
  - The Hugging Face model cache lives on the volume "iot-hf-cache", so Qwen3-8B
    (~16 GB) is downloaded only once.
  - When done, the result files are copied to results/<out>/ on your computer, with
    environment.txt (GPU, versions, git commit) for the Method section.
"""
import subprocess
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parent.parent
REMOTE = "/root/project"
GPU = "L4"

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements(str(ROOT / "generation/requirements.txt"))
    .env({"HF_HOME": "/cache/hf", "PYTHONUNBUFFERED": "1", "TOKENIZERS_PARALLELISM": "false"})
    .add_local_dir(ROOT, REMOTE, ignore=[".venv", ".git", "results*", "**/__pycache__", ".pytest_cache",
                                         "**/*.ipynb"])
)
hf_cache = modal.Volume.from_name("iot-hf-cache", create_if_missing=True)
results_vol = modal.Volume.from_name("iot-results", create_if_missing=True)
app = modal.App("iot-rule-generation", image=image)


def _environment_report(git_info):
    """GPU, library versions and git state, for the Method section."""
    import importlib.metadata as md
    import platform

    import torch
    props = torch.cuda.get_device_properties(0)
    lines = [f"gpu: {props.name} ({props.total_memory / 2**30:.1f} GiB)",
             f"python: {platform.python_version()}", f"torch: {torch.__version__} (CUDA {torch.version.cuda})"]
    lines += [f"{p}: {md.version(p)}" for p in ("transformers", "accelerate", "xgrammar")]
    lines.append(git_info)
    return "\n".join(lines) + "\n"


@app.function(gpu=GPU, volumes={"/cache": hf_cache, "/results": results_vol}, timeout=4 * 60 * 60)
def generate(conditions: list, out: str, extra: list, git_info: str) -> dict:
    """Run each condition with run.py on the GPU; return {relative path: file text} of <out>/."""
    out_dir = Path("/results") / out
    out_dir.mkdir(parents=True, exist_ok=True)
    report = _environment_report(git_info)
    print(report)
    (out_dir / "environment.txt").write_text(report)
    for cond in conditions:
        cmd = ["python", "run.py", "--condition", cond, "--prompts", "data/prompts.jsonl",
               "--out", str(out_dir), *extra]
        subprocess.run(cmd, cwd=REMOTE, check=True)
        results_vol.commit()   # keep finished conditions even if a later one fails
        hf_cache.commit()      # keep the downloaded model for the next run
    return {str(p.relative_to(out_dir)): p.read_text(encoding="utf-8")
            for p in out_dir.rglob("*") if p.is_file()}


@app.function(timeout=10 * 60)
def check() -> str:
    """CPU-only sanity check in the cloud image: run the test suite and the grammar timing."""
    tests = subprocess.run(["python", "-m", "pytest", "-q"], cwd=REMOTE, capture_output=True, text=True)
    grammar = subprocess.run(["python", "-m", "generation.grammar_check"], cwd=REMOTE,
                             capture_output=True, text=True)
    return tests.stdout[-600:] + "\n" + grammar.stdout


def _git_info():
    """Commit hash and whether the working tree has uncommitted changes."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = git("status", "--porcelain", "--untracked-files=no")
    return f"git: {git('rev-parse', 'HEAD')}" + (" (UNCOMMITTED CHANGES)" if dirty else " (clean)")


@app.local_entrypoint()
def main(conditions: str = "A,B,C", out: str = "pilot", limit: int = 0, ids: str = "", only_check: bool = False):
    """Run on Modal and copy the results to results/<out>/ locally."""
    if only_check:
        print(check.remote())
        return
    extra = []
    if limit:
        extra += ["--limit", str(limit)]
    if ids:
        extra += ["--ids", *ids.split(",")]
    git_info = _git_info()
    if "UNCOMMITTED" in git_info:
        print("WARNING: you have uncommitted changes; the run uses your local files as they are now.")
    files = generate.remote(conditions.split(","), out, extra, git_info)
    local = ROOT / "results" / out
    for rel, text in files.items():
        (local / rel).parent.mkdir(parents=True, exist_ok=True)
        (local / rel).write_text(text, encoding="utf-8")
    print(f"Copied {len(files)} files to {local}")
