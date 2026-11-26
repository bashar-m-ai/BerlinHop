"""Builds the three journeys for one trip, all from the same departure time:

1. cycle     - your bike all the way (BRouter)
2. transit   - public transport, walking to and from stops (VBB)
3. bike_tram - your bike to a station, bike on board (tram, U-Bahn or S-Bahn), bike to the end
"""
import asyncio
import logging
import math
from datetime import datetime, timedelta

from . import sources
from .shortcut_finder import option_for, recommend

BOARDING_BUFFER = timedelta(minutes=2)  # time to get the bike to the platform
# Settings we expect to tune after the exhibition (HQ: keep them configurable)
BIKE_REACH = 3000          # metres: how far we will cycle to reach a station
MAX_BOARDING_STOPS = 4     # how many nearby stations we check properly
MAX_COMBINATIONS = 3       # how many full bike + transit journeys we build
MAX_TRANSFERS = 1          # direct rides first; at most one change
BIKE_PRODUCTS = {"tram", "subway", "suburban"}
log = logging.getLogger("berlinhop")


class NoOption(Exception):
    """A journey type that does not exist for this trip. Not an error: an honest answer."""


async def plan_trip(origin: dict, destination: dict, departure: datetime) -> dict:
    """origin/destination: {"lat", "lon", "name"}."""
    results = await asyncio.gather(
        _cycle(origin, destination, departure),
        _transit(origin, destination, departure),
        _bike_tram(origin, destination, departure),
        return_exceptions=True,
    )
    cycle, transit, combined = [r if isinstance(r, dict) else None for r in results]
    problems = {}
    for name, r in zip(("cycle", "transit", "bike_tram"), results):
        if isinstance(r, NoOption):
            problems[name] = {"kind": "none", "message": str(r)}
        elif isinstance(r, Exception):
            problems[name] = {"kind": "failed", "message": str(r) or type(r).__name__}
            log.warning("%s failed: %r", name, r)

    options = [o for o in (combined, cycle, transit) if o]
    if not options:
        raise RuntimeError("No journey could be calculated")

    answer = recommend(cycle, transit, combined)
    return {
        "demo": False,
        "departure": departure.isoformat(),
        "from": origin, "to": destination,
        "recommendation": answer,
        "recommended": option_for(answer) if any(o["type"] == option_for(answer) for o in options)
        else options[0]["type"],
        "options": options,
        "problems": problems,
    }


# ---------- 1. cycling all the way ----------

async def _cycle(origin, destination, departure):
    ride = await sources.bike_route(_lonlat(origin), _lonlat(destination))
    minutes = _minutes(ride["seconds"])
    arrival = departure + timedelta(seconds=ride["seconds"])
    return {
        "type": "cycle", "title": "Cycle all the way",
        "minutes": minutes, "cycling_minutes": minutes,
        "departure": departure.isoformat(), "arrival": arrival.isoformat(),
        "live": False, "experimental": False,
        "legs": [_bike_leg(origin["name"], destination["name"], ride, departure)],
    }


# ---------- 2. public transport ----------

async def _transit(origin, destination, departure):
    found = await sources.journeys(origin, destination, departure, results=3)  # normal trip, no bike
    found = [j for j in found if _public_legs(j)]
    if not found:
        raise NoOption("No public transport journey found")
    best = min(found, key=lambda j: _time(j["legs"][-1]["arrival"]))
    arrival = _time(best["legs"][-1]["arrival"])
    legs = [_vbb_leg(leg) for leg in best["legs"]]
    first_line = next((l["line"] for l in legs if l["line"]), "")
    return {
        "type": "transit", "title": f"Public transport · {first_line}".strip(" ·"),
        "minutes": _minutes((arrival - departure).total_seconds()), "cycling_minutes": 0,
        "departure": departure.isoformat(), "arrival": arrival.isoformat(),
        "live": any(l["live"] for l in legs), "experimental": False,
        "legs": legs,
    }


# ---------- 3. own bike + tram ----------

