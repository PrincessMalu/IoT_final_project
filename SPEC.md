# Shared Spec: Smart Home Rule Generation

## 1. Data source and what changed

Homes come from HomeBench (`dataset/home_status_method.jsonl`, homes 0, 9, 24, 43, 93).
HomeBench has only actuators and one device of each type per room, so we:

- **Keep** every supported HomeBench actuator, with its room, state and attributes.
- **Drop** device types that do not map cleanly to Home Assistant: `trash`,
  `VacuumRobot`, `water_heater`.
- **Add a sensor pack** (doors, motion, windows, temperature, humidity, illuminance)
  so automations have something to trigger on. Marked `"source": "added"`.
- **Add a TV** (`media_player.living_room_tv`) so commands like "turn on the TV" work.
- **Add near-duplicates** in homes 24 and 43 only (ceiling light + lamp in the living
  room and master bedroom) for the Entity-Ambiguous category.
- Fix HomeBench typos (`ding_room` → `dining_room`, `" degree"` → `degree`).
- **Rescale heater setpoints to °C.** Four HomeBench heaters (h24 guest bedroom,
  h43 living room and study room, h93 bathroom) use a 30–100 temperature scale,
  while every other climate device and all sensors use °C. Their range is mapped
  linearly onto 16–30 °C (current value 83 → 27). Found in the pilot, where the
  grammar forced a "set to 18 degrees" request onto a 30–100 heater as "100".

The paper should describe the data as "adapted from HomeBench" and list these changes.

## 2. Registry format (one JSON file per home, `data/registries/<home_id>.json`)

```json
{
  "home_id": "h24",
  "source_home_id": 24,
  "entities": [
    {
      "entity_id": "light.living_room_ceiling",
      "domain": "light",
      "name": "Living room ceiling light",
      "room": "living_room",
      "device_class": null,
      "state": "on",
      "attributes": {"brightness_pct": 57},
      "features": ["turn_on", "turn_off", "brightness"],
      "source": "homebench"
    }
  ]
}
```

`features` lists what the device supports. A service or data key that needs a
missing feature is a **schema error** (e.g. setting brightness on a light without
`brightness`). This is how "capabilities the home lacks" are represented.

Entity IDs follow `<domain>.<room>[_<descriptor>]`, lowercase with underscores.

## 3. Output format (all conditions)

**JSON.** Every model output, in every condition, is **exactly one** JSON
object of one of the two shapes below. The structure is Home Assistant's automation
format written as JSON instead of YAML, so it converts losslessly to YAML for
deployment (`yaml.safe_dump(json.loads(output))`). "Home
Assistant automations in JSON form".

The prompt asks for raw JSON. A single surrounding markdown (` ```json ... ``` `)
is stripped before parsing in every condition, so Condition A is not penalized for a
wrapper the grammar makes impossible under B. Any other text outside the object is a
syntax error.

### 3a. Automation

```json
{
  "alias": "Turn on TV when front door opens late",
  "triggers": [
    {"trigger": "state", "entity_id": "binary_sensor.front_door", "to": "on"}
  ],
  "conditions": [
    {"condition": "time", "after": "22:00:00"}
  ],
  "actions": [
    {"action": "media_player.turn_on", "target": {"entity_id": "media_player.living_room_tv"}}
  ]
}
```

Rules (modern Home Assistant syntax, 2024.10+; legacy `platform` / `service` keys are **invalid**):

- Top-level keys: `alias` (required string), `triggers` (required, ≥1),
  `conditions` (optional, may be empty), `actions` (required, ≥1). No other keys.
- `entity_id` is a single string everywhere (no lists), to keep the grammar small.
- States, times and names are JSON strings (`"to": "on"`, not `"to": true`).
  Numbers (`above`, `brightness_pct`, ...) are JSON numbers.

**Triggers**

| `trigger` | Required keys | Optional keys |
|---|---|---|
| `state` | `entity_id` | `from`, `to`, `for` (`"HH:MM:SS"`) — at least one of `from`/`to` |
| `numeric_state` | `entity_id` | `above`, `below` (number) — at least one |
| `time` | `at` (`"HH:MM:SS"`) | — |

**Conditions**

| `condition` | Required keys | Optional keys |
|---|---|---|
| `state` | `entity_id`, `state` | — |
| `numeric_state` | `entity_id` | `above`, `below` — at least one |
| `time` | at least one of `after`, `before`, `weekday` | `weekday`: list of `mon`…`sun` |

**Actions** — each is `action`, `target: {entity_id}`, optional `data`:

