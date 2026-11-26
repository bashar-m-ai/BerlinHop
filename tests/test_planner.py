"""Combination search tests in a small fake Berlin (no internet needed)."""
import asyncio
import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from backend import planner, sources

BERLIN = ZoneInfo("Europe/Berlin")
DEP = datetime(2026, 11, 26, 17, 45, tzinfo=BERLIN)


def station(i, name, lat, lon, **products):
    return {"type": "stop", "id": i, "name": name, "products": products,
            "location": {"type": "location", "id": i, "latitude": lat, "longitude": lon}}


def iso(dt):
    return dt.isoformat()


class FakeBerlin:
    """connections: {(board_id, exit_id): [(line, product, minutes), ...]}  (two items = one change)"""

    def __init__(self, stations, connections, transit_minutes=45, headway=6, fail=False):
        self.stations = {s["id"]: s for s in stations}
        self.connections = connections
        self.transit_minutes = transit_minutes
        self.headway = headway
        self.fail = fail

    def install(self, monkeypatch):
        monkeypatch.setattr(sources, "bike_stations_near", self.nearby)
        monkeypatch.setattr(sources, "journeys", self.journeys)
        monkeypatch.setattr(sources, "bike_route", self.bike)

    async def nearby(self, lat, lon, metres):
        if self.fail:
            raise RuntimeError("VBB did not answer")
        here = {"lat": lat, "lon": lon}
        found = [s for s in self.stations.values() if _m(here, s) <= metres]
        return sorted(found, key=lambda s: _m(here, s))

    def _ride(self, board, exit_, start):
        legs, clock = [], start
        wait = (-(clock - DEP).total_seconds() / 60) % self.headway
        clock += timedelta(minutes=wait)
        rides = self.connections[(board, exit_)]
        stops = [board] + [f"{board}-x"] * (len(rides) - 1) + [exit_]
        for n, (line, product, minutes) in enumerate(rides):
            a = self.stations.get(stops[n]) or {**self.stations[board], "id": stops[n], "name": "Change station"}
            b = self.stations.get(stops[n + 1]) or {**self.stations[exit_], "id": stops[n + 1], "name": "Change station"}
            end = clock + timedelta(minutes=minutes)
            legs.append({"origin": a, "destination": b, "departure": iso(clock), "arrival": iso(end),
                         "departureDelay": 0, "line": {"name": line, "product": product}})
            clock = end + timedelta(minutes=4 if n < len(rides) - 1 else 0)   # 4 min change
        return legs

    async def journeys(self, origin, destination, departure, bike_transport_only=False, bike=False,
                       results=3, max_transfers=None):
        if self.fail:
            raise RuntimeError("VBB did not answer")
        if not bike_transport_only:
            end = departure + timedelta(minutes=self.transit_minutes)
            any_station = next(iter(self.stations.values()))
            return [{"legs": [{"origin": any_station, "destination": any_station, "departure": iso(departure),
                               "arrival": iso(end), "departureDelay": 0, "line": {"name": "U5", "product": "subway"}}]}]
        pairs = [k for k in self.connections
                 if (origin.get("id") in (None, k[0])) and (destination.get("id") in (None, k[1]))]
        return [{"legs": self._ride(b, e, departure)} for b, e in pairs][:results]

    async def bike(self, start, end):
        metres = _m({"lon": start[0], "lat": start[1]}, {"lon": end[0], "lat": end[1]}) * 1.3
        return {"seconds": int(metres / 1000 / 16 * 3600), "metres": int(metres), "coords": [list(start), list(end)]}


def _m(a, b):
    la = a.get("lat", (a.get("location") or {}).get("latitude"))
    lo = a.get("lon", (a.get("location") or {}).get("longitude"))
    lb = b.get("lat", (b.get("location") or {}).get("latitude"))
    lob = b.get("lon", (b.get("location") or {}).get("longitude"))
    return math.hypot((la - lb) * 111_000, (lo - lob) * 111_000 * math.cos(math.radians(52.5)))


def plan(origin, dest, debug=True):
    return asyncio.run(planner.plan_trip(origin, dest, DEP, debug=debug))


def combos(result):
    return {o["label"]: o for o in result["options"] if o["type"] == "bike_tram"}


START = {"name": "Alexanderplatz", "lat": 52.5219, "lon": 13.4132}
END = {"name": "Hohenschönhausen", "lat": 52.5418, "lon": 13.5013}

