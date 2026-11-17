"""Tests for generation/grammar.py: the Condition B grammar vs. evalkit's validator.

Uses a byte-level vocabulary so no model download is needed; the grammar itself
does not depend on the tokenizer.
"""
import copy
import json
from pathlib import Path

import pytest
import xgrammar as xg

from evalkit.validator import SERVICES, validate
from generation.grammar import GrammarCache

ROOT = Path(__file__).resolve().parent.parent
REGS = {p.stem: json.loads(p.read_text()) for p in sorted((ROOT / "data/registries").glob("*.json"))}
CACHE = GrammarCache(tokenizer_info=xg.TokenizerInfo([bytes([i]) for i in range(256)]))

RULE = {
    "alias": "TV on when front door opens late",
    "triggers": [{"trigger": "state", "entity_id": "binary_sensor.front_door", "to": "on"}],
    "conditions": [{"condition": "time", "after": "22:00:00"}],
    "actions": [{"action": "media_player.turn_on", "target": {"entity_id": "media_player.living_room_tv"}}],
}


def accepts(reg, obj):
    """Whether the home's grammar accepts obj serialized the way the grammar emits JSON."""
    m = xg.GrammarMatcher(CACHE.get(reg), terminate_without_stop_token=True)
    return m.accept_string(json.dumps(obj)) and m.is_terminated()


def test_valid_rule_accepted():
    assert validate(json.dumps(RULE), REGS["h93"]).stage == "ok"
    assert accepts(REGS["h93"], RULE)


def test_invented_entity_rejected():
    bad = copy.deepcopy(RULE)
    bad["actions"][0]["target"]["entity_id"] = "media_player.bedroom_tv"
    assert validate(json.dumps(bad), REGS["h93"]).stage == "schema"
    assert not accepts(REGS["h93"], bad)


def test_abstention_accepted():
    assert accepts(REGS["h93"], {"unsupported": {"reason": "There is no air purifier in the foyer."}})
    assert not accepts(REGS["h93"], {"unsupported": "no reason object"})


@pytest.mark.parametrize("edit", [
    lambda r: r["triggers"][0].update(to=True),                         # boolean state
    lambda r: r["triggers"][0].update(platform=r["triggers"][0].pop("trigger")),  # legacy key
    lambda r: r.update(triggers=[]),                                     # empty triggers
    lambda r: r["conditions"][0].update(after="22:00"),                  # bad time
    lambda r: r["actions"][0]["target"].update(entity_id="binary_sensor.front_door"),  # sensor target
    lambda r: r.update(extra="x"),                                       # unknown top-level key
    lambda r: r["triggers"][0].pop("to"),                                # state trigger without from/to
])
def test_schema_errors_rejected(edit):
    bad = copy.deepcopy(RULE)
    edit(bad)
    assert validate(json.dumps(bad), REGS["h93"]).stage != "ok"
    assert not accepts(REGS["h93"], bad)


def _sample_data(svc, ent, inside=True):
    """A data dict for svc: values inside (or just outside) the entity's limits."""
    a = ent["attributes"]
    vals = {"brightness_pct": (50, 101), "position": (50, 101), "humidity": (50, -1),
            "volume_level": (0.5, 1.5), "rgb_color": ([1, 2, 3], [1, 2, 300]),
            "temperature": ((a.get("min_temp", 20) + a.get("max_temp", 20)) / 2, a.get("max_temp", 20) + 1),
            "hvac_mode": ((a.get("hvac_modes") or ["heat"])[0], "warp_drive")}
    return {k: vals[k][0 if inside else 1] for k in SERVICES[svc][0]}


@pytest.mark.parametrize("home", sorted(REGS))
def test_grammar_agrees_with_validator_on_every_action(home):
    """For every service x entity (with and without data, in and out of range), the grammar
    accepts iff the validator says ok. Known strictness: empty data {} is excluded."""
    reg = REGS[home]
    mismatches = []
    for svc in SERVICES:
        for ent in reg["entities"]:
            for data in (None, _sample_data(svc, ent), _sample_data(svc, ent, inside=False)):
                if data == {}:
                    continue
                rule = copy.deepcopy(RULE)
                act = {"action": svc, "target": {"entity_id": ent["entity_id"]}}
                if data is not None:
                    act["data"] = data
                rule["actions"] = [act]
                rule["triggers"][0]["entity_id"] = reg["entities"][0]["entity_id"]
                v_ok = validate(json.dumps(rule), reg).stage == "ok"
                if v_ok != accepts(reg, rule):
                    mismatches.append((svc, ent["entity_id"], data, v_ok))
    assert not mismatches, mismatches[:5]


@pytest.mark.parametrize("home", sorted(REGS))
def test_numeric_triggers_only_on_sensors(home):
    reg = REGS[home]
    for ent in reg["entities"]:
        rule = copy.deepcopy(RULE)
        rule["triggers"] = [{"trigger": "numeric_state", "entity_id": ent["entity_id"], "above": 20}]
        v_ok = validate(json.dumps(rule), reg).stage == "ok"
        assert v_ok == accepts(reg, rule) == (ent["domain"] == "sensor")


def test_whitespace_flag():
    """Compact grammar rejects pretty-printed JSON; the flexible grammar accepts it."""
    info = xg.TokenizerInfo([bytes([i]) for i in range(256)])
    pretty = json.dumps(RULE, indent=2)
    for flexible in (False, True):
        g = GrammarCache(tokenizer_info=info, any_whitespace=flexible).get(REGS["h93"])
        m = xg.GrammarMatcher(g, terminate_without_stop_token=True)
        assert (m.accept_string(pretty) and m.is_terminated()) == flexible
