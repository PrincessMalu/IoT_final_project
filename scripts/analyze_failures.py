"""Failure-mode analysis of scored results (complements generation/analyze.py).

Answers the paper's questions from the scored labels:
  1. Labels per condition, overall and per prompt category.
  2. Loud vs silent failures per condition. Loud = syntax or schema (the hub or the
     validator rejects the output). Silent = entity or logic (the output passes
     validation but does the wrong thing).
  3. Paired transitions between conditions (e.g. A -> B): what happens under B to
     each prompt that failed loudly under A?
  4. Exact McNemar tests on the paired outcomes:
       primary:      A vs B on validity   (valid = passes syntax and schema)
                     B vs C on correctness
       supplementary: A vs B and A vs C on correctness, A vs C on validity
  5. Adversarial outcomes: abstained (correct), substituted a real device (entity),
     produced a rule anyway (entity: a substitute device or a dropped capability), or
     failed validation (syntax / schema), with the entities each condition used.

Input: <results>/<cond>.scored.jsonl from `python -m generation.score_results`
(labels are taken as scored, so results stay tied to the registries they were
scored against). <results>/<cond>.jsonl is read, if present, for the entities
used in adversarial outputs.

Usage: python scripts/analyze_failures.py --results results/full [--out DIR]
Writes to <results>/analysis/ by default:
  summary.md                    every table below, for reading and pasting
  labels_by_category.csv        condition, category, label counts
  loud_silent.csv               condition, n, loud, silent, correct, silent share of failures
  paired_labels.csv             one row per prompt: id, category, label under each condition
  transitions_<X>_<Y>.csv       label under X (rows) x label under Y (columns)
  mcnemar.csv                   comparison, outcome, n, both, x_only, y_only, neither, p
  adversarial.csv               condition, id, outcome, label, entities used
  labels_by_category.pdf/.png   small multiples: one panel per category, A/B/C stacked by label
"""
import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

LABELS = ["syntax", "schema", "entity", "logic", "correct"]   # scorer order
LOUD, SILENT = {"syntax", "schema"}, {"entity", "logic"}
CATEGORIES = ["single_trigger", "multi_condition", "entity_ambiguous", "adversarial"]
CATEGORY_NAME = {"single_trigger": "Single-Trigger", "multi_condition": "Multi-Condition",
                 "entity_ambiguous": "Entity-Ambiguous", "adversarial": "Adversarial"}
CONDITIONS = ["A", "B", "C"]

OUTCOMES = {
    "valid": lambda lab: lab not in LOUD,      # passes syntax and schema
    "correct": lambda lab: lab == "correct",
}
TESTS = [  # (x, y, outcome, primary?)
    ("A", "B", "valid", True),
    ("B", "C", "correct", True),
    ("A", "B", "correct", False),
    ("A", "C", "valid", False),
    ("A", "C", "correct", False),
]


# ---- loading -------------------------------------------------------------------

def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def load_results(results):
    """{cond: {id: scored row}} and {cond: {id: raw log record}} for conditions present."""
    results = Path(results)
    scored, raw = {}, {}
    for c in CONDITIONS:
        p = results / f"{c}.scored.jsonl"
        if p.exists():
            scored[c] = {r["id"]: r for r in load_jsonl(p)}
            q = results / f"{c}.jsonl"
            if q.exists():
                raw[c] = {r["id"]: r for r in load_jsonl(q)}
    if not scored:
        raise SystemExit(f"no *.scored.jsonl in {results}; run `python -m generation.score_results "
                         f"--results {results}` first")
    return scored, raw


def paired_ids(scored):
    """Prompt ids present in every condition (warns if the conditions differ)."""
    sets = [set(rows) for rows in scored.values()]
    common = set.intersection(*sets)
    if any(s != common for s in sets):
        print("WARNING: conditions cover different prompts; paired analyses use the "
              f"{len(common)} shared ones:", {c: len(r) for c, r in scored.items()}, file=sys.stderr)
    return sorted(common, key=_id_key)


def _id_key(i):
    prefix, _, num = i.rpartition("-")
    order = {"ST": 0, "MC": 1, "EA": 2, "ADV": 3}
    return (order.get(prefix, 9), prefix, int(num) if num.isdigit() else 0)


# ---- tables --------------------------------------------------------------------

def label_counts(rows):
    c = Counter(r["label"] for r in rows)
    return [c.get(lab, 0) for lab in LABELS]


def labels_by_category(scored):
    """Rows of (condition, category, n, *label counts), categories then 'all'."""
    out = []
    for cond, rows in scored.items():
        for cat in CATEGORIES + ["all"]:
            sel = [r for r in rows.values() if cat == "all" or r["category"] == cat]
            if sel:
                out.append([cond, cat, len(sel)] + label_counts(sel))
    return out


def loud_silent(scored):
    """Rows of (condition, n, loud, silent, correct, silent share of failures)."""
    out = []
    for cond, rows in scored.items():
        labs = [r["label"] for r in rows.values()]
        loud = sum(lab in LOUD for lab in labs)
        silent = sum(lab in SILENT for lab in labs)
        failures = loud + silent
        share = round(silent / failures, 3) if failures else None
        out.append([cond, len(labs), loud, silent, len(labs) - failures, share])
    return out


