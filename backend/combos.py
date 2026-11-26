"""Berlin Hop's combination search: your own bike + tram / U-Bahn / S-Bahn.

The idea that doesn't exist elsewhere: with a bike you can reach stations that are too far to walk,
at BOTH ends of the trip. Cycling farther can reach a faster line, avoid a change or skip a long wait.

The search is bounded so it stays fast and polite to the free services:

  Phase 1  find candidate stations near the start and near the destination
           (nearest ones + farther "fast line" stations, within a cycling time budget)
  Phase 1b SAME LINE AT BOTH ENDS: every tram / U-Bahn / S-Bahn line that stops within cycling
           reach of the start AND of the destination gives a direct ride, no change. With a bike you
           can cycle a bit farther to reach that line. This finds trips VBB never suggests, because
           VBB plans as if you were walking.
  Phase 2  ask VBB for real connections from each start station, and to each end station
  Phase 3  estimate every (board, exit) pair, keep a small, varied shortlist
  Phase 4  build the shortlist for real: real cycling routes + the real next departure
  Phase 5  pick distinct alternatives: fastest, less cycling, more active
           (only when they genuinely exist; never invented to fill a slot)
"""
import asyncio
import math
from datetime import timedelta

from . import sources

# ---------- Settings (HQ: keep configurable; tune with real evidence) ----------
BIKE_SPEED_KMH = 16          # used only for estimates and search radius; real times come from BRouter
DETOUR = 1.3                 # streets are longer than a straight line
NORMAL_BUDGET_MIN = 12       # cycling at each end for a normal combined trip   (~3.3 km by road)
ACTIVE_BUDGET_MIN = 20       # cycling at each end allowed for the "more active" search (~5.3 km by road)
LONG_TRIP_BUDGET_MIN = 25    # bigger circles for long trips (cycling all the way > 40 min) ...
LONG_TRIP_MIN = 40
SPARSE_STATIONS = 3          # ... and for an end with fewer than 3 bike-friendly stations nearby
MAX_START_STATIONS = 3       # stations VBB is asked about near the start
MAX_END_STATIONS = 3         # stations VBB is asked about near the destination
MAX_SAME_LINE = 4            # direct "same line at both ends" candidates kept
MAX_BUILT = 8                # full journeys built with real cycling routes
MAX_TRANSFERS = 1            # at most one change
BOARDING_BUFFER = timedelta(minutes=2)   # get the bike onto the platform
TRANSFER_PENALTY_MIN = 3     # estimate only: a change with a bike costs time and effort
EXPECTED_WAIT_MIN = 4        # estimate only
BIKE_PRODUCTS = {"tram", "subway", "suburban"}
FAST_PRODUCTS = {"subway", "suburban"}
RIDE_SPEED_KMH = {"tram": 18, "subway": 30, "suburban": 35}   # estimates only

# Alternative rules (Phase 5): aim for TWO different smart shortcuts, one with more cycling and one with
# less, whenever the real data has them. Never invent one to fill the slot.
LESS_CYCLING_MIN_SAVING = 2  # "less cycling": at least 2 min less cycling than the fastest ...
LESS_CYCLING_MAX_LATER = 15  # ... and at most 15 min later
ACTIVE_MIN_EXTRA = 3         # "more active": at least 3 min more cycling than the fastest ...
ACTIVE_MAX_LATER = 10
MAX_TRAM_LINES = 3          # show up to 3 different tram lines
TRAM_MAX_LATER = 30         # the tram option is always shown, unless it is absurd (30+ min slower)
SHOW_ALL_OPTIONS = True    # testing: show every real option, not just the best 2-3
SHOW_ALL_MAX_LATER = 25    # ...but nothing more than 25 min slower than the fastest
RELAXED_MAX_LATER = 25      # "most relaxed": fewest changes + longest calm ride, up to 25 min after the fastest
RELAXED_MIN_EXTRA_RIDE = 5  # ...and sits on board at least 5 min longer than the fastest        # ... and at most 10 min later


