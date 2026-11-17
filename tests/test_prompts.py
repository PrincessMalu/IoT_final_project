"""Tests for generation/prompts.py."""
import json
import re
from pathlib import Path

from evalkit.validator import validate
from generation.prompts import SYSTEM_PROMPT, build_messages, retry_messages

ROOT = Path(__file__).resolve().parent.parent
REG = json.loads((ROOT / "data/registries/h24.json").read_text())


def test_every_entity_is_listed():
    user = build_messages(REG, "do something")[1]["content"]
    for e in REG["entities"]:
        assert e["entity_id"] in user
    assert user.endswith("Request: do something")


def test_prompt_mentions_abstention():
    assert '{"unsupported": {"reason"' in SYSTEM_PROMPT


def test_example_is_valid_and_not_from_any_home():
    example = SYSTEM_PROMPT.strip().splitlines()[-1]
    reg = {"home_id": "x", "entities": [
        {"entity_id": "binary_sensor.patio_gate", "domain": "binary_sensor", "features": [], "attributes": {}},
        {"entity_id": "light.patio", "domain": "light", "features": ["turn_on", "turn_off", "brightness"],
         "attributes": {}}]}
    assert validate(example, reg).stage == "ok"
    all_ids = {e["entity_id"] for f in (ROOT / "data/registries").glob("*.json")
               for e in json.loads(f.read_text())["entities"]}
    used = set(re.findall(r'"entity_id": "([a-z_.]+)"', example))
    assert not used & all_ids


def test_retry_appends_feedback_only():
    base = build_messages(REG, "x")
    msgs = retry_messages(base, "{bad", ["JSON parse error"])
    assert msgs[:2] == base and msgs[2]["role"] == "assistant" and "JSON parse error" in msgs[3]["content"]