def transition_matrix(scored, x, y, ids):
    """counts[label_x][label_y] over paired prompts."""
    m = {a: {b: 0 for b in LABELS} for a in LABELS}
    for i in ids:
        m[scored[x][i]["label"]][scored[y][i]["label"]] += 1
    return m


def loud_fate(scored, x, y, ids):
    """For prompts that fail loudly under x: Counter of their label under y."""
    return Counter(scored[y][i]["label"] for i in ids if scored[x][i]["label"] in LOUD)


def mcnemar_exact(xs, ys):
    """Exact two-sided McNemar test on paired booleans.

    Returns (both, x_only, y_only, neither, p). Discordant pairs x_only = b and
    y_only = c; under H0 b ~ Binomial(b + c, 0.5), p = min(1, 2 * P(X <= min(b, c))).
    """
    both = sum(a and b for a, b in zip(xs, ys))
    x_only = sum(a and not b for a, b in zip(xs, ys))
    y_only = sum(b and not a for a, b in zip(xs, ys))
    neither = len(xs) - both - x_only - y_only
    n = x_only + y_only
    if n == 0:
        return both, x_only, y_only, neither, 1.0
    k = min(x_only, y_only)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return both, x_only, y_only, neither, min(1.0, 2 * tail)


def mcnemar_rows(scored, ids):
    rows = []
    for x, y, outcome, primary in TESTS:
        if x in scored and y in scored:
            f = OUTCOMES[outcome]
            xs = [f(scored[x][i]["label"]) for i in ids]
            ys = [f(scored[y][i]["label"]) for i in ids]
            both, xo, yo, nei, p = mcnemar_exact(xs, ys)
            rows.append([f"{x} vs {y}", outcome, "primary" if primary else "supplementary",
                         len(ids), sum(xs), sum(ys), both, xo, yo, nei, round(p, 4)])
    return rows


def rule_entities(rec):
    """Entities referenced by a parsed automation (empty for abstentions / unparsed)."""
    o = (rec or {}).get("parsed_output")
    if not isinstance(o, dict) or "unsupported" in o:
        return []
    ids = [t.get("entity_id") for t in o.get("triggers") or [] if isinstance(t, dict)]
    ids += [c.get("entity_id") for c in o.get("conditions") or [] if isinstance(c, dict)]
    ids += [((a.get("target") or {}).get("entity_id")) for a in o.get("actions") or [] if isinstance(a, dict)]
    return sorted({i for i in ids if isinstance(i, str)})


def adversarial(scored, raw):
    """Per condition: counts of abstained / produced a rule / invalid, and per-prompt detail."""
    summary, detail = [], []
    for cond, rows in scored.items():
        adv = sorted((r for r in rows.values() if r["category"] == "adversarial"), key=lambda r: _id_key(r["id"]))
        if not adv:
            continue
        labs = Counter(r["label"] for r in adv)
        summary.append([cond, len(adv), labs.get("correct", 0), labs.get("entity", 0),
                        labs.get("syntax", 0) + labs.get("schema", 0)])
        for r in adv:
            outcome = {"correct": "abstained", "entity": "rule instead"}.get(r["label"], "invalid")
            ents = rule_entities(raw.get(cond, {}).get(r["id"]))
            detail.append([cond, r["id"], outcome, r["label"], " ".join(ents)])
    return summary, detail


# ---- output --------------------------------------------------------------------

def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def md_table(header, rows):
    fmt = lambda v: "–" if v is None else str(v)
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in rows]
    return "\n".join(lines)


