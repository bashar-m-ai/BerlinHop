"""Builds every journey for one trip, all from the same departure time:

1. cycle      - your bike all the way (BRouter)
2. transit    - public transport without a bike (VBB), for comparison
3. combined   - your bike + tram / U-Bahn / S-Bahn + your bike: up to three distinct alternatives
                (fastest, less cycling, more active), found by combos.py
"""
import asyncio
import logging
import math
from datetime import datetime, timedelta

from . import combos, sources
from .combos import NoOption
from .shortcut_finder import recommend

log = logging.getLogger("berlinhop")


async def plan_trip(origin: dict, destination: dict, departure: datetime, debug: bool = False) -> dict:
    results = await asyncio.gather(
        _cycle(origin, destination, departure),
        _transit(origin, destination, departure),
        combos.search(origin, destination, departure, HELPERS),
        return_exceptions=True,
    )
    cycle, transit, combined = results
    problems = {}
    for name, r in zip(("cycle", "transit", "combined"), results):
        if isinstance(r, NoOption):
            problems[name] = {"kind": "none", "message": str(r)}
        elif isinstance(r, Exception):
            problems[name] = {"kind": "failed", "message": str(r) or type(r).__name__}
            log.warning("%s failed: %r", name, r)
    cycle = cycle if isinstance(cycle, dict) else None
    transit = transit if isinstance(transit, dict) else None
    alternatives, report = combined if isinstance(combined, tuple) else ([], getattr(combined, "report", None))

    for i, option in enumerate(alternatives, start=1):
        option["id"] = f"combo-{i}"
    options = alternatives + [o for o in (cycle, transit) if o]
    if not options:
        raise RuntimeError("No journey could be calculated")

    answer, recommended_id = recommend(cycle, transit, [o for o in alternatives if o.get("label") != "extra"])
    result = {
        "demo": False, "departure": departure.isoformat(),
        "from": origin, "to": destination,
        "recommendation": answer, "recommended": recommended_id,
        "options": options, "problems": problems,
    }
    if debug:
        result["search"] = report
    return result


# ---------- 1. cycling all the way ----------

async def _cycle(origin, destination, departure):
    ride = await sources.bike_route(_lonlat(origin), _lonlat(destination))
    minutes = _minutes(ride["seconds"])
    return {
        "id": "cycle", "type": "cycle", "label": "bike_only", "title": "Cycle all the way",
        "minutes": minutes, "cycling_minutes": minutes, "cycling_metres": ride["metres"],
        "wait_minutes": 0, "transfers": 0,
        "departure": departure.isoformat(),
        "arrival": (departure + timedelta(seconds=ride["seconds"])).isoformat(),
        "live": False, "experimental": False,
        "legs": [_bike_leg(origin["name"], destination["name"], ride, departure)],
    }


# ---------- 2. public transport (no bike) ----------

async def _transit(origin, destination, departure):
    found = await sources.journeys(origin, destination, departure, results=3)
    found = [j for j in found if _public_legs(j)]
    if not found:
        raise NoOption("No public transport journey found")
    best = min(found, key=lambda j: _time(j["legs"][-1]["arrival"]))
    arrival = _time(best["legs"][-1]["arrival"])
    legs, wait, transfers = _with_steps(best["legs"], departure, bike=False)
    lines = " + ".join(dict.fromkeys(l["line"] for l in legs if l["mode"] not in ("walk", "wait", "change") and l["line"]))
    return {
        "id": "transit", "type": "transit", "label": "transit_only", "title": f"Public transport · {lines}",
        "minutes": _minutes((arrival - departure).total_seconds()), "cycling_minutes": 0, "cycling_metres": 0,
        "wait_minutes": wait, "transfers": transfers,
        "departure": departure.isoformat(), "arrival": arrival.isoformat(),
        "live": any(l["live"] for l in legs), "experimental": False,
        "legs": legs,
    }


# ---------- 3. one combined journey for a given (board, exit) station pair ----------

