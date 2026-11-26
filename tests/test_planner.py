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

    def __init__(self, stations, connections, transit_minutes=45, headway=6, fail=False, suggestions=None,
                 routes=None, nearby_limit=None):
        self.stations = {s["id"]: s for s in stations}
        self.connections = connections
        self.transit_minutes = transit_minutes
        self.headway = headway
        self.fail = fail
        self.suggestions = suggestions   # what VBB suggests for walking-style questions (None = everything)
        self.routes = routes or {}       # {board_id: [(line, product, [stop ids after board])]}
        self.nearby_limit = nearby_limit # like VBB: only the N nearest stops

    def install(self, monkeypatch):
        monkeypatch.setattr(sources, "bike_stations_near", self.nearby)
        monkeypatch.setattr(sources, "journeys", self.journeys)
        monkeypatch.setattr(sources, "bike_route", self.bike)
        monkeypatch.setattr(sources, "line_routes", self.line_routes)

    async def line_routes(self, stop_id, departure, max_trips=6):
        return [{"line": l, "product": p, "stops": [self.stations[i] for i in ids]} for l, p, ids in self.routes.get(stop_id, [])]

    async def nearby(self, lat, lon, metres):
        if self.fail:
            raise RuntimeError("VBB did not answer")
        here = {"lat": lat, "lon": lon}
        found = [s for s in self.stations.values() if _m(here, s) <= metres]
        return sorted(found, key=lambda s: _m(here, s))[:self.nearby_limit]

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
                       results=3, max_transfers=None, stopovers=False, tram_only=False):
        if self.fail:
            raise RuntimeError("VBB did not answer")
        if not bike_transport_only:
            end = departure + timedelta(minutes=self.transit_minutes)
            any_station = next(iter(self.stations.values()))
            return [{"legs": [{"origin": any_station, "destination": any_station, "departure": iso(departure),
                               "arrival": iso(end), "departureDelay": 0, "line": {"name": "U5", "product": "subway"}}]}]
        stop_to_stop = origin.get("id") and destination.get("id")
        allowed = self.connections if (stop_to_stop or self.suggestions is None) else self.suggestions
        pairs = [k for k in allowed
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



def test_real_trip_graefestrasse_to_alfred_jung_strasse(monkeypatch):
    """Bashar's own trip: cycle to Warschauer Str., M13 straight to Möllendorffstr., cycle home.
    VBB only suggests the nearby U-Bahn with a change; Berlin Hop must find the direct M13 itself."""
    graefe = {"name": "Graefestr.", "lat": 52.4941, "lon": 13.4186}
    alfred = {"name": "Alfred-Jung-Straße", "lat": 52.5195, "lon": 13.4930}
    kotti = station("u8", "U Kottbusser Tor", 52.4993, 13.4183, subway=True)
    kotti["lines"] = [{"name": "U8", "product": "subway"}]
    warschauer = station("w", "S+U Warschauer Str.", 52.5058, 13.4497, tram=True)
    warschauer["lines"] = [{"name": "M13", "product": "tram"}, {"name": "M10", "product": "tram"}]
    moellendorff = station("m", "Möllendorffstr./Storkower Str.", 52.5225, 13.4870, tram=True)
    moellendorff["lines"] = [{"name": "M13", "product": "tram"}]
    frankfurter = station("f", "U Frankfurter Allee", 52.5146, 13.4752, subway=True)
    frankfurter["lines"] = [{"name": "U5", "product": "subway"}]
    FakeBerlin([kotti, warschauer, moellendorff, frankfurter], {
        ("u8", "f"): [("U8", "subway", 8), ("U5", "subway", 9)],   # what VBB suggests
        ("w", "m"): [("M13", "tram", 13)],                          # the direct tram
    }, suggestions={("u8", "f"): None}).install(monkeypatch)
    result = plan(graefe, alfred)
    titles = [o["title"] for o in result["options"] if o["type"] == "bike_tram"]
    assert "Your bike + M13" in titles
    m13 = next(o for o in result["options"] if o["title"] == "Your bike + M13")
    assert m13["transfers"] == 0 and m13["board"]["name"] == "S+U Warschauer Str."
    assert any(c["line"] == "M13" for c in result["search"]["same_line"])
    print({o["label"]: (o["title"], o["minutes"], o["cycling_minutes"], o["transfers"]) for o in result["options"]})


def test_bike_ticket_rules():
    from backend.planner import bike_ticket
    stopovers = lambda n: [{}] * (n + 1)
    tram = lambda n: {"line": {"product": "tram"}, "stopovers": stopovers(n)}
    ubahn = lambda n: {"line": {"product": "subway"}, "stopovers": stopovers(n)}
    assert bike_ticket([tram(6)])["kind"] == "short"
    assert bike_ticket([tram(7)])["kind"] == "single"
    assert bike_ticket([ubahn(2), ubahn(1)])["kind"] == "short"     # changes allowed on U/S
    assert bike_ticket([ubahn(3), ubahn(1)])["kind"] == "single"
    assert bike_ticket([tram(2), tram(2)])["kind"] == "single"      # tram: no change allowed
    assert bike_ticket([{"line": {"product": "tram"}}])["kind"] == "single"   # unknown -> safe choice


def test_most_relaxed_option():
    from backend.combos import _choose
    def opt(title, minutes, cycling, transfers, board):
        return {"option": {"title": title, "minutes": minutes, "cycling_minutes": cycling, "wait_minutes": 2,
                           "transfers": transfers, "board": {"id": board}}}
    built = [opt("Bike + S41", 18, 9, 0, "a"), opt("Bike + M13 + S41", 28, 6, 1, "b"), opt("Bike + M13", 31, 9, 0, "c")]
    _choose(built)
    labels = {p["option"]["title"]: p["option"].get("label") for p in built}
    assert labels["Bike + M13"] == "relaxed"
    assert labels["Bike + S41"] == "fastest"



def test_follows_the_line_to_a_far_exit(monkeypatch):
    """M13 from Möllendorffstr. to Warschauer Str., then bike to Graefestr.: the exit is too far from the
    destination for the nearby search, so only following the line finds it."""
    A = station("A", "Möllendorffstr.", 52.5205, 13.4790, tram=True)
    W = station("W", "Warschauer Str.", 52.5058, 13.4496, tram=True)
    K = station("K", "Kottbusser Tor", 52.4993, 13.4181, subway=True)
    fake = FakeBerlin([A, W, K], {("A", "W"): [("M13", "tram", 18)]}, suggestions={},
                      routes={"A": [("M13", "tram", ["W"])]}, nearby_limit=1)
    fake.install(monkeypatch)
    origin = {"lat": 52.5205, "lon": 13.4790, "name": "Möllendorffstr."}
    dest = {"lat": 52.4900, "lon": 13.4210, "name": "Graefestr."}
    plan = asyncio.run(planner.plan_trip(origin, dest, DEP))
    titles = [o["title"] for o in plan["options"] if o["type"] == "bike_tram"]
    assert any("M13" in t for t in titles), titles
    assert any(o.get("tram_first") for o in plan["options"])          # tram is always shown first
