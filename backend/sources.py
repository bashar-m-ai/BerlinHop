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


async def search_places(query: str) -> list[dict]:
    response = await client.get(f"{VBB}/locations", params={
        "query": query, "results": 8, "addresses": "true", "poi": "true",
        "stops": "true", "fuzzy": "true", "linesOfStops": "false",
    })
    response.raise_for_status()
    return response.json()


async def bike_stations_near(lat: float, lon: float, metres: int) -> list[dict]:
    """Tram, U-Bahn and S-Bahn stops within `metres` of a point, nearest first."""
    response = await client.get(f"{VBB}/locations/nearby", params={
        "latitude": lat, "longitude": lon, "distance": metres, "results": 40,
        "stops": "true", "poi": "false", "linesOfStops": "false",
    })
    response.raise_for_status()
    return [s for s in response.json()
            if any((s.get("products") or {}).get(p) for p in BIKE_TRANSPORT)]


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
    response = await client.get(f"{VBB}/journeys", params=params)
    response.raise_for_status()
    return response.json().get("journeys", [])


async def bike_route(start: tuple[float, float], end: tuple[float, float]) -> dict:
    """start/end: (lon, lat). Returns seconds, metres and the line on the map."""
    lonlats = f"{start[0]:.5f},{start[1]:.5f}|{end[0]:.5f},{end[1]:.5f}"
    if lonlats in _bike_cache:
        return _bike_cache[lonlats]

    last_error = "unknown"
    for attempt in range(3):
        async with _bike_lock:
            try:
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
