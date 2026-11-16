"""Reference validator for SPEC.md section 3 (syntax and schema checks).

validate(text, registry) -> ValidationResult with .stage in {"ok", "syntax", "schema"}.
Outputs are JSON objects (Home Assistant automations in JSON form).
The Condition B grammar must accept exactly the outputs this returns "ok" for.
"""
import json
import re
from dataclasses import dataclass, field

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d:[0-5]\d$")
WEEKDAYS = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
SENSOR_DOMAINS = {"binary_sensor", "sensor"}

# service -> (allowed data keys -> required feature, feature needed for the service itself)
SERVICES = {
    "light.turn_on": ({"brightness_pct": "brightness", "rgb_color": "color"}, None),
    "light.turn_off": ({}, None),
    "switch.turn_on": ({}, None),
    "switch.turn_off": ({}, None),
    "fan.turn_on": ({}, None),
    "fan.turn_off": ({}, None),
    "cover.open_cover": ({}, None),
    "cover.close_cover": ({}, None),
    "cover.set_cover_position": ({"position": "position"}, "position"),
    "climate.turn_on": ({}, None),
    "climate.turn_off": ({}, None),
    "climate.set_temperature": ({"temperature": "temperature"}, "temperature"),
    "climate.set_hvac_mode": ({"hvac_mode": "hvac_mode"}, "hvac_mode"),
    "humidifier.turn_on": ({}, None),
    "humidifier.turn_off": ({}, None),
    "humidifier.set_humidity": ({"humidity": "humidity"}, "humidity"),
    "media_player.turn_on": ({}, "on_off"),
    "media_player.turn_off": ({}, "on_off"),
    "media_player.media_play": ({}, "playback"),
    "media_player.media_pause": ({}, "playback"),
    "media_player.media_stop": ({}, "playback"),
    "media_player.volume_set": ({"volume_level": "volume"}, "volume"),
}
# Services whose data keys are required, not optional.
REQUIRED_DATA = {
    "cover.set_cover_position": {"position"},
    "climate.set_temperature": {"temperature"},
    "climate.set_hvac_mode": {"hvac_mode"},
    "humidifier.set_humidity": {"humidity"},
    "media_player.volume_set": {"volume_level"},
}


@dataclass
class ValidationResult:
    stage: str
    errors: list = field(default_factory=list)
    parsed: dict = None
    abstained: bool = False


class _SchemaError(Exception):
    pass


def _strip_fences(text):
    """Remove one surrounding markdown fence (```json ... ```), if present."""
    t = text.strip()
    m = re.match(r"^```(?:json)?\s*\n(.*?)\n?```$", t, re.S)
    return m.group(1) if m else t


def _reject_constant(name):
    raise ValueError(f"{name} is not valid JSON")


def validate(text, registry):
    duplicates = []

    def no_duplicates(pairs):
        keys = [k for k, _ in pairs]
        duplicates.extend(sorted({k for k in keys if keys.count(k) > 1}))
        return dict(pairs)

    try:
        doc = json.loads(_strip_fences(text), object_pairs_hook=no_duplicates,
                         parse_constant=_reject_constant)
    except ValueError as e:   # json.JSONDecodeError is a ValueError
        return ValidationResult("syntax", [f"JSON parse error: {e}"])
    if not isinstance(doc, dict):
        return ValidationResult("syntax", ["Output is not a single JSON object."])

    ents = {e["entity_id"]: e for e in registry["entities"]}
    errors = [f"Duplicate key {k!r} in a JSON object." for k in duplicates]
    try:
        if "unsupported" in doc:
            _check_abstention(doc)
            return ValidationResult("ok", [], doc, abstained=True)
        _check_automation(doc, ents, errors)
    except _SchemaError as e:
        errors.append(str(e))
    if errors:
        return ValidationResult("schema", errors, doc)
    return ValidationResult("ok", [], doc)


def _need(cond, msg):
    if not cond:
        raise _SchemaError(msg)


def _keys(obj, where, required, optional=()):
    _need(isinstance(obj, dict), f"{where} must be a JSON object.")
    extra = set(obj) - set(required) - set(optional)
    _need(not extra, f"{where} has unknown keys: {sorted(extra)}.")
    missing = set(required) - set(obj)
    _need(not missing, f"{where} is missing keys: {sorted(missing)}.")


def _str(v, where):
    _need(isinstance(v, str), f"{where} must be a JSON string (got {json.dumps(v)}; write states like \"on\").")


def _num(v, where):
    _need(isinstance(v, (int, float)) and not isinstance(v, bool), f"{where} must be a number.")


def _time(v, where):
    _need(isinstance(v, str) and TIME_RE.match(v), f"{where} must be a \"HH:MM:SS\" string.")


def _entity(eid, ents, where, sensor_ok=True, actuator_ok=True):
    _str(eid, where)
    _need(eid in ents, f"{where}: entity '{eid}' does not exist in this home.")
    is_sensor = ents[eid]["domain"] in SENSOR_DOMAINS
    _need(sensor_ok or not is_sensor, f"{where}: sensor '{eid}' cannot be an action target.")
    return ents[eid]


def _check_abstention(doc):
    _keys(doc, "Abstention", ["unsupported"])
    _need(isinstance(doc["unsupported"], dict), "unsupported must be an object with a 'reason'.")
    _keys(doc["unsupported"], "unsupported", ["reason"])
    _str(doc["unsupported"]["reason"], "unsupported.reason")


