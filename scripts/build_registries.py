"""Build Home Assistant-style device registries from HomeBench homes.

Usage:
    python scripts/build_registries.py <path/to/home_status_method.jsonl> data/registries

See SPEC.md section 1 for what is kept, dropped and added.
"""
import json
import sys
from pathlib import Path

HOMES = [0, 9, 24, 43, 93]
# Homes that get near-duplicate devices for the Entity-Ambiguous category.
DUPLICATE_HOMES = {24, 43}
DUP_ROOMS = ["living_room", "master_bedroom"]

DROPPED = {"trash", "water_heater"}
CELSIUS_RANGE = (16, 30)   # setpoint range used for every climate device
ROOM_FIX = {"ding_room": "dining_room"}


def nice(room):
    return room.replace("_", " ")


def num(x):
    return int(float(x))


def attr(raw, key):
    """HomeBench attribute lookup that tolerates stray whitespace in keys."""
    for k, v in raw.items():
        if k.strip() == key:
            return v
    return None


def convert(room, dev, raw):
    """Map one HomeBench device to a list of registry entities (usually one)."""
    a = raw["attributes"]
    state = raw["state"]
    ents = []

    def ent(entity_id, domain, name, state, attributes, features):
        return {
            "entity_id": entity_id,
            "domain": domain,
            "name": name,
            "room": room,
            "device_class": None,
            "state": state,
            "attributes": attributes,
            "features": features,
            "source": "homebench",
        }

    if dev == "light":
        feats, attrs = ["turn_on", "turn_off"], {}
        b, c = attr(a, "brightness"), attr(a, "color")
        if b:
            feats.append("brightness")
            attrs["brightness_pct"] = num(b["value"])
        if c:
            feats.append("color")
            attrs["rgb_color"] = list(c["value"])
        ents.append(ent(f"light.{room}", "light", f"{nice(room).capitalize()} light",
                        state, attrs, feats))

    elif dev in ("air_conditioner", "heating"):
        suffix, label = ("ac", "air conditioner") if dev == "air_conditioner" else ("heater", "heater")
        t, m = attr(a, "temperature"), attr(a, "mode")
        feats = ["turn_on", "turn_off"]
        attrs = {}
        if t:
            feats.append("temperature")
            lo, hi, cur = num(t["lowest"]), num(t["highest"]), num(t["value"])
            if (lo, hi) != CELSIUS_RANGE:
                # Some HomeBench heaters use a 30-100 scale while every other climate
                # device and all our sensors are in °C. Rescale linearly onto 16-30 °C.
                cur = round(CELSIUS_RANGE[0] + (cur - lo) * (CELSIUS_RANGE[1] - CELSIUS_RANGE[0]) / (hi - lo))
                lo, hi = CELSIUS_RANGE
            attrs.update(temperature=cur, min_temp=lo, max_temp=hi)
        if m:
            feats.append("hvac_mode")
            attrs.update(hvac_mode=m["value"], hvac_modes=list(m["options"]))
        ents.append(ent(f"climate.{room}_{suffix}", "climate", f"{nice(room).capitalize()} {label}",
                        state, attrs, feats))

    elif dev in ("curtain", "blinds", "garage_door"):
        feats, attrs = ["open_cover", "close_cover"], {}
        d = attr(a, "degree")
        if d:
            feats.append("position")
            attrs["position"] = num(d["value"])
        if dev == "garage_door":
            eid, name = "cover.garage_door", "Garage door"
        else:
            eid, name = f"cover.{room}_{dev}", f"{nice(room).capitalize()} {dev}"
        ents.append(ent(eid, "cover", name, state, attrs, feats))

    elif dev == "fan":
        ents.append(ent(f"fan.{room}_fan", "fan", f"{nice(room).capitalize()} fan",
                        state, {}, ["turn_on", "turn_off"]))

    elif dev in ("humidifier", "dehumidifiers"):
        kind = "humidifier" if dev == "humidifier" else "dehumidifier"
        feats, attrs = ["turn_on", "turn_off"], {}
        i = attr(a, "intensity")
        if i:
            feats.append("humidity")
            attrs["humidity"] = num(i["value"])
        ents.append(ent(f"humidifier.{room}_{kind}", "humidifier",
                        f"{nice(room).capitalize()} {kind}", state, attrs, feats))

    elif dev in ("air_purifiers", "aromatherapy"):
        kind = "air_purifier" if dev == "air_purifiers" else "aromatherapy"
        ents.append(ent(f"switch.{room}_{kind}", "switch",
                        f"{nice(room).capitalize()} {kind.replace('_', ' ')}",
                        state, {}, ["turn_on", "turn_off"]))

    elif dev == "media_player":
        feats, attrs = ["playback"], {}
        v = attr(a, "volume")
        if v:
            feats.append("volume")
            attrs["volume_level"] = round(num(v["value"]) / 100, 2)
        st = {"stopped": "idle"}.get(state, state)
        ents.append(ent(f"media_player.{room}_speaker", "media_player",
                        f"{nice(room).capitalize()} speaker", st, attrs, feats))
    else:
        raise ValueError(f"unmapped device {dev}")
    return ents


