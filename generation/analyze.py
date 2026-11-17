"""Cost and failure analysis from the generation logs.

Usage: python -m generation.analyze --results results --figures results/figures

Writes (each figure as PDF and PNG, each with a CSV of the plotted numbers):
  cost_comparison  B vs C: mean prompt tokens, completion tokens, latency per prompt
  retry_histogram  C: number of retries, split by whether the final output validated
  failure_types    stacked bar of scorer labels per condition (needs *.scored.jsonl,
                   from `python -m generation.score_results`; skipped otherwise)
plus cost_summary.csv with A, B and C side by side.
"""
import argparse
import csv
import statistics as st
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from generation.runner import load_jsonl  # noqa: E402

# Reference categorical palette (dataviz skill), fixed per entity across all figures.
COND_COLOR = {"A": "#2a78d6", "B": "#eb6834", "C": "#1baf7a"}
COND_NAME = {"A": "A: unconstrained", "B": "B: constrained", "C": "C: check & retry"}
LABELS = ["syntax", "schema", "entity", "logic", "correct"]   # scorer order
LABEL_COLOR = {"syntax": "#2a78d6", "schema": "#eb6834", "entity": "#1baf7a",
               "logic": "#eda100", "correct": "#c3c2b7"}
INK, MUTED, SURFACE = "#0b0b0b", "#52514e", "#fcfcfb"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.grid.axis": "y",
    "grid.color": "#e4e3df", "grid.linewidth": 0.6, "axes.axisbelow": True,
    "font.size": 9, "axes.titlesize": 10, "pdf.fonttype": 42,
})


