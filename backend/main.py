import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import uvicorn
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import sources
from .demo import DEMO_PLAN
from .planner import plan_trip

WEB_FOLDER = Path(__file__).parent.parent / "web"
BERLIN = ZoneInfo("Europe/Berlin")
logging.basicConfig(level=logging.INFO)

# Each deploy gets its own version (Railway gives us the Git commit), so phones never keep old files
VERSION = (os.environ.get("RAILWAY_GIT_COMMIT_SHA") or str(int(time.time())))[:7]

app = FastAPI(title="Berlin Hop")


@app.middleware("http")
async def no_stale_files(request: Request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB_FOLDER / "index.html").read_text(encoding="utf-8").replace("{{VERSION}}", VERSION)
_cache: dict[str, tuple[float, object]] = {}


def _cached(key: str, seconds: int):
    hit = _cache.get(key)
    return hit[1] if hit and time.time() - hit[0] < seconds else None


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/search")
async def search(q: str = Query(min_length=2, max_length=80)):
    key = f"search:{q.lower().strip()}"
    if (hit := _cached(key, 3600)) is not None:
        return hit
    try:
        found = await sources.search_places(q)
    except Exception:
        return JSONResponse({"error": "Search is not available right now"}, status_code=502)
    places = []
    words = [w for w in _plain(q).split() if len(w) >= 3]
    for item in found:
        lat = item.get("latitude") or (item.get("location") or {}).get("latitude")
        lon = item.get("longitude") or (item.get("location") or {}).get("longitude")
        if lat is None or lon is None or not (52.30 <= lat <= 52.72 and 12.95 <= lon <= 13.85):
            continue                                   # only Berlin and its edge
        name = (item.get("name") or item.get("address") or "").replace(" (Berlin)", "")
        plain_name = _plain(name)
        if words and not _similar(words, plain_name):
            continue                                   # drop fuzzy matches that share nothing with the search
        if any(_plain(x["name"]) == plain_name for x in places):
            continue                                   # same place from both sources
        kind = "stop" if item.get("type") in ("stop", "station") else "poi" if item.get("poi") else "address"
        places.append({"name": name, "lat": lat, "lon": lon, "kind": kind})
        if len(places) == 8:
            break
    if places:                                         # never remember an empty answer (it may be a hiccup)
        _cache[key] = (time.time(), places)
    return places


def _similar(words, name):
    """Typo-friendly: 'grafestr', 'alfred jung', 'mollendorf' still match."""
    from difflib import SequenceMatcher
    parts = name.split()
    for w in words:
        for part in parts:
            if w[:3] == part[:3] or SequenceMatcher(None, w, part[:len(w) + 2]).ratio() >= 0.72:
                return True
    return False


def _plain(text):
    text = text.lower()
    for a, b in (("ß", "ss"), ("ä", "a"), ("ö", "o"), ("ü", "u"), ("é", "e"), ("-", " "), (".", " "), (",", " ")):
        text = text.replace(a, b)
    return text


@app.get("/api/plan")
async def plan(
    from_lat: float, from_lon: float, from_name: str,
    to_lat: float, to_lon: float, to_name: str,
    debug: bool = False,
    at: str | None = Query(default=None, pattern=r"^\d{1,2}:\d{2}$"),
):
    departure = datetime.now(BERLIN).replace(second=0, microsecond=0)
    if at:   # "HH:MM" today; if that time has passed, tomorrow
        hour, minute = (int(x) for x in at.split(":"))
        chosen = departure.replace(hour=hour % 24, minute=minute % 60)
        if chosen < departure - timedelta(minutes=1):
            chosen += timedelta(days=1)
        departure = chosen
    key = f"plan:{from_lat:.4f},{from_lon:.4f}:{to_lat:.4f},{to_lon:.4f}:{departure:%H%M}:{debug}"
    if (hit := _cached(key, 600)) is not None:      # 10 min: same trip twice at the event = instant
        return hit
    origin = {"lat": from_lat, "lon": from_lon, "name": from_name}
    destination = {"lat": to_lat, "lon": to_lon, "name": to_name}
    started = time.time()
    try:
        sources.reset_counts()
        result = await plan_trip(origin, destination, departure, debug=debug)
        result["requests"] = sources.counts()
        result["seconds"] = round(time.time() - started, 1)
    except Exception as error:
        logging.getLogger("berlinhop").warning("plan failed: %r", error)
        return JSONResponse({"error": "No route could be calculated right now"}, status_code=502)
    _cache[key] = (time.time(), result)
    return result


@app.get("/api/demo")
def demo():
    return DEMO_PLAN


app.mount("/", StaticFiles(directory=WEB_FOLDER, html=True), name="web")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("backend.main:app", host="0.0.0.0", port=port)