class NoOption(Exception):
    """No combined journey exists for this trip. Not an error: an honest answer."""


def budget_radius_m(minutes):
    return int(minutes / 60 * BIKE_SPEED_KMH * 1000 / DETOUR)


async def search(origin, destination, departure, helpers):
    """Returns (alternatives, report). helpers: functions shared with the planner (legs, names...)."""
    report = {"start_stations": [], "end_stations": [], "candidates": [], "settings": {
        "normal_budget_min": NORMAL_BUDGET_MIN, "active_budget_min": ACTIVE_BUDGET_MIN,
        "normal_radius_m": budget_radius_m(NORMAL_BUDGET_MIN), "active_radius_m": budget_radius_m(ACTIVE_BUDGET_MIN),
        "max_start": MAX_START_STATIONS, "max_end": MAX_END_STATIONS, "max_built": MAX_BUILT,
        "max_transfers": MAX_TRANSFERS}}
    stop = helpers["stop"]

    # ---------- Phase 1: candidate stations at both ends ----------
    reach_min = LONG_TRIP_BUDGET_MIN if _est_bike_min(origin, destination) > LONG_TRIP_MIN else ACTIVE_BUDGET_MIN
    radius = budget_radius_m(reach_min)
    report["reach_min"] = reach_min
    near_start, near_end = await asyncio.gather(
        sources.bike_stations_near(origin["lat"], origin["lon"], radius),
        sources.bike_stations_near(destination["lat"], destination["lon"], radius),
        return_exceptions=True,
    )

    async def widen(near, point):
        """Few stations in the circle (outer districts)? Draw a bigger circle once."""
        if isinstance(near, Exception) or sum(_metres(point, _xy(s)) <= budget_radius_m(NORMAL_BUDGET_MIN) for s in near) >= SPARSE_STATIONS:
            return near
        try:
            return await sources.bike_stations_near(point["lat"], point["lon"], budget_radius_m(LONG_TRIP_BUDGET_MIN))
        except Exception:
            return near

    near_start, near_end = await asyncio.gather(widen(near_start, origin), widen(near_end, destination))
    if isinstance(near_start, Exception) and isinstance(near_end, Exception):
        raise near_start
    near_start = [] if isinstance(near_start, Exception) else near_start
    near_end = [] if isinstance(near_end, Exception) else near_end
    start_pool = [stop(s) | {"products": s.get("products") or {}, "lines": sources.bike_lines(s)} for s in near_start]
    end_pool = [stop(s) | {"products": s.get("products") or {}, "lines": sources.bike_lines(s)} for s in near_end]
    starts = _pick_stations(start_pool, origin, MAX_START_STATIONS)
    ends = _pick_stations(end_pool, destination, MAX_END_STATIONS)
    report["start_stations"] = [_station_info(s, origin) for s in starts]
    report["end_stations"] = [_station_info(s, destination) for s in ends]

    # ---------- Phase 2: real connections from each start station / to each end station ----------
    async def from_start(s):
        return await sources.journeys({"id": s["id"]}, destination, departure, bike_transport_only=True,
                                      bike=True, results=2, max_transfers=MAX_TRANSFERS)

    async def to_end(e):
        return await sources.journeys(origin, {"id": e["id"]}, departure, bike_transport_only=True,
                                      bike=True, results=2, max_transfers=MAX_TRANSFERS)

    traced_task = asyncio.create_task(_line_trace_pairs(start_pool, origin, destination, departure, stop, reach_min))
    async def tram_way():   # ask VBB once more, trams only: the easiest way to take a bike
        return await sources.journeys(origin, destination, departure, bike_transport_only=True, bike=True,
                                      results=3, max_transfers=MAX_TRANSFERS, tram_only=True)

    found = await asyncio.gather(*[from_start(s) for s in starts], *[to_end(e) for e in ends], tram_way(),
                                 return_exceptions=True)
    failures = [f for f in found if isinstance(f, Exception)]
    try:
        traced = await traced_task
    except Exception as error:      # following lines is a bonus: never let it break the search
        traced = []
        report["line_trace_error"] = repr(error)

    pairs = {}
    for journeys in found:
        if isinstance(journeys, Exception):
            continue
        for journey in journeys:
            public = [leg for leg in journey.get("legs", []) if leg.get("line")]
            if not public:
                continue
            board, exit_ = stop(public[0]["origin"]), stop(public[-1]["destination"])
            key = (board["id"], exit_["id"])
            if board["id"] == exit_["id"] or key in pairs:
                continue
            ok, why = _bike_ok(public)
            ride = (helpers["time"](public[-1]["arrival"]) - helpers["time"](public[0]["departure"])).total_seconds() / 60
            pairs[key] = {"board": board, "exit": exit_, "lines": [l["line"]["name"] for l in public],
                          "transfers": len(public) - 1, "ride_min": round(ride), "ok": ok, "why": why}
            # Berlin Hop's own thinking on top of VBB: a change with a bike is annoying, so also try
            # riding only ONE of the two lines and cycling the rest instead of changing.
            if len(public) == 2:
                for leg in public:
                    b, e = stop(leg["origin"]), stop(leg["destination"])
                    k = (b["id"], e["id"])
                    if b["id"] == e["id"] or k in pairs:
                        continue
                    leg_ok, leg_why = _bike_ok([leg])
                    leg_ride = (helpers["time"](leg["arrival"]) - helpers["time"](leg["departure"])).total_seconds() / 60
                    pairs[k] = {"board": b, "exit": e, "lines": [leg["line"]["name"]], "transfers": 0,
                                "ride_min": round(leg_ride), "ok": leg_ok, "why": leg_why,
                                "source": "no change (cycle instead)", "prefer_line": leg["line"]["name"]}

    # ---------- Phase 1b: same line near both ends (direct ride, Berlin Hop's own search) ----------
    same_line = _same_line_pairs(start_pool, end_pool, origin, destination, reach_min)
    known = {(c["board"]["id"], c["exit"]["id"]) for c in same_line}
    same_line += [c for c in traced if (c["board"]["id"], c["exit"]["id"]) not in known]
    same_line.sort(key=lambda c: c["est_total_min"])
    report["line_trace"] = [{"line": c["lines"][0], "board": c["board"]["name"], "exit": c["exit"]["name"],
                             "est_total_min": c["est_total_min"]} for c in traced]
    report["same_line"] = [{"line": c["lines"][0], "board": c["board"]["name"], "exit": c["exit"]["name"],
                            "est_total_min": c["est_total_min"]} for c in same_line]
    for c in same_line:
        key = (c["board"]["id"], c["exit"]["id"])
        if key not in pairs:
            pairs[key] = c
        else:
            pairs[key]["prefer_line"] = c["lines"][0]

    if not pairs:
        if failures and len(failures) == len(found):
            raise RuntimeError(str(failures[0]) or "VBB did not answer")
        raise _with_report(NoOption(f"No tram, U-Bahn or S-Bahn that takes bikes connects this trip within "
                                    f"{ACTIVE_BUDGET_MIN} min cycling of either end"), report)

    # ---------- Phase 3: estimate every pair, keep a varied shortlist ----------
    for p in pairs.values():
        if p.get("source") == "same line":
            continue                        # already estimated
        p["est_cycle_min"] = round(_est_bike_min(origin, p["board"]) + _est_bike_min(p["exit"], destination))
        p["est_total_min"] = round(p["est_cycle_min"] + EXPECTED_WAIT_MIN + p["ride_min"]
                                   + TRANSFER_PENALTY_MIN * p["transfers"])
        each_end = max(_est_bike_min(origin, p["board"]), _est_bike_min(p["exit"], destination))
        if not p["ok"]:
            p["status"] = f"rejected: {p['why']}"
        elif each_end > reach_min:
            p["status"] = f"rejected: more than {reach_min} min cycling at one end"
        else:
            p["status"] = "estimated"
    usable = [p for p in pairs.values() if p["status"] == "estimated"]
    shortlist = _shortlist(usable, MAX_BUILT)
    for p in usable:
        if p not in shortlist:
            p["status"] = f"not built: estimate {p['est_total_min']} min was outside the shortlist"

    # ---------- Phase 4: build the shortlist for real ----------
    built = []
    results = await asyncio.gather(*[helpers["build"](origin, destination, departure, p["board"], p["exit"],
                                                      prefer_line=p.get("prefer_line")) for p in shortlist],
                                   return_exceptions=True)          # all at once: much faster than one by one
    for p, option in zip(shortlist, results):
        if isinstance(option, Exception):
            p["status"] = f"build failed: {option}"
            continue
        if not option:
            p["status"] = "rejected: no bike-friendly departure at the needed time"
            continue
        p["option"] = option
        p["status"] = "built"
        built.append(p)

    if not built:
        report["candidates"] = [_candidate_info(p) for p in pairs.values()]
        if any(p["status"].startswith("build failed") for p in shortlist):
            raise _with_report(RuntimeError(next(p["status"] for p in shortlist
                                                 if p["status"].startswith("build failed"))), report)
        raise _with_report(NoOption("No connection that takes bikes fits this trip right now"), report)

    # ---------- Phase 5: distinct alternatives ----------
    alternatives = _choose(built)

    report["candidates"] = [_candidate_info(p) for p in pairs.values()]
    report["vbb_failures"] = len(failures)
    return alternatives, report


