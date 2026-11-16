"""Scenario simulator for validated automations (SPEC.md section 5).

simulate(rule, registry, scenario) replays a scenario's events against one
automation and returns the final entity states:
    {entity_id: {"state": str, "attributes": dict}}

Semantics follow Home Assistant where it matters for our prompts:
- state triggers fire only on an actual state change matching from/to;
  with `for`, the new state must hold for that long.
- numeric_state triggers fire when the value crosses into the range
  (not when it is already inside it).
- time triggers fire when the clock reaches `at`.
- conditions are checked at trigger time; actions run in order, instantly.
- state changes caused by actions are re-checked against the triggers
  (capped, so a rule that toggles its own trigger cannot loop forever).
"""
import copy
from datetime import datetime, timedelta

WEEKDAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
MAX_RUNS = 50


class SimulationError(Exception):
    pass


def _hms(s):
    h, m, sec = (int(x) for x in s.split(":"))
    return timedelta(hours=h, minutes=m, seconds=sec)


def _initial_states(registry, scenario):
    st = {e["entity_id"]: {"state": str(e["state"]), "attributes": copy.deepcopy(e["attributes"])}
          for e in registry["entities"]}
    for eid, v in scenario.get("initial", {}).items():
        if eid not in st:
            raise SimulationError(f"scenario sets unknown entity {eid}")
        if isinstance(v, dict):
            st[eid]["state"] = str(v.get("state", st[eid]["state"]))
            st[eid]["attributes"].update(v.get("attributes", {}))
        else:
            st[eid]["state"] = str(v)
    return st


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _in_range(value, above, below):
    v = _num(value)
    if v is None:
        return False
    return (above is None or v > above) and (below is None or v < below)