def added(entity_id, domain, name, room, state, device_class=None, features=None, attributes=None):
    return {
        "entity_id": entity_id,
        "domain": domain,
        "name": name,
        "room": room,
        "device_class": device_class,
        "state": state,
        "attributes": attributes or {},
        "features": features or [],
        "source": "added",
    }


def sensor_pack(rooms):
    """Sensors added to every home (HomeBench has none)."""
    s = [
        added("binary_sensor.front_door", "binary_sensor", "Front door", "foyer", "off", "door"),
        added("binary_sensor.back_door", "binary_sensor", "Back door", "kitchen", "off", "door"),
        added("sensor.outdoor_temperature", "sensor", "Outdoor temperature", "outdoor", "12",
              "temperature", attributes={"unit_of_measurement": "°C"}),
        added("media_player.living_room_tv", "media_player", "Living room TV", "living_room", "off",
              "tv", features=["on_off", "playback", "volume"], attributes={"volume_level": 0.2}),
    ]
    for r in ["living_room", "foyer", "corridor", "kitchen", "bathroom", "garage"]:
        if r in rooms:
            s.append(added(f"binary_sensor.{r}_motion", "binary_sensor",
                           f"{nice(r).capitalize()} motion", r, "off", "motion"))
    for r in ["living_room", "master_bedroom"]:
        s.append(added(f"binary_sensor.{r}_window", "binary_sensor",
                       f"{nice(r).capitalize()} window", r, "off", "window"))
    for r, v in [("living_room", "21"), ("master_bedroom", "20"), ("study_room", "22")]:
        s.append(added(f"sensor.{r}_temperature", "sensor", f"{nice(r).capitalize()} temperature",
                       r, v, "temperature", attributes={"unit_of_measurement": "°C"}))
    for r, v in [("bathroom", "55"), ("living_room", "45")]:
        s.append(added(f"sensor.{r}_humidity", "sensor", f"{nice(r).capitalize()} humidity",
                       r, v, "humidity", attributes={"unit_of_measurement": "%"}))
    s.append(added("sensor.living_room_illuminance", "sensor", "Living room illuminance",
                   "living_room", "300", "illuminance", attributes={"unit_of_measurement": "lx"}))
    return s


def add_duplicates(entities):
    """Split the main light in DUP_ROOMS into a ceiling light and a lamp."""
    out = []
    for e in entities:
        if e["domain"] == "light" and e["room"] in DUP_ROOMS:
            room = e["room"]
            ceiling = dict(e, entity_id=f"light.{room}_ceiling",
                           name=f"{nice(room).capitalize()} ceiling light")
            lamp = dict(e, entity_id=f"light.{room}_lamp",
                        name=f"{nice(room).capitalize()} floor lamp",
                        state="off", source="added",
                        features=["turn_on", "turn_off", "brightness"],
                        attributes={"brightness_pct": 40})
            out += [ceiling, lamp]
        else:
            out.append(e)
    return out


def build(home):
    hid = home["home_id"]
    entities = []
    rooms = []
    for raw_room, devices in home["home_status"].items():
        if raw_room == "VacuumRobot":
            continue
        room = ROOM_FIX.get(raw_room, raw_room)
        rooms.append(room)
        for dev, raw in devices.items():
            if dev == "room_name" or dev in DROPPED:
                continue
            entities += convert(room, dev, raw)
    entities += sensor_pack(rooms)
    if hid in DUPLICATE_HOMES:
        entities = add_duplicates(entities)
    ids = [e["entity_id"] for e in entities]
    assert len(ids) == len(set(ids)), f"duplicate entity ids in home {hid}"
    entities.sort(key=lambda e: e["entity_id"])
    return {"home_id": f"h{hid:02d}", "source_home_id": hid, "entities": entities}


def main(src, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    homes = {}
    with open(src) as f:
        for line in f:
            h = json.loads(line)
            homes[h["home_id"]] = h
    for hid in HOMES:
        reg = build(homes[hid])
        path = out / f"{reg['home_id']}.json"
        path.write_text(json.dumps(reg, indent=2, ensure_ascii=False) + "\n")
        print(f"{path}: {len(reg['entities'])} entities")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
