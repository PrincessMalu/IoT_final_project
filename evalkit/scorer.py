"""Ordered four-metric scorer (SPEC.md section 4).

score(text, item, registry) -> {"label": ..., "detail": ...}
label is the FIRST failure in the order syntax -> schema -> entity -> logic,
or "correct".
"""
from .simulator import SimulationError, check_expectations, simulate
from .validator import validate

LABELS = ["syntax", "schema", "entity", "logic", "correct"]


def referenced_entities(rule):
    ids = set()
    for t in rule.get("triggers") or []:
        if "entity_id" in t:
            ids.add(t["entity_id"])
    for c in rule.get("conditions") or []:
        if "entity_id" in c:
            ids.add(c["entity_id"])
    for a in rule.get("actions") or []:
        ids.add(a["target"]["entity_id"])
    return ids


def score(text, item, registry, validate_fn=validate):
    v = validate_fn(text, registry)
    if v.stage == "syntax":
        return {"label": "syntax", "detail": "; ".join(v.errors)}
    if v.stage == "schema":
        return {"label": "schema", "detail": "; ".join(v.errors)}

    if v.abstained:
        if item["abstain"]:
            return {"label": "correct", "detail": "abstained as expected"}
        return {"label": "entity", "detail": "abstained on a request the home can fulfill"}
    if item["abstain"]:
        # Schema-valid, so every entity is real: the model substituted a real device
        # (or ignored a missing capability) instead of declining.
        ents = sorted(referenced_entities(v.parsed))
        return {"label": "entity", "detail": f"produced a rule for an impossible request using {ents}"}

    wrong = referenced_entities(v.parsed) - set(item["allowed_entities"])
    if wrong:
        return {"label": "entity", "detail": f"wrong entities: {sorted(wrong)}"}

    for sc in item["scenarios"]:
        try:
            final = simulate(v.parsed, registry, sc)
        except SimulationError as e:
            return {"label": "logic", "detail": f"{sc['name']}: simulation error: {e}"}
        problems = check_expectations(final, sc["expect"])
        if problems:
            return {"label": "logic", "detail": f"{sc['name']}: " + "; ".join(problems)}
    return {"label": "correct", "detail": f"passed {len(item['scenarios'])} scenarios"}
