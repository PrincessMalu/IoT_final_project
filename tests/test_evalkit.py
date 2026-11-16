"""Tests for the validator, simulator and scorer. Run: python -m pytest -q

Model outputs are JSON. Rules in the simulator tests are written in YAML only
because it is easier to read; _run() converts them to JSON before validating.
"""
import copy
import json
from pathlib import Path

import yaml

from evalkit.scorer import score
from evalkit.simulator import check_expectations, simulate
from evalkit.validator import validate

REG = json.loads((Path(__file__).parent.parent / "data/registries/h93.json").read_text())
REG24 = json.loads((Path(__file__).parent.parent / "data/registries/h24.json").read_text())

GOLD_OBJ = {
    "alias": "TV on when front door opens late",
    "triggers": [{"trigger": "state", "entity_id": "binary_sensor.front_door", "to": "on"}],
    "conditions": [{"condition": "time", "after": "22:00:00"}],
    "actions": [{"action": "media_player.turn_on",
                 "target": {"entity_id": "media_player.living_room_tv"}}],
}
GOLD = json.dumps(GOLD_OBJ, indent=2)


def variant(edit):
    """JSON text of the gold rule after applying edit(rule) to a copy."""
    rule = copy.deepcopy(GOLD_OBJ)
    edit(rule)
    return json.dumps(rule)

ITEM = {
    "id": "T-1", "home_id": "h93", "category": "multi_condition", "abstain": False,
    "allowed_entities": ["binary_sensor.front_door", "media_player.living_room_tv"],
    "scenarios": [
        {"name": "late", "start": "2026-11-16T21:50:00",
         "events": [{"at": "22:15:00", "entity_id": "binary_sensor.front_door", "state": "on"}],
         "expect": {"media_player.living_room_tv": {"state": "on"}}},
        {"name": "early", "start": "2026-11-16T20:50:00",
         "events": [{"at": "21:00:00", "entity_id": "binary_sensor.front_door", "state": "on"}],
         "expect": {"media_player.living_room_tv": {"state": "off"}}},
    ],
}


def label(text, item=ITEM, reg=REG):
    return score(text, item, reg)["label"]


# ---- one case per error class ------------------------------------------------

def test_gold_is_correct():
    assert label(GOLD) == "correct"


def test_markdown_fence_is_tolerated():
    assert label(f"```json\n{GOLD}\n```") == "correct"
    assert label(f"```\n{GOLD}\n```") == "correct"


def test_syntax_errors():
    assert label('{"alias": "x", "triggers": [') == "syntax"            # truncated
    assert label("just some prose") == "syntax"
    assert label(GOLD.replace('"to": "on"', '"to": on')) == "syntax"   # bare word is invalid JSON
    assert label("Here is the rule:\n" + GOLD) == "syntax"              # text outside the object
    assert label('["not", "an", "object"]') == "syntax"
    assert label('{"alias": NaN}') == "syntax"


def test_invented_entity_is_schema():
    def edit(r):
        r["actions"][0]["target"]["entity_id"] = "media_player.bedroom_tv"
    assert label(variant(edit)) == "schema"


def test_boolean_state_is_schema():
    def edit(r):
        r["triggers"][0]["to"] = True
    assert label(variant(edit)) == "schema"


def test_duplicate_key_is_schema():
    dup = GOLD.replace('"to": "on"', '"to": "on", "to": "off"')
    assert label(dup) == "schema"


def test_legacy_syntax_is_schema():
    def edit(r):
        r["triggers"][0]["platform"] = r["triggers"][0].pop("trigger")
        r["actions"][0]["service"] = r["actions"][0].pop("action")
    assert label(variant(edit)) == "schema"


def test_unsupported_feature_is_schema():
    def edit(r):
        r["actions"][0] = {"action": "light.turn_on", "target": {"entity_id": "light.garage"},
                           "data": {"brightness_pct": 50}}
    assert label(variant(edit)) == "schema"   # light.garage in h93 has no brightness


def test_wrong_real_entity_is_entity_error():
    def edit(r):
        r["actions"][0] = {"action": "media_player.media_play",
                           "target": {"entity_id": "media_player.living_room_speaker"}}
    assert label(variant(edit)) == "entity"


def test_dropped_condition_is_logic():
    assert label(variant(lambda r: r.pop("conditions"))) == "logic"


def test_reversed_comparison_is_logic():
    def edit(r):
        r["conditions"][0] = {"condition": "time", "before": "22:00:00"}
    assert label(variant(edit)) == "logic"