NEAR_TRAM = station("t1", "Tram stop near start", 52.5225, 13.4150, tram=True)
FAR_S = station("s1", "S-Bahn 2 km away", 52.5250, 13.4420, suburban=True)
END_TRAM = station("t9", "Tram stop at end", 52.5410, 13.4990, tram=True)
END_S = station("s9", "S-Bahn 1.5 km from end", 52.5330, 13.4850, suburban=True)


def test_cycling_farther_reaches_a_faster_line(monkeypatch):
    FakeBerlin([NEAR_TRAM, FAR_S, END_TRAM, END_S], {
        ("t1", "t9"): [("M5", "tram", 30)],
        ("s1", "s9"): [("S7", "suburban", 8)],
    }).install(monkeypatch)
    result = plan(START, END)
    found = combos(result)
    assert found["fastest"]["title"] == "Your bike + S7"
    assert found["less_cycling"]["title"] == "Your bike + M5"
    assert found["fastest"]["cycling_minutes"] > found["less_cycling"]["cycling_minutes"]
    statuses = {c["lines"]: c["status"] for c in result["search"]["candidates"]}
    assert statuses["S7"] == "selected: fastest"


def test_more_active_avoids_a_change(monkeypatch):
    FakeBerlin([NEAR_TRAM, FAR_S, END_TRAM, END_S], {
        ("t1", "t9"): [("M4", "tram", 8), ("M5", "tram", 8)],    # one change
        ("s1", "t9"): [("M6", "tram", 16)],                       # direct, but farther to cycle
    }, headway=6).install(monkeypatch)
    found = combos(plan(START, END))
    assert found["fastest"]["transfers"] in (0, 1)
    active = found.get("more_active")
    if found["fastest"]["transfers"] == 1:
        assert active and active["transfers"] == 0
        assert active["cycling_minutes"] >= found["fastest"]["cycling_minutes"] + 5


def test_steps_show_wait_and_change(monkeypatch):
    FakeBerlin([NEAR_TRAM, END_TRAM], {("t1", "t9"): [("M4", "tram", 8), ("M5", "tram", 8)]}).install(monkeypatch)
    option = combos(plan(START, END))["fastest"]
    modes = [l["mode"] for l in option["legs"]]
    assert modes == ["bike", "wait", "tram", "change", "tram", "bike"]
    change = option["legs"][3]
    assert change["from_line"] == "M4" and change["line"] == "M5" and change["minutes"] >= 4
    assert option["transfers"] == 1 and option["wait_minutes"] == option["legs"][1]["minutes"] + change["minutes"]


def test_same_departure_and_door_to_door(monkeypatch):
    FakeBerlin([NEAR_TRAM, END_TRAM], {("t1", "t9"): [("M5", "tram", 20)]}).install(monkeypatch)
    result = plan(START, END)
    for option in result["options"]:
        assert option["departure"] == DEP.isoformat()
        total = (datetime.fromisoformat(option["arrival"]) - DEP).total_seconds() / 60
        assert abs(option["minutes"] - total) < 1.01


def test_no_combination_is_honest(monkeypatch):
    FakeBerlin([NEAR_TRAM], {}).install(monkeypatch)
    result = plan(START, END)
    assert not combos(result)
    assert result["problems"]["combined"]["kind"] == "none"


def test_service_failure_is_reported_as_failure(monkeypatch):
    FakeBerlin([NEAR_TRAM], {}, fail=True).install(monkeypatch)
    result = plan(START, END)
    assert [o["type"] for o in result["options"]] == ["cycle"]
    assert result["problems"]["combined"]["kind"] == "failed"


def test_bus_never_carries_the_bike(monkeypatch):
    FakeBerlin([NEAR_TRAM, END_TRAM], {("t1", "t9"): [("240", "bus", 10)]}).install(monkeypatch)
    result = plan(START, END)
    assert not combos(result)
    assert any("bus" in c["status"] for c in result["search"]["candidates"])


def test_no_invented_alternatives(monkeypatch):
    FakeBerlin([NEAR_TRAM, END_TRAM], {("t1", "t9"): [("M5", "tram", 20)]}).install(monkeypatch)
    assert list(combos(plan(START, END))) == ["fastest"]


def test_two_different_shortcuts_one_more_one_less_cycling(monkeypatch):
    FakeBerlin([NEAR_TRAM, FAR_S, END_TRAM, END_S], {
        ("t1", "t9"): [("M5", "tram", 20)],       # little cycling
        ("s1", "s9"): [("S7", "suburban", 10)],   # more cycling, a bit quicker or slower
    }).install(monkeypatch)
    found = combos(plan(START, END))
    assert len(found) == 2
    a, b = found.values()
    assert a["title"] != b["title"]
    assert a["cycling_minutes"] != b["cycling_minutes"]
