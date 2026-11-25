"""Record the run environment (GPUs, library versions, git commit) for the Method section.

Usage: python -m generation.envinfo [--out results/pilot/environment.txt]
"""
import argparse
import importlib.metadata as md
import platform
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def report():
    """Multi-line text describing the GPUs, Python/library versions and git state."""
    import torch
    lines = [f"python: {platform.python_version()}",
             f"torch: {torch.__version__} (CUDA {torch.version.cuda})"]
    if torch.cuda.is_available():
        for i in range(torch.cuda.device_count()):
            p = torch.cuda.get_device_properties(i)
            lines.append(f"gpu {i}: {p.name} ({p.total_memory / 2**30:.1f} GiB, "
                         f"compute capability {p.major}.{p.minor})")
        lines.append(f"bf16 supported: {torch.cuda.is_bf16_supported()}")
    else:
        lines.append("gpu: none")
    for pkg in ("transformers", "accelerate", "xgrammar"):
        lines.append(f"{pkg}: {md.version(pkg)}")

    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    commit = git("rev-parse", "HEAD") or "unknown"
    lines.append(f"git: {commit}" + (" (UNCOMMITTED CHANGES)" if git("status", "--porcelain", "--untracked-files=no") else ""))
    return "\n".join(lines) + "\n"


def main():
    """Print the report and optionally save it."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args()
    text = report()
    print(text, end="")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text)


if __name__ == "__main__":
    main()
