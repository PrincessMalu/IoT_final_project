"""Build the model prompt (chat messages) from a registry and a user command.

The prompt is identical across conditions A, B and C. Condition C only appends
a feedback turn on retries (see retry_messages). The system prompt describes
every rule the validator enforces, so the unconstrained conditions are told
everything the Condition B grammar enforces.
"""
import json

SYSTEM_PROMPT = """\
You convert smart home requests into Home Assistant automations written as JSON.

Reply with exactly one JSON object and nothing else (no prose, no markdown).

FORMAT 1: automation
{
  "alias": "<short name>",
  "triggers": [ ...at least one trigger... ],
  "conditions": [ ...zero or more conditions... ],
  "actions": [ ...at least one action... ]
}
Top-level keys are exactly alias, triggers, conditions (optional) and actions.

Triggers:
- {"trigger": "state", "entity_id": E, "from": S, "to": S, "for": "HH:MM:SS"}  (needs from or to; for is optional)
- {"trigger": "numeric_state", "entity_id": E, "above": N, "below": N}  (sensor.* only; needs above or below)
- {"trigger": "time", "at": "HH:MM:SS"}

Conditions:
- {"condition": "state", "entity_id": E, "state": S}
- {"condition": "numeric_state", "entity_id": E, "above": N, "below": N}  (sensor.* only; needs above or below)
- {"condition": "time", "after": "HH:MM:SS", "before": "HH:MM:SS", "weekday": ["mon", ...]}  (at least one key)

Actions: {"action": SERVICE, "target": {"entity_id": E}, "data": {...}}  (data is optional)
  light.turn_on            data: brightness_pct (0-100, needs feature brightness), rgb_color ([r,g,b], needs feature color)
  light.turn_off, switch.turn_on, switch.turn_off, fan.turn_on, fan.turn_off,
  cover.open_cover, cover.close_cover, climate.turn_on, climate.turn_off,
  humidifier.turn_on, humidifier.turn_off   (no data)
  cover.set_cover_position data: position (0-100, required; needs feature position)
  climate.set_temperature  data: temperature (required, within the device's min_temp..max_temp; needs feature temperature)
  climate.set_hvac_mode    data: hvac_mode (required, one of the device's hvac_modes; needs feature hvac_mode)
  humidifier.set_humidity  data: humidity (0-100, required; needs feature humidity)
  media_player.turn_on, media_player.turn_off               (needs feature on_off)
  media_player.media_play, media_player.media_pause, media_player.media_stop  (needs feature playback)
  media_player.volume_set  data: volume_level (0.0-1.0, required; needs feature volume)

Rules:
- E must be an entity_id copied exactly from the device list. Never invent one.
- entity_id is always a single string, never a list. Use one action per device.
- The service domain must match the target's domain (light.* targets light.* entities).
- binary_sensor.* and sensor.* can only be used in triggers and conditions, never as action targets.
- States are JSON strings ("on", "off", "open", "closed"). Numbers are JSON numbers.
- binary_sensor states: "on" means open / detected, "off" means closed / clear.

FORMAT 2: abstention
If the home cannot fulfil the request (a needed device does not exist, or a
device lacks the needed feature), do not substitute a different device. Reply:
{"unsupported": {"reason": "<one short sentence>"}}

EXAMPLE (for a different home that has binary_sensor.patio_gate and light.patio with feature brightness)
Request: On weekdays after 6 PM, when the patio gate opens, turn on the patio light at 40%.
{"alias": "Patio light when gate opens", "triggers": [{"trigger": "state", "entity_id": "binary_sensor.patio_gate", "to": "on"}], "conditions": [{"condition": "time", "after": "18:00:00", "weekday": ["mon", "tue", "wed", "thu", "fri"]}], "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.patio"}, "data": {"brightness_pct": 40}}]}"""

# Attributes that matter for valid values; other attributes (current state) are omitted.
SHOWN_ATTRIBUTES = ("min_temp", "max_temp", "hvac_modes", "unit_of_measurement")


def render_registry(registry):
    """One line per entity: entity_id | name | room | device_class/features | limits."""
    lines = []
    for e in registry["entities"]:
        parts = [e["entity_id"], e["name"], f"room={e['room']}"]
        if e.get("device_class"):
            parts.append(f"class={e['device_class']}")
        if e["features"]:
            parts.append("features=" + ",".join(e["features"]))
        attrs = {k: e["attributes"][k] for k in SHOWN_ATTRIBUTES if k in e["attributes"]}
        if attrs:
            parts.append(json.dumps(attrs, separators=(",", ":")))
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def build_messages(registry, command):
    """Chat messages for one request: system rules, then the device list and command."""
    user = (f"Devices in this home ({registry['home_id']}):\n"
            f"{render_registry(registry)}\n\n"
            f"Request: {command}")
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user}]


def retry_messages(messages, previous_output, errors):
    """Condition C: append the failed answer and the validator's errors as a new turn."""
    feedback = ("Your answer failed validation with these errors:\n"
                + "\n".join(f"- {e}" for e in errors)
                + "\nReply again with one corrected JSON object only.")
    return messages + [{"role": "assistant", "content": previous_output},
                       {"role": "user", "content": feedback}]


def render_prompt(tokenizer, messages, thinking):
    """Apply the Qwen3 chat template; enable_thinking toggles the reasoning block."""
    return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                         enable_thinking=thinking)
