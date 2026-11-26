"""Talks to the outside services. Nothing else in the app calls the internet.

- VBB REST API (v6.vbb.transport.rest): stop/address search and public transport journeys
- BRouter (brouter.de): bicycle routes on OpenStreetMap
"""
import asyncio
from datetime import datetime

import httpx
import logging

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
log = logging.getLogger("berlinhop")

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
    """Address search must feel instant, even while many trips are being planned:
    ask VBB and Photon (OpenStreetMap) at the same time, outside the planning queue, and use the first good answer."""
    async def vbb():
        _counts["vbb"] += 1
        r = await client.get(f"{VBB}/locations", params={
            "query": query, "results": 12, "addresses": "true", "poi": "true",
            "stops": "true", "fuzzy": "true", "linesOfStops": "false"}, timeout=4)
        r.raise_for_status()
        return r.json()

    tasks = {asyncio.create_task(vbb()): "vbb", asyncio.create_task(photon_search(query)): "photon"}
    results = {}
    try:
        for done in asyncio.as_completed(list(tasks), timeout=6):
            try:
                found = await done
            except Exception as error:
                log.warning("search source failed: %r", error)
                continue
            if found:
                results[len(results)] = found
                break                                   # first good answer wins
    except asyncio.TimeoutError:
        pass
    finally:
        for t in tasks:
            t.cancel()
    return results.get(0, [])


async def photon_search(query: str) -> list[dict]:
    response = await client.get("https://photon.komoot.io/api/", params={
        "q": query, "limit": 10, "lat": 52.52, "lon": 13.405, "bbox": "12.95,52.30,13.85,52.72",
    }, timeout=5)
    response.raise_for_status()
    places = []
    for f in response.json().get("features", []):
        pr, (lon, lat) = f.get("properties", {}), f["geometry"]["coordinates"]
        street = " ".join(x for x in (pr.get("street") or pr.get("name"), pr.get("housenumber")) if x)
        name = pr.get("name") if pr.get("name") and not pr.get("housenumber") else street
        area = pr.get("district") or pr.get("locality") or pr.get("city")
        label = ", ".join(x for x in (name, area) if x and x != name)
        places.append({"type": "location", "name": label or name, "latitude": lat, "longitude": lon,
                       "poi": pr.get("osm_key") not in ("place", "highway", "building") and not pr.get("housenumber")})
    return places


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
                   max_transfers: int | None = None, stopovers: bool = False, tram_only: bool = False) -> list[dict]:
    """origin/destination: {"id": stop id} or {"lat", "lon", "name"}."""
    params = {
        "departure": departure.isoformat(), "results": results,
        "polylines": "true", "stopovers": "true" if stopovers else "false", "remarks": "false",
        "bike": "true" if bike else "false", "walkingSpeed": "normal",
    }
    params.update(_place_params("from", origin))
    params.update(_place_params("to", destination))
    if bike_transport_only:
        params.update(BIKE_TRANSPORT_ONLY)
    if tram_only:                      # e.g. "M13 from here to there": only trams, so VBB can't swap in a U-Bahn
        params.update(BIKE_TRANSPORT_ONLY | {"subway": "false", "suburban": "false"})
    if max_transfers is not None:
        params["transfers"] = max_transfers
    return (await _vbb_get("/journeys", params)).get("journeys", [])


async def line_routes(stop_id: str, departure: datetime, max_trips: int = 4) -> list[dict]:
    """Follow the lines themselves: which tram / U-Bahn / S-Bahn leave this stop soon, and every stop
    each one calls at afterwards. Returns [{"line", "product", "stops": [VBB stop, ...]}]."""
    from urllib.parse import quote
    data = await _vbb_get(f"/stops/{quote(str(stop_id), safe='')}/departures", {
        "when": departure.isoformat(), "duration": 30, "results": 120, "remarks": "false", "linesOfStops": "false",
        "bus": "false", "ferry": "false", "regional": "false", "express": "false",
    })
    departures = data.get("departures", []) if isinstance(data, dict) else data
    seen, picked = set(), []
    for d in departures:
        line = d.get("line") or {}
        key = (line.get("name"), d.get("direction"))
        if line.get("product") in BIKE_TRANSPORT and d.get("tripId") and key not in seen:
            seen.add(key)
            picked.append(d)
    picked.sort(key=lambda d: d["line"].get("product") != "tram")   # trams first: easiest with a bike
    picked = picked[:max_trips]

    async def trip(d):
        t = await _vbb_get(f"/trips/{quote(d['tripId'], safe='')}", {"stopovers": "true", "polyline": "false", "remarks": "false"})
        t = t.get("trip", t) if isinstance(t, dict) else t
        stops = [so.get("stop") or {} for so in t.get("stopovers") or []]
        ids = [str(x.get("id")) for x in stops]
        after = stops[ids.index(str(stop_id)) + 1:] if str(stop_id) in ids else []
        if not after:   # the boarding stop may be a different platform id: start after the nearest stop instead
            board = (d.get("stop") or {}).get("location") or {}
            if board and stops:
                def dist(x):
                    loc = x.get("location") or {}
                    return ((loc.get("latitude", 0) - board.get("latitude", 0)) ** 2 + (loc.get("longitude", 0) - board.get("longitude", 0)) ** 2)
                i = min(range(len(stops)), key=lambda k: dist(stops[k]))
                after = stops[i + 1:]
        return {"line": d["line"]["name"], "product": d["line"]["product"], "stops": after}

    found = await asyncio.gather(*[trip(d) for d in picked], return_exceptions=True)
    return [f for f in found if not isinstance(f, Exception) and f["stops"]]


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