def figure(scored, out):
    """Small multiples: one panel per category; within it one stacked bar per condition."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # Same label colors as generation/analyze.py so the two sets of figures match.
    color = {"syntax": "#2a78d6", "schema": "#eb6834", "entity": "#1baf7a",
             "logic": "#eda100", "correct": "#c3c2b7"}
    ink, muted, surface = "#0b0b0b", "#52514e", "#fcfcfb"
    plt.rcParams.update({"font.size": 8, "pdf.fonttype": 42, "axes.titlesize": 9})

    conds = [c for c in CONDITIONS if c in scored]
    cats = [c for c in CATEGORIES if any(r["category"] == c for rows in scored.values() for r in rows.values())]
    fig, axes = plt.subplots(len(cats), 1, figsize=(5.2, 0.55 + 0.62 * len(cats) * len(conds) / 3 * 1.6),
                             sharex=True, facecolor=surface)
    axes = [axes] if len(cats) == 1 else list(axes)
    for ax, cat in zip(axes, cats):
        ax.set_facecolor(surface)
        n_max = 0
        for row, cond in enumerate(conds):
            sel = [r for r in scored[cond].values() if r["category"] == cat]
            n_max = max(n_max, len(sel))
            left = 0
            for lab, k in zip(LABELS, label_counts(sel)):
                if not k:
                    continue
                ax.barh(row, k, left=left, height=0.62, color=color[lab],
                        edgecolor=surface, linewidth=2)   # 2px surface gap between segments
                ax.text(left + k / 2, row, str(k), ha="center", va="center", fontsize=7, color=ink)
                left += k
        ax.set_yticks(range(len(conds)), conds, color=ink)
        ax.invert_yaxis()
        ax.set_xlim(0, n_max)
        ax.set_title(CATEGORY_NAME[cat], loc="left", color=ink, pad=3)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color(muted)
        ax.tick_params(axis="y", length=0)
        ax.tick_params(axis="x", colors=muted)
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    axes[-1].set_xlabel("Prompts", color=ink)
    handles = [plt.Rectangle((0, 0), 1, 1, color=color[lab]) for lab in LABELS]
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.suptitle("Outcome by prompt category (A unconstrained, B constrained, C check & retry)",
                 x=0.01, y=0.995, ha="left", fontsize=9, color=ink)
    fig.legend(handles, LABELS, loc="upper left", bbox_to_anchor=(0.005, 0.965), ncol=5, frameon=False,
               fontsize=7, handlelength=1, columnspacing=1.2)
    for ext in ("pdf", "png"):
        fig.savefig(out / f"labels_by_category.{ext}", dpi=200, bbox_inches="tight", facecolor=surface)
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", default="results/full")
    ap.add_argument("--out", default=None, help="default: <results>/analysis")
    ap.add_argument("--no-figure", action="store_true")
    args = ap.parse_args(argv)
    out = Path(args.out) if args.out else Path(args.results) / "analysis"
    out.mkdir(parents=True, exist_ok=True)

    scored, raw = load_results(args.results)
    ids = paired_ids(scored)
    conds = list(scored)
    md = [f"# Failure analysis: `{args.results}`", "",
          f"{len(ids)} paired prompts, conditions {', '.join(conds)}. Labels are the first failing "
          "check (syntax → schema → entity → logic), else correct. Loud = syntax or schema; "
          "silent = entity or logic.", ""]

    rows = labels_by_category(scored)
    write_csv(out / "labels_by_category.csv", ["condition", "category", "n"] + LABELS, rows)
    md += ["## Labels by condition and category", "",
           md_table(["condition", "category", "n"] + LABELS, rows), ""]

    rows = loud_silent(scored)
    write_csv(out / "loud_silent.csv", ["condition", "n", "loud", "silent", "correct",
                                        "silent_share_of_failures"], rows)
    md += ["## Loud vs silent failures", "",
           md_table(["condition", "n", "loud", "silent", "correct", "silent share of failures"], rows), ""]

    paired = [[i, scored[conds[0]][i]["category"]] + [scored[c][i]["label"] for c in conds] for i in ids]
    write_csv(out / "paired_labels.csv", ["id", "category"] + conds, paired)

    md += ["## Paired transitions", ""]
    for x, y in [("A", "B"), ("A", "C"), ("B", "C")]:
        if x in scored and y in scored:
            m = transition_matrix(scored, x, y, ids)
            trows = [[a] + [m[a][b] for b in LABELS] for a in LABELS]
            write_csv(out / f"transitions_{x}_{y}.csv", [f"{x} \\ {y}"] + LABELS, trows)
            fate = loud_fate(scored, x, y, ids)
            n_loud = sum(fate.values())
            fate_txt = ", ".join(f"{lab} {fate[lab]}" for lab in LABELS if fate[lab]) or "none"
            md += [f"### {x} → {y} (rows: label under {x}, columns: label under {y})", "",
                   md_table([f"{x} \\ {y}"] + LABELS, trows), "",
                   f"Prompts that failed loudly under {x}: {n_loud}. Their label under {y}: {fate_txt}.", ""]

    rows = mcnemar_rows(scored, ids)
    header = ["comparison", "outcome", "role", "n", "x_count", "y_count", "both", "x_only", "y_only",
              "neither", "p_exact"]
    write_csv(out / "mcnemar.csv", header, rows)
    md += ["## Exact McNemar tests", "",
           "`x_only` / `y_only` are the discordant pairs (outcome holds under the first / second "
           "condition only). `valid` = passes syntax and schema. Two primary tests; no correction "
           "for multiple comparisons is applied.", "",
           md_table(header, rows), ""]

    summary, detail = adversarial(scored, raw)
    if summary:
        write_csv(out / "adversarial.csv", ["condition", "id", "outcome", "label", "entities_used"], detail)
        md += ["## Adversarial prompts", "",
               md_table(["condition", "n", "abstained (correct)", "rule instead of abstaining (entity)",
                         "invalid (syntax/schema)"], summary), "",
               "A rule instead of abstaining either substitutes a real device or drops the missing "
               "capability (for example turning a heater on instead of setting a temperature); "
               "the entities used show which.", "",
               md_table(["condition", "id", "outcome", "label", "entities used"], detail), ""]

    (out / "summary.md").write_text("\n".join(md), encoding="utf-8")
    if not args.no_figure:
        figure(scored, out)
    print(f"wrote analysis for {len(ids)} paired prompts ({', '.join(conds)}) to {out}")


if __name__ == "__main__":
    main()
