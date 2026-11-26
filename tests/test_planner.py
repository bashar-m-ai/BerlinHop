import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from backend import planner, sources

DEP = datetime(2026, 11, 26, 17, 45, tzinfo=ZoneInfo("Europe/Berlin"))
ORIGIN = {"lat": 52.5240, "lon": 13.4868, "name": "Frankfurter Allee 100"}
DEST = {"lat": 52.4941, "lon": 13.4186, "name": "Graefestraße 10"}


def stop(i, name, lat, lon):
    return {"type": "stop", "id": i, "name": name, "location": {"type": "location", "id": i, "latitude": lat, "longitude": lon}}


def t(h, m):
    return f"2026-11-26T{h:02d}:{m:02d}:00+01:00"


BOARD = stop("900160005", "Roederplatz (Berlin)", 52.5262, 13.4856)
ALIGHT = stop("900120004", "S Warschauer Str. (Berlin)", 52.5058, 13.4497)


def tram_leg(dep, arr):
    return {"origin": BOARD, "destination": ALIGHT, "departure": dep, "plannedDeparture": dep, "departureDelay": 60,
            "arrival": arr, "arrivalDelay": 60, "line": {"name": "M13", "product": "tram", "mode": "train"},
            "direction": "S Warschauer Str.",
            "polyline": {"type": "FeatureCollection", "features": [
                {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [13.4856, 52.5262]}},
                {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [13.4497, 52.5058]}}]}}


def walk(o, d, dep, arr):
    return {"origin": o, "destination": d, "departure": dep, "arrival": arr, "walking": True, "distance": 400}


async def fake_journeys(origin, destination, departure, tram_only=False, bike=False, results=3):
    addr_o = {"type": "location", "address": origin.get("name"), "latitude": origin.get("lat"), "longitude": origin.get("lon")}
    if tram_only and "id" not in origin:  # discovery
        return [{"legs": [walk(addr_o, BOARD, t(17, 45), t(17, 52)), tram_leg(t(17, 53), t(18, 8)),
                          walk(ALIGHT, {"type": "location", "address": "Graefestr", "latitude": 52.49, "longitude": 13.41}, t(18, 8), t(18, 40))]}]
    if tram_only and "id" not in destination:  # from a boarding stop towards the destination
        return [{"legs": [tram_leg(t(17, 50), t(18, 5))]}]
    if tram_only:  # stop to stop: next tram after the bike arrives
        assert departure >= DEP
        return [{"legs": [tram_leg(t(17, 52), t(18, 7))]}]
    # normal transit
    sub = stop("900120005", "U Schönleinstr. (Berlin)", 52.4932, 13.4224)
    return [{"legs": [walk(addr_o, BOARD, t(17, 45), t(17, 52)),
                      {**tram_leg(t(17, 53), t(18, 8)), "destination": sub, "line": {"name": "M10", "product": "tram"}},
                      walk(sub, {"type": "location", "address": "Graefestr", "latitude": 52.49, "longitude": 13.41}, t(18, 8), t(18, 33))]}]


FAR = stop("900160010", "Frankfurter Tor (Berlin)", 52.5157, 13.4537)


async def fake_nearby(lat, lon, metres):
    return [BOARD, FAR]


async def fake_bike(start, end):
    dist = abs(start[0] - end[0]) + abs(start[1] - end[1])
    seconds = int(dist * 13000)
    return {"seconds": seconds, "metres": int(dist * 60000), "coords": [list(start), list(end)]}


def test_plan(monkeypatch):
    monkeypatch.setattr(sources, "journeys", fake_journeys)
    monkeypatch.setattr(sources, "bike_route", fake_bike)
    monkeypatch.setattr(sources, "tram_stops_near", fake_nearby)
    result = asyncio.run(planner.plan_trip(ORIGIN, DEST, DEP))
    types = {o["type"]: o for o in result["options"]}
    assert set(types) == {"cycle", "transit", "bike_tram"}
    bt = types["bike_tram"]
    assert bt["experimental"] and bt["live"]
    assert bt["title"] == "Your bike + M13"
    assert [l["mode"] for l in bt["legs"]] == ["bike", "wait", "tram", "bike"]
    assert bt["legs"][2]["bike_on_board"]
    assert types["transit"]["minutes"] == 48       # 17:45 -> 18:33
    assert result["recommendation"] in {"faster", "easier", "cycle", "transit"}
    print({k: (v["minutes"], v["cycling_minutes"]) for k, v in types.items()}, result["recommendation"])


def test_plan_survives_one_service_failing(monkeypatch):
    async def broken(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(sources, "journeys", broken)
    monkeypatch.setattr(sources, "bike_route", fake_bike)
    monkeypatch.setattr(sources, "tram_stops_near", broken)
    result = asyncio.run(planner.plan_trip(ORIGIN, DEST, DEP))
    assert [o["type"] for o in result["options"]] == ["cycle"]
    assert set(result["problems"]) == {"transit", "bike_tram"}
    assert result["recommendation"] == "cycle"
