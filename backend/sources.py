"""Talks to the outside services. Nothing else in the app calls the internet.

- VBB REST API (v6.vbb.transport.rest): stop/address search and public transport journeys
- BRouter (brouter.de): bicycle routes on OpenStreetMap
"""
from datetime import datetime

import httpx

VBB = "https://v6.vbb.transport.rest"
BROUTER = "https://brouter.de/brouter"
HEADERS = {"User-Agent": "BerlinHop/0.1 (student project, non-commercial; github.com/bashar-m-ai)"}

TRAM_ONLY = {
    "tram": "true", "bus": "false", "subway": "false", "suburban": "false",
    "regional": "false", "express": "false", "ferry": "false",
}

client = httpx.AsyncClient(headers=HEADERS, timeout=15)


async def search_places(query: str) -> list[dict]:
    response = await client.get(f"{VBB}/locations", params={
        "query": query, "results": 8, "addresses": "true", "poi": "true",
        "stops": "true", "fuzzy": "true", "linesOfStops": "false",
    })
    response.raise_for_status()
    return response.json()


async def journeys(origin: dict, destination: dict, departure: datetime,
                   tram_only: bool = False, bike: bool = False, results: int = 3) -> list[dict]:
    """origin/destination: {"id": stop id} or {"lat", "lon", "name"}."""
    params = {
        "departure": departure.isoformat(), "results": results,
        "polylines": "true", "stopovers": "false", "remarks": "false",
        "bike": "true" if bike else "false", "walkingSpeed": "normal",
    }
    params.update(_place_params("from", origin))
    params.update(_place_params("to", destination))
    if tram_only:
        params.update(TRAM_ONLY)
    response = await client.get(f"{VBB}/journeys", params=params)
    response.raise_for_status()
    return response.json().get("journeys", [])


async def bike_route(start: tuple[float, float], end: tuple[float, float]) -> dict:
    """start/end: (lon, lat). Returns seconds, metres and the line on the map."""
    lonlats = f"{start[0]},{start[1]}|{end[0]},{end[1]}"
    response = await client.get(BROUTER, params={
        "lonlats": lonlats, "profile": "trekking", "alternativeidx": 0, "format": "geojson",
    })
    response.raise_for_status()
    feature = response.json()["features"][0]
    props = feature["properties"]
    return {
        "seconds": int(float(props["total-time"])),
        "metres": int(float(props["track-length"])),
        "coords": [[c[0], c[1]] for c in feature["geometry"]["coordinates"]],
    }


def _place_params(prefix: str, place: dict) -> dict:
    if place.get("id"):
        return {prefix: place["id"]}
    return {
        f"{prefix}.latitude": place["lat"],
        f"{prefix}.longitude": place["lon"],
        f"{prefix}.address": place.get("name") or "Point",
    }