def _xy(s):
    loc = s.get("location") or {}
    return {"lat": loc.get("latitude", s.get("latitude", 0)), "lon": loc.get("longitude", s.get("longitude", 0))}


def _with_report(error, report):
    error.report = report
    return error


# ---------- Phase 1 helpers ----------

def _pick_stations(stations, point, limit):
    """Nearest stations within the normal budget, plus farther fast-line stations (U-/S-Bahn),
    spread out so we don't check three entrances of the same station."""
    stations = sorted(stations, key=lambda s: _metres(point, s))
    normal = budget_radius_m(NORMAL_BUDGET_MIN)
    picked = []

    def add(s):
        if len(picked) < limit and all(_metres(s, p) > 350 for p in picked):
            picked.append(s)

    for s in [s for s in stations if _metres(point, s) <= normal][:2]:       # the obvious nearby ones
        add(s)
    for s in [s for s in stations if _fast(s)]:                                # fast lines, even farther
        add(s)
    for s in stations:                                                         # fill with anything else
        add(s)
    return picked


TRACE_START_STATIONS = 2    # follow the lines from the 2 nearest stations at the start


async def _line_trace_pairs(start_pool, origin, destination, departure, stop, reach_min=ACTIVE_BUDGET_MIN):
    """Follow each line from the nearest start stations along its real route, and get off at the stop
    that is best for cycling to the destination. Finds trips like 'M13 to Warschauer Str., then bike',
    even when that exit is too far from the destination to show up in a nearby-stops search."""
    reach = budget_radius_m(reach_min)
    close = sorted((s for s in start_pool if _metres(origin, s) <= budget_radius_m(NORMAL_BUDGET_MIN)),
                   key=lambda s: _metres(origin, s))
    near = close[:TRACE_START_STATIONS]
    near += [s for s in close if s["products"].get("tram") and s not in near][:2]   # + the nearest tram stops
    direct_bike = _est_bike_min(origin, destination)
    routes = await asyncio.gather(*[sources.line_routes(s["id"], departure) for s in near], return_exceptions=True)
    found = []
    for board, lines in zip(near, routes):
        if isinstance(lines, Exception):
            continue
        for route in lines:
            best = None
            for raw in route["stops"]:
                if not (raw.get("location") or {}).get("latitude"):
                    continue
                exit_ = stop(raw) | {"products": raw.get("products") or {}, "lines": [(route["line"], route["product"])]}
                if _metres(destination, exit_) > reach or _metres(board, exit_) < 800:
                    continue
                cycle_min = _est_bike_min(origin, board) + _est_bike_min(exit_, destination)
                ride_min = _metres(board, exit_) * DETOUR / 1000 / RIDE_SPEED_KMH[route["product"]] * 60
                total = cycle_min + EXPECTED_WAIT_MIN + ride_min
                if cycle_min < direct_bike and (best is None or total < best[0]):
                    best = (total, exit_, cycle_min, ride_min)
            if best:
                total, exit_, cycle_min, ride_min = best
                found.append({"board": board, "exit": exit_, "lines": [route["line"]], "transfers": 0,
                              "ride_min": round(ride_min), "ok": True, "why": "", "source": "same line",
                              "prefer_line": route["line"], "product": route["product"],
                              "est_cycle_min": round(cycle_min), "est_total_min": round(total), "status": "estimated"})
    return found