async def _bike_tram(origin, destination, departure):
    """Berlin Hop's own idea: with a bike you can reach stations that are too far to walk to.

    Step 1: find tram, U-Bahn and S-Bahn stations within cycling distance of the start
            (our search, not VBB's walking choice)
    Step 2: for each, ask VBB which connection (bikes allowed, max one change) goes towards
            the destination and where to get off
    Step 3: cycle to the station, wait, ride with the bike, cycle to the destination; keep the best
    """
    pairs = []

    # Step 1a: stops within cycling distance of the start, spread out (not all on one street corner)
    nearby = await sources.bike_stations_near(origin["lat"], origin["lon"], BIKE_REACH)
    boarding = []
    for stop in nearby:
        candidate = _stop(stop)
        if all(_far_apart(candidate, b) for b in boarding):
            boarding.append(candidate)
        if len(boarding) == MAX_BOARDING_STOPS:
            break

    # Step 2: from each boarding stop, which tram (bikes allowed) goes towards the destination?
    for board in boarding:
        try:
            found = await sources.journeys({"id": board["id"]}, destination, departure,
                                           bike_transport_only=True, bike=True, results=1,
                                           max_transfers=MAX_TRANSFERS)
        except Exception:
            continue
        for journey in found:
            public = _public_legs(journey)
            if public and _bike_ok(public):
                alight = _stop(public[-1]["destination"])
                if alight["id"] != board["id"] and (board, alight) not in pairs:
                    pairs.append((board, alight))

    # Step 1b: also keep VBB's own walking-based suggestion as one more candidate
    try:
        found = await sources.journeys(origin, destination, departure, bike_transport_only=True,
                                       bike=True, results=1, max_transfers=MAX_TRANSFERS)
        for journey in found:
            public = _public_legs(journey)
            if public and _bike_ok(public):
                pair = (_stop(public[0]["origin"]), _stop(public[-1]["destination"]))
                if pair[0]["id"] != pair[1]["id"] and pair not in pairs:
                    pairs.append(pair)
    except Exception:
        pass

    if not pairs:
        raise NoOption(f"No tram, U-Bahn or S-Bahn that takes bikes runs within {BIKE_REACH // 1000} km of the start")

    # Step 3: build each full journey with real cycling legs and the next real tram
    candidates, errors = [], []
    for board, alight in pairs[:MAX_COMBINATIONS]:
        try:
            option = await _bike_tram_via(origin, destination, departure, board, alight)
            if option:
                candidates.append(option)
        except Exception as error:
            errors.append(str(error) or type(error).__name__)
    if not candidates:
        if errors:
            raise RuntimeError(errors[0])
        raise NoOption("No connection that takes bikes fits this trip right now")
    return min(candidates, key=lambda c: (c["minutes"], c["cycling_minutes"]))


def _far_apart(a, b, metres=250):
    dlat = (a["lat"] - b["lat"]) * 111_000
    dlon = (a["lon"] - b["lon"]) * 68_000  # at Berlin's latitude
    return (dlat * dlat + dlon * dlon) ** 0.5 > metres


