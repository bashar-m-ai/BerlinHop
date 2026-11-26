"""HQ's test scenarios (26 Nov), using a fake Berlin so no internet is needed."""
import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from backend import planner, sources

DEP = datetime(2026, 11, 26, 17, 45, tzinfo=ZoneInfo("Europe/Berlin"))


def stop(i, name, lat, lon):
    return {"type": "stop", "id": i, "name": name,
            "location": {"type": "location", "id": i, "latitude": lat, "longitude": lon}}


def t(minutes_after_1745):
    total = 17 * 60 + 45 + minutes_after_1745
    return f"2026-11-26T{total // 60:02d}:{total % 60:02d}:00+01:00"


def ride(board, alight, product, line, dep, arr, delay=60):
    return {"origin": board, "destination": alight, "departure": t(dep), "arrival": t(arr),
            "departureDelay": delay, "line": {"name": line, "product": product},
            "polyline": {"type": "FeatureCollection", "features": [
                {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [board["location"]["longitude"], board["location"]["latitude"]]}},
                {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [alight["location"]["longitude"], alight["location"]["latitude"]]}}]}}


def walk(o, d, dep, arr):
    return {"origin": o, "destination": d, "departure": t(dep), "arrival": t(arr), "walking": True}


def place(p):
    return {"type": "location", "address": p["name"], "latitude": p["lat"], "longitude": p["lon"]}


def make_world(monkeypatch, *, product, line, near, ride_minutes, transit_minutes, bike_speed=13000, fail=False):
    """A tiny fake Berlin: one station near the start, one near the end, one line between them."""
    board, alight = near

    async def nearby(lat, lon, metres):
        if fail:
            raise RuntimeError("VBB did not answer")
        return [board] if board else []

    async def journeys(origin, destination, departure, bike_transport_only=False, bike=False,
                       results=3, max_transfers=None):
        if fail:
            raise RuntimeError("VBB did not answer")
        if bike_transport_only:
            if not board:
                return []
            offset = int((departure - DEP).total_seconds() // 60) + 1
            return [{"legs": [ride(board, alight, product, line, offset, offset + ride_minutes)]}]
        start = place(origin) if "lat" in origin else origin
        end = place(destination) if "lat" in destination else destination
        return [{"legs": [walk(start, board or alight, 0, 6),
                          ride(board or alight, alight, "subway", "U5", 7, 7 + transit_minutes - 12),
                          walk(alight, end, transit_minutes - 5, transit_minutes)]}]

    async def bike(start, end):
        dist = abs(start[0] - end[0]) + abs(start[1] - end[1])
        return {"seconds": int(dist * bike_speed), "metres": int(dist * 60000), "coords": [list(start), list(end)]}

    monkeypatch.setattr(sources, "bike_stations_near", nearby)
    monkeypatch.setattr(sources, "journeys", journeys)
    monkeypatch.setattr(sources, "bike_route", bike)


def plan(origin, dest):
    return asyncio.run(planner.plan_trip(origin, dest, DEP))


def by_type(result):
    return {o["type"]: o for o in result["options"]}


# Places
LICHTENBERG = {"name": "Storkower Str.", "lat": 52.5262, "lon": 13.4856}
KREUZBERG = {"name": "Graefestraße 10", "lat": 52.4941, "lon": 13.4186}
CHARLOTTENBURG = {"name": "Kantstraße 50", "lat": 52.5055, "lon": 13.3050}
FRIEDRICHSHAIN = {"name": "Boxhagener Str. 30", "lat": 52.5110, "lon": 13.4600}
SCHOENEBERG = {"name": "Akazienstraße 5", "lat": 52.4880, "lon": 13.3530}
MITTE = {"name": "Torstraße 100", "lat": 52.5290, "lon": 13.4020}


def test_1_east_berlin_tram(monkeypatch):
    board = stop("900160005", "Roederplatz (Berlin)", 52.5262, 13.4856)
    alight = stop("900120004", "S Warschauer Str. (Berlin)", 52.5058, 13.4497)
    make_world(monkeypatch, product="tram", line="M13", near=(board, alight), ride_minutes=15, transit_minutes=48)
    result = plan(LICHTENBERG, KREUZBERG)
    combo = by_type(result)["bike_tram"]
    assert combo["title"] == "Your bike + M13"
    assert [l["mode"] for l in combo["legs"]] == ["bike", "wait", "tram", "bike"]
    assert combo["legs"][2]["bike_on_board"]


def test_2_west_berlin_s_bahn(monkeypatch):
    board = stop("900024101", "S Charlottenburg (Berlin)", 52.5050, 13.3040)
    alight = stop("900100003", "S Alexanderplatz (Berlin)", 52.5215, 13.4110)
    make_world(monkeypatch, product="suburban", line="S7", near=(board, alight), ride_minutes=17, transit_minutes=40)
    result = plan(CHARLOTTENBURG, MITTE)
    combo = by_type(result)["bike_tram"]
    assert combo["title"] == "Your bike + S7"
    assert combo["legs"][2]["mode"] == "suburban"


def test_3_u_bahn(monkeypatch):
    board = stop("900056104", "U Eisenacher Str. (Berlin)", 52.4893, 13.3520)
    alight = stop("900100023", "U Rosa-Luxemburg-Platz (Berlin)", 52.5280, 13.4100)
    make_world(monkeypatch, product="subway", line="U2", near=(board, alight), ride_minutes=20, transit_minutes=38)
    result = plan(SCHOENEBERG, MITTE)
    assert by_type(result)["bike_tram"]["legs"][2]["mode"] == "subway"


def test_4_cycling_wins_but_combined_still_shown(monkeypatch):
    board = stop("900120004", "S Warschauer Str. (Berlin)", 52.5058, 13.4497)
    alight = stop("900120003", "S Ostkreuz (Berlin)", 52.5030, 13.4690)
    make_world(monkeypatch, product="suburban", line="S5", near=(board, alight), ride_minutes=4, transit_minutes=25)
    result = plan(FRIEDRICHSHAIN, KREUZBERG)
    assert result["recommendation"] == "cycle"
    assert "bike_tram" in by_type(result)           # shown, but not recommended


def test_5_no_feasible_combination(monkeypatch):
    alight = stop("900100003", "S Alexanderplatz (Berlin)", 52.5215, 13.4110)
    make_world(monkeypatch, product="tram", line="-", near=(None, alight), ride_minutes=10, transit_minutes=40)
    result = plan(CHARLOTTENBURG, MITTE)
    assert "bike_tram" not in by_type(result)
    assert result["problems"]["bike_tram"]["kind"] == "none"


def test_6_api_failure(monkeypatch):
    make_world(monkeypatch, product="tram", line="M13", near=(None, None), ride_minutes=10, transit_minutes=40, fail=True)
    result = plan(LICHTENBERG, KREUZBERG)
    assert [o["type"] for o in result["options"]] == ["cycle"]
    assert result["problems"]["bike_tram"]["kind"] == "failed"
    assert result["problems"]["transit"]["kind"] == "failed"


def test_bus_never_carries_the_bike(monkeypatch):
    board = stop("900160005", "Roederplatz (Berlin)", 52.5262, 13.4856)
    alight = stop("900120004", "S Warschauer Str. (Berlin)", 52.5058, 13.4497)
    make_world(monkeypatch, product="bus", line="240", near=(board, alight), ride_minutes=15, transit_minutes=48)
    result = plan(LICHTENBERG, KREUZBERG)
    assert "bike_tram" not in by_type(result)