def _same_line_pairs(start_pool, end_pool, origin, destination, reach_min=ACTIVE_BUDGET_MIN):
    """Lines that stop within cycling reach of BOTH ends: board where it's quickest to cycle to,
    get off where it's quickest to cycle from. Estimated only; the real trip is built later."""
    reach = budget_radius_m(reach_min)
    best_start, best_end = {}, {}
    for s in start_pool:
        if _metres(origin, s) <= reach:
            for line in s["lines"]:
                if line not in best_start or _metres(origin, s) < _metres(origin, best_start[line]):
                    best_start[line] = s
    for e in end_pool:
        if _metres(destination, e) <= reach:
            for line in e["lines"]:
                if line not in best_end or _metres(destination, e) < _metres(destination, best_end[line]):
                    best_end[line] = e
    found = []
    direct_bike = _est_bike_min(origin, destination)
    for line in set(best_start) & set(best_end):
        board, exit_ = best_start[line], best_end[line]
        if board["id"] == exit_["id"] or _metres(board, exit_) < 800:
            continue
        cycle_min = _est_bike_min(origin, board) + _est_bike_min(exit_, destination)
        ride_min = _metres(board, exit_) * DETOUR / 1000 / RIDE_SPEED_KMH[line[1]] * 60
        if cycle_min >= direct_bike:           # cycling to and from the line is longer than just cycling
            continue
        found.append({"board": board, "exit": exit_, "lines": [line[0]], "transfers": 0,
                      "ride_min": round(ride_min), "ok": True, "why": "", "source": "same line",
                      "prefer_line": line[0], "product": line[1], "est_cycle_min": round(cycle_min),
                      "est_total_min": round(cycle_min + EXPECTED_WAIT_MIN + ride_min), "status": "estimated"})
    found.sort(key=lambda c: c["est_total_min"])
    return found[:MAX_SAME_LINE]