class _Sim:
    def __init__(self, rule, registry, scenario):
        self.rule = rule
        self.st = _initial_states(registry, scenario)
        self.now = datetime.fromisoformat(scenario["start"])
        self.day0 = self.now.replace(hour=0, minute=0, second=0)
        self.pending = []   # (due_time, trigger_index, entity_id, expected_state)
        self.runs = 0

    # ---- conditions -------------------------------------------------------
    def _cond(self, c):
        kind = c["condition"]
        if kind == "state":
            want = c["state"]
            return self.st[c["entity_id"]]["state"] in (want if isinstance(want, list) else [want])
        if kind == "numeric_state":
            return _in_range(self.st[c["entity_id"]]["state"], c.get("above"), c.get("below"))
        if kind == "time":
            t = self.now - self.now.replace(hour=0, minute=0, second=0, microsecond=0)
            ok = True
            if "after" in c and "before" in c:
                a, b = _hms(c["after"]), _hms(c["before"])
                ok = (a <= t < b) if a <= b else (t >= a or t < b)   # window may span midnight
            elif "after" in c:
                ok = t >= _hms(c["after"])
            elif "before" in c:
                ok = t < _hms(c["before"])
            if "weekday" in c:
                ok = ok and WEEKDAY_NAMES[self.now.weekday()] in c["weekday"]
            return ok
        raise SimulationError(f"unknown condition {kind}")

    # ---- actions ----------------------------------------------------------
    def _act(self, a):
        svc = a["action"]
        eid = a["target"]["entity_id"]
        data = a.get("data", {})
        ent = self.st[eid]
        attrs = ent["attributes"]
        domain, verb = svc.split(".")
        if verb == "turn_on":
            ent["state"] = "on"
            if "brightness_pct" in data:
                attrs["brightness_pct"] = data["brightness_pct"]
            if "rgb_color" in data:
                attrs["rgb_color"] = list(data["rgb_color"])
        elif verb == "turn_off":
            ent["state"] = "off"
        elif verb == "open_cover":
            ent["state"] = "open"
            if "position" in attrs:
                attrs["position"] = 100
        elif verb == "close_cover":
            ent["state"] = "closed"
            if "position" in attrs:
                attrs["position"] = 0
        elif verb == "set_cover_position":
            attrs["position"] = data["position"]
            ent["state"] = "open" if data["position"] > 0 else "closed"
        elif verb == "set_temperature":
            attrs["temperature"] = data["temperature"]
        elif verb == "set_hvac_mode":
            attrs["hvac_mode"] = data["hvac_mode"]
        elif verb == "set_humidity":
            attrs["humidity"] = data["humidity"]
        elif verb == "media_play":
            ent["state"] = "playing"
        elif verb == "media_pause":
            ent["state"] = "paused"
        elif verb == "media_stop":
            ent["state"] = "idle"
        elif verb == "volume_set":
            attrs["volume_level"] = data["volume_level"]
        else:
            raise SimulationError(f"unknown action {svc}")

    def _fire(self):
        self.runs += 1
        if self.runs > MAX_RUNS:
            return
        if all(self._cond(c) for c in self.rule.get("conditions") or []):
            for a in self.rule["actions"]:
                before = {k: v["state"] for k, v in self.st.items()}
                self._act(a)
                for eid, old in before.items():
                    if self.st[eid]["state"] != old:
                        self._on_change(eid, old, self.st[eid]["state"])

    # ---- triggers ---------------------------------------------------------
    def _on_change(self, eid, old, new):
        """Called after any state change, from a scenario event or an action."""
        # Cancel `for` timers whose entity left the awaited state.
        self.pending = [p for p in self.pending if not (p[2] == eid and self.st[eid]["state"] != p[3])]
        for i, t in enumerate(self.rule["triggers"]):
            if t.get("entity_id") != eid:
                continue
            if t["trigger"] == "state":
                if "from" in t and old != t["from"]:
                    continue
                if "to" in t and new != t["to"]:
                    continue
                if "for" in t:
                    self.pending.append((self.now + _hms(t["for"]), i, eid, new))
                else:
                    self._fire()
            elif t["trigger"] == "numeric_state":
                lo, hi = t.get("above"), t.get("below")
                if _in_range(new, lo, hi) and not _in_range(old, lo, hi):
                    self._fire()

    def _time_points(self, end):
        """Time-trigger and `for` due times between now and end."""
        pts = []
        for i, t in enumerate(self.rule["triggers"]):
            if t["trigger"] == "time":
                d = self.day0 + _hms(t["at"])
                while d <= end:
                    if d >= self.now:
                        pts.append((d, "time", i))
                    d += timedelta(days=1)
        return pts

    def run(self, events, end):
        timeline = []
        for ev in events:
            at = ev["at"]
            when = datetime.fromisoformat(at) if "T" in at else self.day0 + _hms(at)
            if when < self.now:
                when += timedelta(days=1)   # "at" earlier than start means the next day
            timeline.append((when, "event", ev))
        timeline += self._time_points(end)
        timeline.sort(key=lambda x: (x[0], 0 if x[1] == "event" else 1))

        for when, kind, payload in timeline:
            self._advance(when)
            if kind == "event":
                eid = payload["entity_id"]
                if eid not in self.st:
                    raise SimulationError(f"scenario event on unknown entity {eid}")
                old = self.st[eid]["state"]
                new = str(payload["state"])
                self.st[eid]["state"] = new
                if old != new:
                    self._on_change(eid, old, new)
            else:
                self._fire()
        self._advance(end)
        return self.st

    def _advance(self, until):
        """Move the clock forward, firing any `for` timers that come due."""
        while True:
            due = sorted(p for p in self.pending if p[0] <= until)
            if not due:
                break
            p = due[0]
            self.pending.remove(p)
            self.now = p[0]
            if self.st[p[2]]["state"] == p[3]:
                self._fire()
        self.now = max(self.now, until)


def simulate(rule, registry, scenario):
    sim = _Sim(rule, registry, scenario)
    start = sim.now
    events = scenario.get("events", [])
    # Run until `until` if given, else 1 hour after the last event (enough for `for` timers).
    if "until" in scenario:
        u = scenario["until"]
        end = datetime.fromisoformat(u) if "T" in u else sim.day0 + _hms(u)
    else:
        last = start
        for ev in events:
            at = ev["at"]
            w = datetime.fromisoformat(at) if "T" in at else sim.day0 + _hms(at)
            if w < start:
                w += timedelta(days=1)
            last = max(last, w)
        end = last + timedelta(hours=1)
    return sim.run(events, end)


def check_expectations(final, expect):
    """Return a list of human-readable mismatches (empty list = scenario passed)."""
    problems = []
    for eid, want in expect.items():
        got = final.get(eid)
        if got is None:
            problems.append(f"{eid}: not found")
            continue
        if "state" in want and got["state"] != str(want["state"]):
            problems.append(f"{eid}: state {got['state']!r}, expected {want['state']!r}")
        for k, v in want.get("attributes", {}).items():
            g = got["attributes"].get(k)
            same = (abs(float(g) - float(v)) < 1e-6) if _num(g) is not None and _num(v) is not None else g == v
            if not same:
                problems.append(f"{eid}.{k}: {g!r}, expected {v!r}")
    return problems