async def build_combined(origin, destination, departure, board, exit_, prefer_line=None):
    to_station = await sources.bike_route(_lonlat(origin), _lonlat(board))
    from_station = await sources.bike_route(_lonlat(exit_), _lonlat(destination))
    at_station = departure + timedelta(seconds=to_station["seconds"])
    found = await sources.journeys({"id": board["id"]}, {"id": exit_["id"]}, at_station + combos.BOARDING_BUFFER,
                                   bike_transport_only=True, bike=True, results=3 if prefer_line else 1,
                                   max_transfers=combos.MAX_TRANSFERS, stopovers=True)
    found = [j for j in found if _public_legs(j) and combos._bike_ok(_public_legs(j))[0]]
    if not found:
        return None
    if prefer_line:   # the direct ride on the line we were looking for, if VBB offers it
        direct = [j for j in found if [l["line"]["name"] for l in _public_legs(j)] == [prefer_line]]
        if direct:
            found = direct

    ride_legs, wait, transfers = _with_steps(found[0]["legs"], at_station, bike=True)
    ride_end = _time(found[0]["legs"][-1]["arrival"])
    end = ride_end + timedelta(seconds=from_station["seconds"])
    lines = [l["line"] for l in ride_legs if l["mode"] not in ("push", "wait", "change") and l["line"]]
    cycling = _minutes(to_station["seconds"]) + _minutes(from_station["seconds"])

    legs = [_bike_leg(origin["name"], board["name"], to_station, departure)]
    legs += ride_legs
    legs.append(_bike_leg(exit_["name"], destination["name"], from_station, ride_end))
    return {
        "type": "bike_tram", "title": "Your bike + " + " + ".join(dict.fromkeys(lines)),
        "minutes": _minutes((end - departure).total_seconds()),
        "cycling_minutes": cycling, "cycling_metres": to_station["metres"] + from_station["metres"],
        "wait_minutes": wait, "transfers": transfers,
        "departure": departure.isoformat(), "arrival": end.isoformat(),
        "live": any(l["live"] for l in ride_legs), "experimental": True,
        "board": board, "exit": exit_, "legs": legs,
        "bike_ticket": bike_ticket(_public_legs(found[0])),
    }


# ---------- Which bike ticket? (VBB rules, 2026 prices) ----------
# Kurzstrecke: up to 3 stations by U-/S-Bahn (changes allowed) or up to 6 tram stops (no change).
BIKE_TICKETS = {
    "short": {"name": "Bike short-trip ticket (Kurzstrecke Fahrrad)", "price": "1.90"},
    "single": {"name": "Bike single ticket Berlin AB (2 hours)", "price": "2.70"},
}


def bike_ticket(rides):
    def stops(leg):
        stopovers = leg.get("stopovers") or []
        return len(stopovers) - 1 if len(stopovers) >= 2 else None

    counts = [stops(l) for l in rides]
    products = [(l.get("line") or {}).get("product") for l in rides]
    short = False
    if None not in counts:
        if all(p in ("subway", "suburban") for p in products) and sum(counts) <= 3:
            short = True
        elif products == ["tram"] and counts[0] <= 6:
            short = True
    kind = "short" if short else "single"
    return {"kind": kind, "stops": sum(c for c in counts if c) if None not in counts else None, **BIKE_TICKETS[kind]}


def _with_steps(vbb_legs, ready_at, bike):
    """Turn VBB legs into clear steps: an explicit wait before the first ride, an explicit change
    (with its waiting time) between rides. With a bike you push it, you never walk without it."""
    steps, total_wait, rides = [], 0, 0
    clock = ready_at
    previous_ride = None
    for leg in vbb_legs:
        if not leg.get("line"):
            step = _vbb_leg(leg, bike_on_board=False)
            if step["minutes"] == 0:
                continue
            if bike:
                step["mode"] = "push"
            steps.append(step)
            clock = _time(leg["arrival"])
            continue
        start = _time(leg["departure"])
        wait = max(0, _minutes((start - clock).total_seconds()))
        name = leg["line"]["name"]
        stop_name = _name(leg["origin"])
        if previous_ride is None:
            steps.append(_step("wait", name, stop_name, wait, clock, start))
        else:
            steps.append(_step("change", name, stop_name, wait, clock, start, from_line=previous_ride))
        total_wait += wait
        steps.append(_vbb_leg(leg, bike_on_board=bike))
        clock = _time(leg["arrival"])
        previous_ride = name
        rides += 1
    return steps, total_wait, max(0, rides - 1)


def _step(mode, line, stop_name, minutes, start, end, from_line=None):
    return {"mode": mode, "line": line, "from_line": from_line, "from": stop_name, "to": stop_name,
            "minutes": minutes, "departure": start.isoformat(), "arrival": end.isoformat(),
            "live": False, "delay_min": None, "bike_on_board": False, "coords": []}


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


HELPERS = {"stop": _stop, "time": _time, "build": build_combined}