def save(fig, figures, name):
    """Save a figure as PDF and PNG."""
    for ext in ("pdf", "png"):
        fig.savefig(figures / f"{name}.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)


def write_csv(path, header, rows):
    """Write rows (lists) under a header to a CSV file."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def cost_summary(logs, figures):
    """Per-condition means/medians of tokens, latency and retries -> cost_summary.csv."""
    rows = []
    for cond, recs in logs.items():
        def col(k):
            return [r[k] for r in recs]
        rows.append([cond, len(recs),
                     round(st.mean(col("prompt_tokens")), 1), round(st.mean(col("completion_tokens")), 1),
                     round(st.median(col("completion_tokens")), 1),
                     round(st.mean([r["prompt_tokens"] + r["completion_tokens"] for r in recs]), 1),
                     round(st.mean(col("latency_s")), 3), round(st.median(col("latency_s")), 3),
                     round(st.mean(col("num_retries")), 3), round(sum(col("latency_s")), 2)])
    write_csv(figures / "cost_summary.csv",
              ["condition", "n", "mean_prompt_tokens", "mean_completion_tokens", "median_completion_tokens",
               "mean_total_tokens", "mean_latency_s", "median_latency_s", "mean_retries", "total_latency_s"],
              rows)


def cost_figure(logs, figures):
    """B vs C small multiples (one measure per panel, no shared axis): mean bar + per-prompt dots."""
    conds = [c for c in ("B", "C") if c in logs]
    if not conds:
        return
    measures = [("prompt_tokens", "Prompt tokens"), ("completion_tokens", "Completion tokens"),
                ("latency_s", "Latency (s)")]
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.6))
    rows = []
    for ax, (key, title) in zip(axes, measures):
        for i, c in enumerate(conds):
            vals = [r[key] for r in logs[c]]
            m = st.mean(vals)
            rows.append([c, key, round(m, 3)])
            ax.bar(i, m, width=0.5, color=COND_COLOR[c], edgecolor=SURFACE, linewidth=1)
            jitter = [(j % 5 - 2) * 0.04 for j in range(len(vals))]
            ax.scatter([i + d for d in jitter], vals, s=10, color=INK, alpha=0.55, zorder=3, linewidths=0)
            ax.annotate(f"{m:,.0f}" if key != "latency_s" else f"{m:.1f}", (i, m), xytext=(0, 3),
                        textcoords="offset points", ha="center", va="bottom", color=INK, fontsize=8)
        ax.set_xticks(range(len(conds)), [COND_NAME[c] for c in conds], fontsize=8)
        ax.set_title(title, loc="left", color=INK)
        ax.set_ylim(bottom=0)
    fig.suptitle("Cost per prompt, B vs C (bar = mean, dots = individual prompts)",
                 x=0.01, ha="left", fontsize=10, color=INK)
    fig.tight_layout()
    save(fig, figures, "cost_comparison")
    write_csv(figures / "cost_comparison.csv", ["condition", "measure", "mean"], rows)


def retry_histogram(logs, figures, retry_limit):
    """C only: prompts per retry count, stacked by whether the final output validated."""
    if "C" not in logs:
        return
    ks = list(range(retry_limit + 1))
    ok = [sum(r["num_retries"] == k and r["attempt_history"][-1]["stage"] == "ok" for r in logs["C"]) for k in ks]
    bad = [sum(r["num_retries"] == k and r["attempt_history"][-1]["stage"] != "ok" for r in logs["C"]) for k in ks]
    fig, ax = plt.subplots(figsize=(3.6, 2.6))
    ax.bar(ks, ok, width=0.6, color=COND_COLOR["C"], edgecolor=SURFACE, linewidth=1, label="final output valid")
    ax.bar(ks, bad, width=0.6, bottom=ok, color="#6250d6", edgecolor=SURFACE, linewidth=1,
           label="still invalid after last try")
    for k, a, b in zip(ks, ok, bad):
        if a + b:
            ax.annotate(str(a + b), (k, a + b), xytext=(0, 3), textcoords="offset points",
                        ha="center", va="bottom", fontsize=8, color=INK)
    ax.set_xticks(ks)
    ax.set_xlabel("Retries used (Condition C)")
    ax.set_ylabel("Prompts")
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.set_ylim(0, max(a + b for a, b in zip(ok, bad)) * 1.2 + 0.5)
    ax.legend(frameon=False, fontsize=7, ncol=2, loc="upper left", bbox_to_anchor=(0, -0.22))
    ax.set_title("Retry counts", loc="left", color=INK)
    fig.tight_layout()
    save(fig, figures, "retry_histogram")
    write_csv(figures / "retry_histogram.csv", ["retries", "final_valid", "final_invalid"],
              [[k, a, b] for k, a, b in zip(ks, ok, bad)])


def failure_figure(results, figures):
    """Stacked bar of scorer labels per condition (share of prompts), from *.scored.jsonl."""
    scored = {c: load_jsonl(p) for c in "ABC" if (p := results / f"{c}.scored.jsonl").exists()}
    if not scored:
        print("no *.scored.jsonl yet: run `python -m generation.score_results` first; skipping failure_types")
        return
    conds = list(scored)
    counts = {c: [sum(r["label"] == lab for r in scored[c]) for lab in LABELS] for c in conds}
    fig, ax = plt.subplots(figsize=(4.8, 2.8))
    for i, c in enumerate(conds):
        n, left = len(scored[c]), 0.0
        for lab, k in zip(LABELS, counts[c]):
            if not k:
                continue
            w = k / n
            ax.barh(i, w, left=left, height=0.55, color=LABEL_COLOR[lab], edgecolor=SURFACE, linewidth=1.5,
                    label=lab if i == next(j for j, cc in enumerate(conds) if counts[cc][LABELS.index(lab)]) else None)
            if w >= 0.08:
                ax.text(left + w / 2, i, str(k), ha="center", va="center", fontsize=8, color=INK)
            left += w
    ax.set_yticks(range(len(conds)), [f"{COND_NAME[c]} (n={len(scored[c])})" for c in conds])
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.grid(axis="x")
    ax.grid(axis="y", visible=False)
    handles, labels = ax.get_legend_handles_labels()
    order = [labels.index(lab) for lab in LABELS if lab in labels]
    ax.legend([handles[j] for j in order], [labels[j] for j in order], frameon=False, fontsize=7,
              ncol=5, loc="upper left", bbox_to_anchor=(0, -0.12))
    ax.set_title("Outcome per condition (first failing check, else correct)", loc="left", color=INK)
    fig.tight_layout()
    save(fig, figures, "failure_types")
    write_csv(figures / "failure_types.csv", ["condition"] + LABELS, [[c] + counts[c] for c in conds])


def main():
    """Load logs, check pairing, and write all tables and figures."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--figures", default=None, help="default: <results>/figures")
    ap.add_argument("--retry-limit", type=int, default=3)
    args = ap.parse_args()
    results = Path(args.results)
    figures = Path(args.figures) if args.figures else results / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    logs = {c: load_jsonl(p) for c in "ABC" if (p := results / f"{c}.jsonl").exists()}
    if not logs:
        raise SystemExit(f"no results in {results}")
    ids = {c: {r["id"] for r in recs} for c, recs in logs.items()}
    if len({frozenset(v) for v in ids.values()}) > 1:
        print("WARNING: conditions cover different prompts, comparisons are not paired:",
              {c: len(v) for c, v in ids.items()})
    if len({r["config_hash"] for recs in logs.values() for r in recs}) > 1:
        print("WARNING: results come from more than one config_hash")
    cost_summary(logs, figures)
    cost_figure(logs, figures)
    retry_histogram(logs, figures, args.retry_limit)
    failure_figure(results, figures)
    print(f"wrote tables and figures to {figures}")


if __name__ == "__main__":
    main()