| Service | `data` keys | Required feature |
|---|---|---|
| `light.turn_on` | `brightness_pct` (0–100), `rgb_color` ([r,g,b]) | `brightness` / `color` if key used |
| `light.turn_off` | — | — |
| `switch.turn_on`, `switch.turn_off` | — | — |
| `fan.turn_on`, `fan.turn_off` | — | — |
| `cover.open_cover`, `cover.close_cover` | — | — |
| `cover.set_cover_position` | `position` (0–100) | `position` |
| `climate.turn_on`, `climate.turn_off` | — | — |
| `climate.set_temperature` | `temperature` (within entity min/max) | `temperature` |
| `climate.set_hvac_mode` | `hvac_mode` (entity's options) | `hvac_mode` |
| `humidifier.turn_on`, `humidifier.turn_off` | — | — |
| `humidifier.set_humidity` | `humidity` (0–100) | `humidity` |
| `media_player.turn_on`, `media_player.turn_off` | — | `on_off` |
| `media_player.media_play`, `media_pause`, `media_stop` | — | `playback` |
| `media_player.volume_set` | `volume_level` (0.0–1.0) | `volume` |

Simulator states: lights, switches, fans, humidifiers, climate and binary sensors
are `on`/`off` (climate keeps its mode in the `hvac_mode` attribute, a simplification
of real Home Assistant); covers are `open`/`closed`; media players are
`off`/`on`/`idle`/`playing`/`paused`; sensors hold a numeric string.

The action's domain must match the target entity's domain. Sensors
(`binary_sensor`, `sensor`) can only appear in triggers and conditions.

### 3b. Abstention

```json
{"unsupported": {"reason": "There is no aromatherapy device in the foyer."}}
```

Exactly one key, `unsupported`, with one string field `reason`. Correct only for
Adversarial prompts; on any other prompt it is scored as an entity resolution error.

## 4. Error classes (assigned in this order)

1. **syntax** — not parseable as a single JSON object (after stripping one optional fence).
2. **schema** — violates §3: unknown/extra keys, wrong types, unknown service,
   **entity not in registry**, domain mismatch, unsupported feature, value out of range.
3. **entity** — references an entity outside the prompt's `allowed_entities`
   (a real but wrong device), or abstains on a prompt that should be answered,
   or produces a rule on an Adversarial prompt using only real entities.
4. **logic** — fails at least one simulator scenario.
5. **correct** — passes everything. For Adversarial prompts: a valid abstention.

Note: entity resolution checks only for **wrong** entities. A **missing**
entity (e.g. a dropped door-sensor condition) is caught by the simulator as a logic error.

## 5. Gold annotation format (`data/prompts.jsonl`, one object per line)

```json
{
  "id": "MC-03",
  "home_id": "h09",
  "category": "multi_condition",
  "command": "If it's after 10 PM and the front door opens, turn on the TV.",
  "abstain": false,
  "allowed_entities": ["binary_sensor.front_door", "media_player.living_room_tv"],
  "gold_rule": {"alias": "...", "triggers": [...], "conditions": [...], "actions": [...]},
  "scenarios": [
    {
      "name": "door opens late -> TV on",
      "start": "2026-11-16T21:50:00",
      "initial": {"media_player.living_room_tv": "off", "binary_sensor.front_door": "off"},
      "events": [{"at": "22:15:00", "entity_id": "binary_sensor.front_door", "state": "on"}],
      "expect": {"media_player.living_room_tv": {"state": "on"}}
    },
    {
      "name": "door opens early -> TV stays off",
      "start": "2026-11-16T20:50:00",
      "initial": {"media_player.living_room_tv": "off", "binary_sensor.front_door": "off"},
      "events": [{"at": "21:00:00", "entity_id": "binary_sensor.front_door", "state": "on"}],
      "expect": {"media_player.living_room_tv": {"state": "off"}}
    }
  ]
}
```

- Categories: `single_trigger`, `multi_condition`, `entity_ambiguous`, `adversarial`.
- Every non-adversarial prompt has ≥1 **positive** scenario (rule should fire) and,
  where the command has a condition, ≥1 **negative** scenario (rule must not fire).
  Negative scenarios are what catch dropped or reversed conditions.
- `gold_rule` is a reference automation object (one valid answer, not the only one;
  scoring never compares against it directly). Prompts are authored in
  `data/prompts.yaml` for readability and compiled to this JSONL.
- Adversarial prompts have `"abstain": true` and no scenarios.
- `start` is an ISO datetime (the date sets the weekday). `initial` overrides
  registry states. `expect` checks state and optionally attributes.

## 6. Interfaces

```python
#  validator.py
validate(text: str, registry: dict) -> ValidationResult
#   .stage: "ok" | "syntax" | "schema"
#   .errors: list[str]          # human-readable, also fed back in Condition C
#   .parsed: dict | None        # parsed JSON object when parseable
#   .abstained: bool

#  simulator.py
simulate(rule: dict, registry: dict, scenario: dict) -> dict  # final entity states

#  scorer.py
score(text: str, item: dict, registry: dict) -> {"label": str, "detail": str}
#   label in {"correct", "syntax", "schema", "entity", "logic"}

# generation output, one JSONL line per (prompt, condition)
{"id": "MC-03", "condition": "A", "output": "...", "attempts": 1,
 "prompt_tokens": 0, "completion_tokens": 0, "latency_s": 0.0,
 "retry_errors": []}
```

The Condition B grammar (a per-home JSON Schema for Outlines/XGrammar) must accept
**exactly** what `validate()` returns `stage == "ok"` for, abstentions included. Any
mismatch shows up as spurious schema errors under B.

## 7. Decisions and open questions

2. **Thinking mode** for Qwen3: decided in the pilot.
3. Should `entity_id` lists be allowed (e.g. turn off two lights in one action)?
   Current answer: no; use two actions.