async def _bike_tram_via(origin, destination, departure, board, alight):
    to_stop = await sources.bike_route(_lonlat(origin), _lonlat(board))
    from_stop = await sources.bike_route(_lonlat(alight), _lonlat(destination))
    at_stop = departure + timedelta(seconds=to_stop["seconds"])
    found = await sources.journeys({"id": board["id"]}, {"id": alight["id"]}, at_stop + BOARDING_BUFFER,
                                   bike_transport_only=True, bike=True, results=1,
                                   max_transfers=MAX_TRANSFERS)
    found = [j for j in found if _public_legs(j) and _bike_ok(_public_legs(j))]
    if not found:
        return None
    tram_legs = [_vbb_leg(leg, bike_on_board=True) for leg in found[0]["legs"]]
    public = _public_legs(found[0])
    tram_departure = _time(public[0]["departure"])
    tram_arrival = _time(found[0]["legs"][-1]["arrival"])
    end = tram_arrival + timedelta(seconds=from_stop["seconds"])

    wait = max(0, _minutes((tram_departure - at_stop).total_seconds()))
    lines = " + ".join(dict.fromkeys(l["line"] for l in tram_legs if l["line"]))
    cycling = _minutes(to_stop["seconds"]) + _minutes(from_stop["seconds"])
    legs = [_bike_leg(origin["name"], board["name"], to_stop, departure)]
    legs.append({"mode": "wait", "line": public[0]["line"]["name"], "from": board["name"], "to": board["name"],
                 "minutes": wait, "departure": at_stop.isoformat(), "arrival": tram_departure.isoformat(),
                 "live": False, "delay_min": None, "bike_on_board": False, "coords": []})
    for leg in tram_legs:
        if leg["mode"] == "walk":          # changing platform: you push your bike, you never walk without it
            if leg["minutes"] == 0:
                continue
            leg["mode"] = "push"
        legs.append(leg)
    legs.append(_bike_leg(alight["name"], destination["name"], from_stop, tram_arrival))

    return {
        "type": "bike_tram", "title": f"Your bike + {lines}",
        "minutes": _minutes((end - departure).total_seconds()), "cycling_minutes": cycling,
        "departure": departure.isoformat(), "arrival": end.isoformat(),
        "live": any(l["live"] for l in tram_legs), "experimental": True,
        "board": board, "alight": alight,
        "legs": legs,
    }


# ---------- helpers ----------

def _bike_ok(public_legs):
    """Every ride must be on transport that carries bikes, and at most one change."""
    return len(public_legs) <= MAX_TRANSFERS + 1 and all(
        (leg.get("line") or {}).get("product") in BIKE_PRODUCTS for leg in public_legs)


def _public_legs(journey):
    return [leg for leg in journey.get("legs", []) if leg.get("line")]


def _vbb_leg(leg, bike_on_board=False):
    start, end = _time(leg["departure"]), _time(leg["arrival"])
    line = leg.get("line")
    delay = leg.get("departureDelay")
    coords = _polyline(leg.get("polyline"))
    if not coords:
        coords = [list(_lonlat(_stop(leg["origin"]))), list(_lonlat(_stop(leg["destination"])))]
    return {
        "mode": line.get("product", "train") if line else "walk",
        "line": line.get("name") if line else None,
        "from": _name(leg["origin"]), "to": _name(leg["destination"]),
        "direction": leg.get("direction"),
        "minutes": _minutes((end - start).total_seconds()),
        "departure": start.isoformat(), "arrival": end.isoformat(),
        "live": bool(line) and delay is not None,
        "delay_min": round(delay / 60) if delay else 0 if delay == 0 else None,
        "bike_on_board": bike_on_board and bool(line),
        "coords": coords,
    }


def _bike_leg(start_name, end_name, ride, start_time):
    return {
        "mode": "bike", "line": None, "from": start_name, "to": end_name,
        "minutes": _minutes(ride["seconds"]), "metres": ride["metres"],
        "departure": start_time.isoformat(),
        "arrival": (start_time + timedelta(seconds=ride["seconds"])).isoformat(),
        "live": False, "delay_min": None, "bike_on_board": False, "coords": ride["coords"],
    }


def _stop(place):
    loc = place.get("location") or place
    return {"id": place.get("id"), "name": _name(place), "lat": loc.get("latitude"), "lon": loc.get("longitude")}


def _name(place):
    name = place.get("name") or place.get("address") or "Point"
    return name.replace(" (Berlin)", "")


def _polyline(polyline):
    if not polyline:
        return []
    return [f["geometry"]["coordinates"][:2] for f in polyline.get("features", [])]


def _lonlat(place):
    return (place["lon"], place["lat"])


def _time(value):
    return datetime.fromisoformat(value)


def _minutes(seconds):
    return max(1, math.ceil(seconds / 60)) if seconds > 0 else 0