def _fast(station):
    return any(station["products"].get(p) for p in FAST_PRODUCTS)


def _station_info(s, point):
    kinds = [k for k in ("suburban", "subway", "tram") if s["products"].get(k)]
    return {"name": s["name"], "metres": round(_metres(point, s)), "est_bike_min": round(_est_bike_min(point, s)),
            "lines": kinds}


# ---------- Phase 3 helpers ----------

def _bike_ok(public_legs):
    if len(public_legs) > MAX_TRANSFERS + 1:
        return False, f"{len(public_legs) - 1} changes (max {MAX_TRANSFERS})"
    for leg in public_legs:
        product = (leg.get("line") or {}).get("product")
        if product not in BIKE_PRODUCTS:
            return False, f"{leg['line'].get('name')} is a {product}; bikes only on tram, U-Bahn, S-Bahn"
    return True, ""


def _tram_only(lines):
    """Berlin: U-Bahn lines start with U, S-Bahn with S; everything else here is a tram (M13, 21, ...)."""
    return bool(lines) and all(not str(l).upper().startswith(("U", "S")) for l in lines)


def _shortlist(usable, limit):
    """A varied shortlist: the quickest estimates, the least cycling, and the most active reasonable one."""
    if not usable:
        return []
    by_total = sorted(usable, key=lambda p: (p["est_total_min"], p["est_cycle_min"]))
    best = by_total[0]["est_total_min"]
    chosen = []

    def add(p):
        if p not in chosen and len(chosen) < limit:
            chosen.append(p)

    tram_ideas = [p for p in by_total if _tram_only(p["lines"])]
    if tram_ideas:                                 # tram first: the easiest way to take a bike along
        seen_lines = set()
        for p in tram_ideas:                       # the best idea for each different tram line (e.g. 21 and M13)
            if p["lines"][0] not in seen_lines and len(seen_lines) < MAX_TRAM_LINES:
                seen_lines.add(p["lines"][0])
                add(p)
        # ... and the tram from the stop nearest to the start, even if a farther one looks quicker
        add(min(tram_ideas, key=lambda p: (p["est_cycle_min"] - p.get("ride_min", 0) / 3, p["est_total_min"])))
    for p in by_total[:3]:
        add(p)
    for p in [p for p in by_total if p.get("source") == "same line"][:2]:   # direct same-line rides
        add(p)
    trams = [p for p in by_total if p.get("source") == "same line" and p.get("product") == "tram"
             and p["est_total_min"] <= best + RELAXED_MAX_LATER + 3]
    if trams:                                      # always try the best one-tram ride (calm, step-free boarding)
        add(trams[0])
    relaxed = [p for p in usable if p["transfers"] == 0 and p["est_total_min"] <= best + RELAXED_MAX_LATER + 3]
    if relaxed:                                    # the one long, calm ride (e.g. M13 most of the way)
        add(max(relaxed, key=lambda p: (p.get("ride_min", 0) - p["est_cycle_min"], -p["est_total_min"])))
    add(min(usable, key=lambda p: (p["est_cycle_min"], p["est_total_min"])))
    active = [p for p in usable if p["est_total_min"] <= best + ACTIVE_MAX_LATER + 3]
    if active:
        add(max(active, key=lambda p: (p["est_cycle_min"], -p["est_total_min"])))
    fewer_changes = [p for p in usable if p["transfers"] == 0]
    if fewer_changes:
        add(min(fewer_changes, key=lambda p: p["est_total_min"]))
    for p in by_total:
        add(p)
    return chosen


