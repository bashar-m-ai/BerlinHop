"""Talks to the outside services. Nothing else in the app calls the internet.

- VBB REST API (v6.vbb.transport.rest): stop/address search and public transport journeys
- BRouter (brouter.de): bicycle routes on OpenStreetMap
"""
import asyncio
from datetime import datetime

import httpx

VBB = "https://v6.vbb.transport.rest"
BROUTER = "https://brouter.de/brouter"
HEADERS = {"User-Agent": "BerlinHop/0.1 (student project, non-commercial; github.com/bashar-m-ai)"}

# Transport that may carry your bike (HQ decision, 26 Nov): tram, U-Bahn, S-Bahn.
BIKE_TRANSPORT = ("tram", "subway", "suburban")
BIKE_TRANSPORT_ONLY = {
    "tram": "true", "subway": "true", "suburban": "true",
    "bus": "false", "regional": "false", "express": "false", "ferry": "false",
}

client = httpx.AsyncClient(headers=HEADERS, timeout=20)

# The free bike router rejects several requests at the same time from one server,
# so we ask it one request at a time and remember answers we already have.
_bike_lock = asyncio.Semaphore(1)
_bike_cache: dict[str, dict] = {}

# VBB allows 100 requests per minute in total, so we never send more than 4 at the same time
_vbb_lock = asyncio.Semaphore(4)
_counts = {"vbb": 0, "brouter": 0}


def reset_counts():
    _counts.update(vbb=0, brouter=0)


def counts():
    return dict(_counts)


async def _vbb_get(path, params):
    async with _vbb_lock:
        _counts["vbb"] += 1
        response = await client.get(f"{VBB}{path}", params=params)
    response.raise_for_status()
    return response.json()


async def search_places(query: str) -> list[dict]:
    return await _vbb_get("/locations", {
        "query": query, "results": 12, "addresses": "true", "poi": "true",
        "stops": "true", "fuzzy": "true", "linesOfStops": "false",
    })


async def bike_stations_near(lat: float, lon: float, metres: int) -> list[dict]:
    """Tram, U-Bahn and S-Bahn stops within `metres` of a point, nearest first.
    Asks for many stops with their lines; if VBB refuses that, retries with a lighter request."""
    attempts = [(150, "true", metres), (60, "true", min(metres, 3000)), (40, "false", min(metres, 2500))]
    last = None
    for results, lines, distance in attempts:
        try:
            found = await _vbb_get("/locations/nearby", {
                "latitude": lat, "longitude": lon, "distance": distance, "results": results,
                "stops": "true", "poi": "false", "linesOfStops": lines,
            })
            return [s for s in found if any((s.get("products") or {}).get(p) for p in BIKE_TRANSPORT)]
        except Exception as error:   # too heavy, timeout or rate limit: try a lighter request
            last = error
            await asyncio.sleep(0.5)
    raise last


def bike_lines(stop: dict) -> list[tuple[str, str]]:
    """(line name, product) for the tram / U-Bahn / S-Bahn lines that serve this stop."""
    out = []
    for line in stop.get("lines") or []:
        if line.get("product") in BIKE_TRANSPORT and line.get("name"):
            out.append((line["name"], line["product"]))
    return out


async def journeys(origin: dict, destination: dict, departure: datetime,
                   bike_transport_only: bool = False, bike: bool = False, results: int = 3,
                   max_transfers: int | None = None) -> list[dict]:
    """origin/destination: {"id": stop id} or {"lat", "lon", "name"}."""
    params = {
        "departure": departure.isoformat(), "results": results,
        "polylines": "true", "stopovers": "false", "remarks": "false",
        "bike": "true" if bike else "false", "walkingSpeed": "normal",
    }
    params.update(_place_params("from", origin))
    params.update(_place_params("to", destination))
    if bike_transport_only:
        params.update(BIKE_TRANSPORT_ONLY)
    if max_transfers is not None:
        params["transfers"] = max_transfers
    return (await _vbb_get("/journeys", params)).get("journeys", [])


async def bike_route(start: tuple[float, float], end: tuple[float, float]) -> dict:
    """start/end: (lon, lat). Returns seconds, metres and the line on the map."""
    lonlats = f"{start[0]:.5f},{start[1]:.5f}|{end[0]:.5f},{end[1]:.5f}"
    if lonlats in _bike_cache:
        return _bike_cache[lonlats]

    last_error = "unknown"
    for attempt in range(3):
        async with _bike_lock:
            try:
                _counts["brouter"] += 1
                response = await client.get(BROUTER, params={
                    "lonlats": lonlats, "profile": "trekking", "alternativeidx": 0, "format": "geojson",
                })
                if response.status_code == 200 and response.text.lstrip().startswith("{"):
                    feature = response.json()["features"][0]
                    props = feature["properties"]
                    ride = {
                        "seconds": int(float(props["total-time"])),
                        "metres": int(float(props["track-length"])),
                        "coords": [[c[0], c[1]] for c in feature["geometry"]["coordinates"]],
                    }
                    _bike_cache[lonlats] = ride
                    return ride
                last_error = f"bike router answered {response.status_code}: {response.text[:120]}"
            except httpx.HTTPError as error:
                last_error = f"bike router unreachable: {type(error).__name__}"
        await asyncio.sleep(0.8 * (attempt + 1))
    raise RuntimeError(last_error)


def _place_params(prefix: str, place: dict) -> dict:
    if place.get("id"):
        return {prefix: place["id"]}
    return {
        f"{prefix}.latitude": place["lat"],
        f"{prefix}.longitude": place["lon"],
        f"{prefix}.address": place.get("name") or "Point",
    }