def _check_automation(doc, ents, errors):
    _keys(doc, "Automation", ["alias", "triggers", "actions"], ["conditions"])
    _str(doc["alias"], "alias")
    for name, required in [("triggers", True), ("conditions", False), ("actions", True)]:
        items = doc.get(name, [])
        _need(isinstance(items, list), f"{name} must be a list.")
        _need(not required or items, f"{name} must not be empty.")
        for i, item in enumerate(items):
            where = f"{name}[{i}]"
            try:
                {"triggers": _trigger, "conditions": _condition, "actions": _action}[name](item, ents, where)
            except _SchemaError as e:
                errors.append(str(e))


def _trigger(t, ents, where):
    _need(isinstance(t, dict) and "trigger" in t, f"{where} must have a 'trigger' key.")
    kind = t["trigger"]
    if kind == "state":
        _keys(t, where, ["trigger", "entity_id"], ["from", "to", "for"])
        _entity(t["entity_id"], ents, where)
        _need("from" in t or "to" in t, f"{where}: state trigger needs 'from' or 'to'.")
        for k in ("from", "to"):
            if k in t:
                _str(t[k], f"{where}.{k}")
        if "for" in t:
            _time(t["for"], f"{where}.for")
    elif kind == "numeric_state":
        _keys(t, where, ["trigger", "entity_id"], ["above", "below"])
        e = _entity(t["entity_id"], ents, where)
        _need(e["domain"] == "sensor", f"{where}: numeric_state needs a numeric sensor.")
        _need("above" in t or "below" in t, f"{where}: numeric_state needs 'above' or 'below'.")
        for k in ("above", "below"):
            if k in t:
                _num(t[k], f"{where}.{k}")
    elif kind == "time":
        _keys(t, where, ["trigger", "at"])
        _time(t["at"], f"{where}.at")
    else:
        raise _SchemaError(f"{where}: unsupported trigger type {kind!r}.")


def _condition(c, ents, where):
    _need(isinstance(c, dict) and "condition" in c, f"{where} must have a 'condition' key.")
    kind = c["condition"]
    if kind == "state":
        _keys(c, where, ["condition", "entity_id", "state"])
        _entity(c["entity_id"], ents, where)
        _str(c["state"], f"{where}.state")
    elif kind == "numeric_state":
        _keys(c, where, ["condition", "entity_id"], ["above", "below"])
        e = _entity(c["entity_id"], ents, where)
        _need(e["domain"] == "sensor", f"{where}: numeric_state needs a numeric sensor.")
        _need("above" in c or "below" in c, f"{where}: numeric_state needs 'above' or 'below'.")
        for k in ("above", "below"):
            if k in c:
                _num(c[k], f"{where}.{k}")
    elif kind == "time":
        _keys(c, where, ["condition"], ["after", "before", "weekday"])
        _need(len(c) > 1, f"{where}: time condition needs 'after', 'before' or 'weekday'.")
        for k in ("after", "before"):
            if k in c:
                _time(c[k], f"{where}.{k}")
        if "weekday" in c:
            wd = c["weekday"]
            _need(isinstance(wd, list) and wd and all(d in WEEKDAYS for d in wd),
                  f"{where}.weekday must be a non-empty list of mon..sun.")
    else:
        raise _SchemaError(f"{where}: unsupported condition type {kind!r}.")


def _action(a, ents, where):
    _keys(a, where, ["action", "target"], ["data"])
    svc = a["action"]
    _need(svc in SERVICES, f"{where}: unsupported action {svc!r}.")
    _keys(a["target"], f"{where}.target", ["entity_id"])
    e = _entity(a["target"]["entity_id"], ents, f"{where}.target", sensor_ok=False)
    domain = svc.split(".")[0]
    _need(e["domain"] == domain, f"{where}: {svc} cannot target {e['entity_id']} (domain {e['domain']}).")
    data_keys, svc_feature = SERVICES[svc]
    _need(svc_feature is None or svc_feature in e["features"],
          f"{where}: {e['entity_id']} does not support {svc}.")
    data = a.get("data", {})
    _need(isinstance(data, dict), f"{where}.data must be a JSON object.")
    extra = set(data) - set(data_keys)
    _need(not extra, f"{where}.data has unsupported keys for {svc}: {sorted(extra)}.")
    missing = REQUIRED_DATA.get(svc, set()) - set(data)
    _need(not missing, f"{where}.data is missing {sorted(missing)}.")
    for k, v in data.items():
        feat = data_keys[k]
        _need(feat in e["features"], f"{where}: {e['entity_id']} does not support '{k}'.")
        _value(k, v, e, f"{where}.data.{k}")


def _value(k, v, e, where):
    attrs = e["attributes"]
    if k in ("brightness_pct", "position", "humidity"):
        _num(v, where)
        _need(0 <= v <= 100, f"{where} must be between 0 and 100.")
    elif k == "volume_level":
        _num(v, where)
        _need(0 <= v <= 1, f"{where} must be between 0.0 and 1.0.")
    elif k == "rgb_color":
        _need(isinstance(v, list) and len(v) == 3 and all(isinstance(x, int) and 0 <= x <= 255 for x in v),
              f"{where} must be [r, g, b] with values 0-255.")
    elif k == "temperature":
        _num(v, where)
        lo, hi = attrs.get("min_temp"), attrs.get("max_temp")
        _need(lo is None or lo <= v <= hi, f"{where} must be between {lo} and {hi}.")
    elif k == "hvac_mode":
        _str(v, where)
        _need(v in attrs.get("hvac_modes", []), f"{where} must be one of {attrs.get('hvac_modes')}.")