def test_abstention():
    abst = '{"unsupported": {"reason": "no such device"}}'
    adv = dict(ITEM, abstain=True, allowed_entities=[], scenarios=[])
    assert label(abst, adv) == "correct"
    assert label(abst) == "entity"            # abstained on an answerable prompt
    assert label(GOLD, adv) == "entity"       # real-device rule for an impossible request
    assert label('{"unsupported": "no such device"}', adv) == "schema"


# ---- simulator semantics -------------------------------------------------------

def _run(rule_yaml, scenario, reg=REG):
    """Validate a rule written in YAML for readability, as the JSON a model would emit."""
    v = validate(json.dumps(yaml.safe_load(rule_yaml)), reg)
    assert v.stage == "ok", v.errors
    return simulate(v.parsed, reg, scenario)


def test_for_duration():
    rule = """\
alias: close garage after 10 min
triggers:
  - trigger: state
    entity_id: cover.garage_door
    to: "open"
    for: "00:10:00"
actions:
  - action: cover.close_cover
    target:
      entity_id: cover.garage_door
"""
    held = {"start": "2026-11-16T08:00:00",
            "events": [{"at": "08:05:00", "entity_id": "cover.garage_door", "state": "open"}]}
    assert _run(rule, held)["cover.garage_door"]["state"] == "closed"
    brief = {"start": "2026-11-16T08:00:00",
             "events": [{"at": "08:05:00", "entity_id": "cover.garage_door", "state": "open"},
                        {"at": "08:08:00", "entity_id": "cover.garage_door", "state": "closed"},
                        {"at": "08:09:00", "entity_id": "cover.garage_door", "state": "open"}],
             "until": "08:15:00"}
    assert _run(rule, brief)["cover.garage_door"]["state"] == "open"   # timer restarted at 08:09


def test_numeric_state_fires_on_crossing_only():
    rule = """\
alias: ac on when hot
triggers:
  - trigger: numeric_state
    entity_id: sensor.living_room_temperature
    above: 26
actions:
  - action: climate.turn_on
    target:
      entity_id: climate.living_room_ac
"""
    cross = {"start": "2026-11-16T12:00:00",
             "events": [{"at": "12:10:00", "entity_id": "sensor.living_room_temperature", "state": "27"}]}
    assert _run(rule, cross)["climate.living_room_ac"]["state"] == "on"
    already = {"start": "2026-11-16T12:00:00", "initial": {"sensor.living_room_temperature": "28"},
               "events": [{"at": "12:10:00", "entity_id": "sensor.living_room_temperature", "state": "29"}]}
    assert _run(rule, already)["climate.living_room_ac"]["state"] == "off"


def test_time_trigger_and_midnight_window():
    rule = """\
alias: lights off at night if no motion
triggers:
  - trigger: time
    at: "23:30:00"
conditions:
  - condition: time
    after: "22:00:00"
    before: "06:00:00"
  - condition: state
    entity_id: binary_sensor.living_room_motion
    state: "off"
actions:
  - action: light.turn_off
    target:
      entity_id: light.kitchen
"""
    sc = {"start": "2026-11-16T23:00:00", "events": []}
    assert _run(rule, sc)["light.kitchen"]["state"] == "off"
    sc_motion = {"start": "2026-11-16T23:00:00", "initial": {"binary_sensor.living_room_motion": "on"},
                 "events": []}
    assert _run(rule, sc_motion)["light.kitchen"]["state"] == "on"


def test_weekday_condition():
    rule = """\
alias: weekday blinds
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: time
    weekday: [mon, tue, wed, thu, fri]
actions:
  - action: cover.open_cover
    target:
      entity_id: cover.master_bedroom_curtain
"""
    monday = {"start": "2026-11-16T06:00:00", "events": []}      # 2026-11-16 is a Monday
    saturday = {"start": "2026-11-21T06:00:00", "events": []}
    assert _run(rule, monday)["cover.master_bedroom_curtain"]["state"] == "open"
    assert _run(rule, saturday)["cover.master_bedroom_curtain"]["state"] == "closed"


def test_attribute_expectation():
    rule = """\
alias: dim lamp
triggers:
  - trigger: state
    entity_id: binary_sensor.living_room_motion
    to: "on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.living_room_lamp
    data:
      brightness_pct: 30
"""
    final = _run(rule, {"start": "2026-11-16T20:00:00",
                        "events": [{"at": "20:01:00", "entity_id": "binary_sensor.living_room_motion",
                                    "state": "on"}]}, REG24)
    assert not check_expectations(final, {"light.living_room_lamp": {"state": "on",
                                                                     "attributes": {"brightness_pct": 30}}})
    assert check_expectations(final, {"light.living_room_lamp": {"attributes": {"brightness_pct": 50}}})
