"""Tests for scripts/analyze_failures.py. Run: python -m pytest -q"""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("analyze_failures", ROOT / "scripts/analyze_failures.py")
af = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(af)


# ---- exact McNemar -------------------------------------------------------------

def test_mcnemar_hand_computed():
    # 5 discordant pairs all one way: p = 2 * (1/2)^5 = 0.0625
    assert af.mcnemar_exact([True] * 5, [False] * 5) == (0, 5, 0, 0, pytest.approx(0.0625))
    # 6 vs 1 discordant: P(X <= 1 | n=7) = 8/128, two-sided 0.125
    xs = [True] * 6 + [False] + [True] * 3
    ys = [False] * 6 + [True] + [True] * 3
    both, xo, yo, nei, p = af.mcnemar_exact(xs, ys)
    assert (both, xo, yo, nei) == (3, 6, 1, 0)
    assert p == pytest.approx(0.125)


def test_mcnemar_no_discordant_pairs():
    assert af.mcnemar_exact([True, False], [True, False])[-1] == 1.0


def test_mcnemar_is_symmetric_and_capped():
    a = af.mcnemar_exact([True, True, False], [False, True, True])
    b = af.mcnemar_exact([False, True, True], [True, True, False])
    assert a[-1] == b[-1] == 1.0


# ---- tables from synthetic scored results --------------------------------------

def _scored():
    rows = {
        "ST-01": ("single_trigger", "correct", "correct", "correct"),
        "MC-01": ("multi_condition", "syntax", "logic", "correct"),
        "MC-02": ("multi_condition", "logic", "logic", "logic"),
        "EA-01": ("entity_ambiguous", "schema", "entity", "entity"),
        "ADV-01": ("adversarial", "schema", "entity", "correct"),
        "ADV-02": ("adversarial", "entity", "correct", "schema"),
    }
    return {c: {i: {"id": i, "category": cat, "label": labs[k]} for i, (cat, *labs) in rows.items()}
            for k, c in enumerate("ABC")}


def test_loud_silent():
    rows = {r[0]: r[1:] for r in af.loud_silent(_scored())}
    assert rows["A"] == [6, 3, 2, 1, 0.4]       # loud 3, silent 2, correct 1: 2 of 5 failures silent
    assert rows["B"] == [6, 0, 4, 2, 1.0]
    assert rows["C"] == [6, 1, 2, 3, 0.667]


def test_transitions_and_loud_fate():
    s = _scored()
    ids = af.paired_ids(s)
    m = af.transition_matrix(s, "A", "B", ids)
    assert m["schema"]["entity"] == 2 and m["syntax"]["logic"] == 1 and m["correct"]["correct"] == 1
    assert sum(sum(r.values()) for r in m.values()) == 6
    assert af.loud_fate(s, "A", "B", ids) == {"entity": 2, "logic": 1}


def test_labels_by_category_includes_all_row():
    rows = af.labels_by_category(_scored())
    a_all = next(r for r in rows if r[0] == "A" and r[1] == "all")
    assert a_all[2] == 6 and sum(a_all[3:]) == 6
    a_mc = next(r for r in rows if r[0] == "A" and r[1] == "multi_condition")
    assert a_mc[3:] == [1, 0, 0, 1, 0]          # syntax 1, logic 1


def test_mcnemar_rows_primary_valid_a_vs_b():
    s = _scored()
    row = next(r for r in af.mcnemar_rows(s, af.paired_ids(s)) if r[0] == "A vs B" and r[1] == "valid")
    # valid under A: MC-02, ADV-02, ST-01 (3); under B: all 6 -> 3 discordant, all B-only
    assert row[3:10] == [6, 3, 6, 3, 0, 3, 0]


def test_adversarial_outcomes_and_entities():
    raw = {"B": {"ADV-01": {"parsed_output": {
        "triggers": [{"trigger": "state", "entity_id": "binary_sensor.foyer_motion", "to": "on"}],
        "actions": [{"action": "switch.turn_on", "target": {"entity_id": "switch.foyer_aromatherapy"}}]}}}}
    summary, detail = af.adversarial(_scored(), raw)
    assert {r[0]: r[1:] for r in summary}["B"] == [2, 1, 1, 0]
    b01 = next(d for d in detail if d[0] == "B" and d[1] == "ADV-01")
    assert b01[2] == "rule instead"
    assert b01[4] == "binary_sensor.foyer_motion switch.foyer_aromatherapy"


def test_unpaired_prompts_warn_and_use_shared(capsys):
    s = _scored()
    del s["C"]["ST-01"]
    assert "ST-01" not in af.paired_ids(s)
    assert "WARNING" in capsys.readouterr().err


# ---- end to end ----------------------------------------------------------------

def _write_results(tmp_path):
    for c, rows in _scored().items():
        (tmp_path / f"{c}.scored.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows.values()))
    return tmp_path


def test_cli_writes_tables(tmp_path):
    res = _write_results(tmp_path)
    af.main(["--results", str(res), "--no-figure"])
    out = res / "analysis"
    for name in ["summary.md", "labels_by_category.csv", "loud_silent.csv", "paired_labels.csv",
                 "transitions_A_B.csv", "transitions_B_C.csv", "mcnemar.csv", "adversarial.csv"]:
        assert (out / name).exists(), name
    assert "Prompts that failed loudly under A: 3" in (out / "summary.md").read_text()


def test_cli_figure(tmp_path):
    pytest.importorskip("matplotlib")
    res = _write_results(tmp_path)
    af.main(["--results", str(res)])
    assert (res / "analysis/labels_by_category.pdf").exists()


def test_missing_scored_files_is_a_clear_error(tmp_path):
    with pytest.raises(SystemExit, match="score_results"):
        af.main(["--results", str(tmp_path)])
