"""Builds the three journeys for one trip, all from the same departure time:

1. cycle     - your bike all the way (BRouter)
2. transit   - public transport, walking to and from stops (VBB)
3. bike_tram - your bike to a tram stop, bike on board a bike-friendly tram, bike to the end
"""
import asyncio
import math
from datetime import datetime, timedelta

from . import sources
from .shortcut_finder import option_for, recommend

BOARDING_BUFFER = timedelta(minutes=2)  # time to get the bike to the platform


async def plan_trip(origin: dict, destination: dict, departure: datetime) -> dict:
    """origin/destination: {"lat", "lon", "name"}."""
    cycle_task = _cycle(origin, destination, departure)
    transit_task = _transit(origin, destination, departure)
    combined_task = _bike_tram(origin, destination, departure)
    results = await asyncio.gather(cycle_task, transit_task, combined_task, return_exceptions=True)

    cycle, transit, combined = [r if isinstance(r, dict) else None for r in results]
    problems = [type(r).__name__ for r in results if isinstance(r, Exception)]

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
    found = await sources.journeys(origin, destination, departure, results=3)
    found = [j for j in found if _public_legs(j)]
    if not found:
        return None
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
    # Step 1: let VBB find which tram stops make sense for this trip (bike-friendly trams only)
    found = await sources.journeys(origin, destination, departure, tram_only=True, bike=True, results=2)
    pairs = []
    for journey in found:
        public = _public_legs(journey)
        if not public:
            continue
        pair = (_stop(public[0]["origin"]), _stop(public[-1]["destination"]))
        if pair[0]["id"] != pair[1]["id"] and pair not in pairs:
            pairs.append(pair)
    if not pairs:
        return None

    # Step 2: for each pair, cycle to the stop, catch the next bike-friendly tram, cycle on
    candidates = await asyncio.gather(
        *[_bike_tram_via(origin, destination, departure, board, alight) for board, alight in pairs[:2]],
        return_exceptions=True,
    )
    candidates = [c for c in candidates if isinstance(c, dict)]
    return min(candidates, key=lambda c: c["minutes"]) if candidates else None


async def _bike_tram_via(origin, destination, departure, board, alight):
    to_stop, from_stop = await asyncio.gather(
        sources.bike_route(_lonlat(origin), _lonlat(board)),
        sources.bike_route(_lonlat(alight), _lonlat(destination)),
    )
    at_stop = departure + timedelta(seconds=to_stop["seconds"])
    found = await sources.journeys({"id": board["id"]}, {"id": alight["id"]}, at_stop + BOARDING_BUFFER,
                                   tram_only=True, bike=True, results=1)
    found = [j for j in found if _public_legs(j)]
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
    legs += [l for l in tram_legs if l["mode"] != "walk" or l["minutes"] > 0]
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