# ---------- Phase 5 ----------

def _choose(built):
    options = [p["option"] for p in built]
    fastest = min(options, key=lambda o: (o["minutes"], o["transfers"], o["cycling_minutes"]))
    fastest["label"] = "fastest"
    chosen = [fastest]

    def distinct(o):
        return all(o["title"] != c["title"] or o["board"]["id"] != c["board"]["id"] for c in chosen)

    less = [o for o in options if o is not fastest and distinct(o)
            and o["cycling_minutes"] <= fastest["cycling_minutes"] - LESS_CYCLING_MIN_SAVING
            and o["minutes"] <= fastest["minutes"] + LESS_CYCLING_MAX_LATER]
    if less:
        pick = min(less, key=lambda o: (o["minutes"], o["cycling_minutes"]))
        pick["label"] = "less_cycling"
        chosen.append(pick)

    active = [o for o in options if o not in chosen and distinct(o)
              and o["cycling_minutes"] >= fastest["cycling_minutes"] + ACTIVE_MIN_EXTRA
              and o["minutes"] <= fastest["minutes"] + ACTIVE_MAX_LATER]
    if active:
        pick = min(active, key=lambda o: (o["minutes"], -o["cycling_minutes"]))
        pick["label"] = "more_active"
        chosen.append(pick)

    def on_board(o):
        return o["minutes"] - o["cycling_minutes"] - (o.get("wait_minutes") or 0)

    # "Most relaxed" is always shown when another real option exists: fewest changes, longest calm ride.
    relaxed = [o for o in options if o not in chosen and distinct(o)
               and o["minutes"] <= fastest["minutes"] + RELAXED_MAX_LATER]
    if relaxed:
        pick = min(relaxed, key=lambda o: (o["transfers"], -(on_board(o) - o["cycling_minutes"]), o["minutes"]))
        pick["label"] = "relaxed"
        chosen.append(pick)

    for p in built:
        o = p["option"]
        if o in chosen:
            p["status"] = f"selected: {o['label'].replace('_', ' ')}"
        elif o["minutes"] > fastest["minutes"] + max(LESS_CYCLING_MAX_LATER, ACTIVE_MAX_LATER, RELAXED_MAX_LATER):
            p["status"] = f"rejected: {o['minutes'] - fastest['minutes']} min slower than the fastest"
        elif abs(o["cycling_minutes"] - fastest["cycling_minutes"]) < min(LESS_CYCLING_MIN_SAVING, ACTIVE_MIN_EXTRA):
            p["status"] = "rejected: about the same cycling as the fastest, but not faster"
        else:
            p["status"] = "rejected: a quicker option with a similar trade-off was already chosen"

    # Tram first, always: the easiest way to bring a bike (step-free, lots of space).
    trams = [o for o in options if _tram_only([l.get("line") for l in o.get("legs", []) if l.get("line")])
             and o["minutes"] <= fastest["minutes"] + TRAM_MAX_LATER]
    if trams:
        by_line = {}
        for o in sorted(trams, key=lambda o: (o["transfers"], o["minutes"])):
            first = next(l.get("line") for l in o["legs"] if l.get("line"))
            by_line.setdefault(first, o)            # best option per tram line (21, M13, ...)
        picks = sorted(by_line.values(), key=lambda o: (o["transfers"], o["minutes"]))[:MAX_TRAM_LINES]
        for n, o in enumerate(picks):
            o["tram_first"] = True
            o["tram_rank"] = n
            if o not in chosen:
                o["label"] = "tram"
                chosen.insert(1 + n, o)
                next(p for p in built if p["option"] is o)["status"] = "selected: tram first"

    # Testing mode: show every other real option too, each with its one simple advantage.
    if SHOW_ALL_OPTIONS:
        rest = sorted((o for o in options if o not in chosen and distinct(o)
                       and o["minutes"] <= fastest["minutes"] + SHOW_ALL_MAX_LATER), key=lambda o: o["minutes"])
        least_cycling = min(o["cycling_minutes"] for o in options)
        for o in rest:
            if not distinct(o):
                continue
            if o["cycling_minutes"] == least_cycling:
                o["advantage"] = "Least cycling"
            elif o["transfers"] == 0 and on_board(o) >= on_board(fastest) + 3:
                o["advantage"] = "No changes · longer ride"
            elif o["transfers"] < fastest["transfers"]:
                o["advantage"] = "Fewer changes"
            elif o["cycling_minutes"] > fastest["cycling_minutes"]:
                o["advantage"] = "More cycling"
            else:
                o["advantage"] = "Another way"
            o["label"] = "extra"
            chosen.append(o)
            next(p for p in built if p["option"] is o)["status"] = "shown: extra option (testing mode)"
    return chosen


def _candidate_info(p):
    info = {"source": p.get("source", "vbb suggestion"),
            "board": p["board"]["name"], "exit": p["exit"]["name"], "lines": " + ".join(p["lines"]),
            "transfers": p["transfers"], "est_total_min": p.get("est_total_min"),
            "est_cycle_min": p.get("est_cycle_min"), "status": p["status"]}
    if "option" in p:
        o = p["option"]
        info.update({"total_min": o["minutes"], "cycling_min": o["cycling_minutes"],
                     "cycling_km": round(o["cycling_metres"] / 1000, 1), "wait_min": o["wait_minutes"],
                     "arrival": o["arrival"][11:16]})
    return info


# ---------- geometry ----------

def _metres(a, b):
    dlat = (a["lat"] - b["lat"]) * 111_000
    dlon = (a["lon"] - b["lon"]) * 111_000 * math.cos(math.radians(52.5))
    return (dlat * dlat + dlon * dlon) ** 0.5


def _est_bike_min(a, b):
    return _metres(a, b) * DETOUR / 1000 / BIKE_SPEED_KMH * 60
