"""Per-home JSON Schema for Condition B, compiled with XGrammar.

home_schema(registry) builds a JSON Schema that mirrors evalkit/validator.py
(SPEC section 3), with entity IDs enumerated from the home's registry:
  - every entity_id field is an enum of real IDs (sensors only where allowed),
  - each action service only lists entities of its domain that have the needed
    feature, and only allows data keys those entities support,
  - per-entity limits (temperature range, hvac_modes) are encoded exactly,
  - the abstention form {"unsupported": {"reason": str}} is always allowed.

The service table is imported from the validator so the two cannot drift.

Deliberate differences (all make the grammar STRICTER than the validator, so B
can never produce an output the validator rejects because of them):
  - keys come out in a fixed order and with fixed whitespace,
  - actions whose service takes no data keys cannot carry an empty "data": {}.
"""
import json
import time
from collections import defaultdict

from evalkit.validator import REQUIRED_DATA, SENSOR_DOMAINS, SERVICES, TIME_RE, WEEKDAYS

TIME = {"type": "string", "pattern": TIME_RE.pattern}
STR = {"type": "string"}
NUM = {"type": "number"}
WEEKDAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
assert set(WEEKDAY_ORDER) == WEEKDAYS


def _obj(props, required):
    """Closed object schema with the given properties (order kept) and required keys."""
    return {"type": "object", "properties": props, "required": required,
            "additionalProperties": False}


def _at_least_one(base, keys, extra_props=None):
    """anyOf over 'key i is present and keys before it are absent': at least one of keys."""
    variants = []
    for i, k in enumerate(keys):
        props = dict(base)
        for later in keys[i:]:
            props[later] = extra_props[later]
        variants.append(_obj(props, list(base) + [k]))
    return variants


def _enum(ids):
    return {"enum": sorted(ids)}


def _data_value(key, entity):
    """Schema for one data value, using the entity's own limits where they exist."""
    attrs = entity["attributes"]
    if key in ("brightness_pct", "position", "humidity"):
        return {"type": "number", "minimum": 0, "maximum": 100}
    if key == "volume_level":
        return {"type": "number", "minimum": 0, "maximum": 1}
    if key == "rgb_color":
        return {"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 255},
                "minItems": 3, "maxItems": 3}
    if key == "temperature":
        if attrs.get("min_temp") is None:
            return NUM
        return {"type": "number", "minimum": attrs["min_temp"], "maximum": attrs["max_temp"]}
    if key == "hvac_mode":
        return {"enum": list(attrs.get("hvac_modes", []))}
    raise ValueError(key)


def _action_variants(entities):
    """One schema per (service, group of entities that share the same allowed data)."""
    variants = []
    for svc, (data_keys, svc_feature) in SERVICES.items():
        domain = svc.split(".")[0]
        groups = defaultdict(list)   # data-schema signature -> entity ids
        for e in entities:
            if e["domain"] != domain or (svc_feature and svc_feature not in e["features"]):
                continue
            allowed = {k: _data_value(k, e) for k, feat in data_keys.items() if feat in e["features"]}
            required = REQUIRED_DATA.get(svc, set())
            if not required <= set(allowed):
                continue   # entity cannot satisfy the required data keys
            groups[json.dumps(allowed, sort_keys=True)].append(e["entity_id"])
        for sig, ids in groups.items():
            allowed = json.loads(sig)
            props = {"action": {"const": svc}, "target": _obj({"entity_id": _enum(ids)}, ["entity_id"])}
            req = ["action", "target"]
            if allowed:
                order = [k for k in data_keys if k in allowed]
                props["data"] = _obj({k: allowed[k] for k in order}, sorted(REQUIRED_DATA.get(svc, set())))
                if svc in REQUIRED_DATA:
                    req.append("data")
            variants.append(_obj(props, req))
    return variants


def home_schema(registry):
    """Full JSON Schema (automation or abstention) for one home's registry."""
    ents = registry["entities"]
    all_ids = _enum(e["entity_id"] for e in ents)
    numeric = _enum(e["entity_id"] for e in ents if e["domain"] == "sensor")
    bounds = {"above": NUM, "below": NUM}

    triggers = (
        _at_least_one({"trigger": {"const": "state"}, "entity_id": all_ids}, ["from", "to"],
                      {"from": STR, "to": STR})
        + _at_least_one({"trigger": {"const": "numeric_state"}, "entity_id": numeric},
                        ["above", "below"], bounds)
        + [_obj({"trigger": {"const": "time"}, "at": TIME}, ["trigger", "at"])]
    )
    # State trigger's optional "for" comes after from/to.
    for t in triggers[:2]:
        t["properties"]["for"] = TIME

    weekday = {"type": "array", "items": {"enum": WEEKDAY_ORDER}, "minItems": 1}
    conditions = (
        [_obj({"condition": {"const": "state"}, "entity_id": all_ids, "state": STR},
              ["condition", "entity_id", "state"])]
        + _at_least_one({"condition": {"const": "numeric_state"}, "entity_id": numeric},
                        ["above", "below"], bounds)
        + _at_least_one({"condition": {"const": "time"}}, ["after", "before", "weekday"],
                        {"after": TIME, "before": TIME, "weekday": weekday})
    )
    actuators = [e for e in ents if e["domain"] not in SENSOR_DOMAINS]

    automation = _obj({
        "alias": STR,
        "triggers": {"type": "array", "items": {"anyOf": triggers}, "minItems": 1},
        "conditions": {"type": "array", "items": {"anyOf": conditions}},
        "actions": {"type": "array", "items": {"anyOf": _action_variants(actuators)}, "minItems": 1},
    }, ["alias", "triggers", "actions"])
    abstention = _obj({"unsupported": _obj({"reason": STR}, ["reason"])}, ["unsupported"])
    return {"anyOf": [automation, abstention]}


class GrammarCache:
    """Compiles each home's schema once per tokenizer and keeps it in memory."""

    def __init__(self, tokenizer=None, vocab_size=None, stop_token_ids=None, tokenizer_info=None,
                 any_whitespace=False, max_whitespace=32):
        """Pass a Hugging Face tokenizer, or a ready xgrammar TokenizerInfo (tests).
        any_whitespace=False forces compact JSON; True allows pretty-printing."""
        import xgrammar as xg
        info = tokenizer_info or xg.TokenizerInfo.from_huggingface(
            tokenizer, vocab_size=vocab_size, stop_token_ids=stop_token_ids)
        self.compiler = xg.GrammarCompiler(info)
        self.ws = {"any_whitespace": any_whitespace}
        if any_whitespace:
            self.ws["max_whitespace_cnt"] = max_whitespace
        self.cache = {}
        self.compile_seconds = {}

    def get(self, registry):
        """Compiled grammar for this home (compiled on first use)."""
        home = registry["home_id"]
        if home not in self.cache:
            t0 = time.perf_counter()
            self.cache[home] = self.compiler.compile_json_schema(
                json.dumps(home_schema(registry)), **self.ws)
            self.compile_seconds[home] = time.perf_counter() - t0
        return self.cache[home]
