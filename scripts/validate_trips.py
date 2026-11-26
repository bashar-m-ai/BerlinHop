"""Validate the combination search with REAL data. Run it on your Mac (it needs the internet).

    1. Start the app locally:   python -m backend.main
    2. In a second terminal:    python scripts/validate_trips.py http://localhost:8000
    3. Send the printed report to Claude for review (it is also saved as validation_report.txt)

Only uses Python's standard library. Waits between trips to stay within VBB's 100 requests/minute.
"""
import json
import sys
import time
import urllib.parse
import urllib.request

TRIPS = [
    # The two trips HQ observed
    ("Alexanderplatz", 52.5219, 13.4132, "Gedenkstätte Berlin-Hohenschönhausen", 52.5419, 13.5013),
    ("Schloss Charlottenburg", 52.5208, 13.2957, "Zitadelle Spandau", 52.5410, 13.2128),
    # Eastern Berlin landmarks
    ("East Side Gallery", 52.5050, 13.4397, "Tierpark Berlin", 52.5020, 13.5300),
    ("Mauerpark", 52.5433, 13.4022, "Treptower Park", 52.4880, 13.4700),
    # Western Berlin landmarks
    ("Bahnhof Zoo", 52.5069, 13.3324, "Olympiastadion", 52.5147, 13.2395),
    ("Schloss Charlottenburg", 52.5208, 13.2957, "Potsdamer Platz", 52.5096, 13.3759),
    # Across the city
    ("Tempelhofer Feld", 52.4730, 13.4040, "Brandenburger Tor", 52.5163, 13.3777),
]
PAUSE_SECONDS = 25


def plan(base, trip):
    a, alat, alon, b, blat, blon = trip
    query = urllib.parse.urlencode({"from_lat": alat, "from_lon": alon, "from_name": a,
                                    "to_lat": blat, "to_lon": blon, "to_name": b, "debug": "true"})
    started = time.time()
    with urllib.request.urlopen(f"{base}/api/plan?{query}", timeout=90) as response:
        data = json.load(response)
    return data, time.time() - started


def report(trip, data, seconds, out):
    def say(line=""):
        print(line)
        out.write(line + "\n")

    say("=" * 100)
    say(f"{trip[0]}  ->  {trip[3]}")
    say(f"latency {seconds:.1f} s · requests {data.get('requests')} · recommendation: "
        f"{data.get('recommendation')} -> {data.get('recommended')}")
    for name, problem in (data.get("problems") or {}).items():
        say(f"  PROBLEM {name}: {problem['kind']} - {problem['message']}")
    say("  ALTERNATIVES")
    for o in data.get("options", []):
        say(f"    {o.get('label', ''):13} {o['title'][:34]:34} {o['minutes']:3} min | cycling {o['cycling_minutes']:2} min "
            f"{o.get('cycling_metres', 0) / 1000:4.1f} km | wait {o.get('wait_minutes', 0):2} min | changes {o.get('transfers', 0)}")
    search = data.get("search") or {}
    if search:
        say(f"  SETTINGS {search.get('settings')}")
        say("  START STATIONS " + "; ".join(f"{s['name']} ({s['metres']} m, ~{s['est_bike_min']} min, {'/'.join(s['lines'])})"
                                            for s in search.get("start_stations", [])))
        say("  END STATIONS   " + "; ".join(f"{s['name']} ({s['metres']} m, ~{s['est_bike_min']} min, {'/'.join(s['lines'])})"
                                            for s in search.get("end_stations", [])))
        say("  CANDIDATES")
        for c in search.get("candidates", []):
            real = (f" | real {c['total_min']} min, cycling {c['cycling_min']} min {c['cycling_km']} km, wait {c['wait_min']}"
                    if "total_min" in c else "")
            say(f"    {c['lines'][:16]:16} {c['board'][:24]:24} -> {c['exit'][:24]:24} est {c['est_total_min']} min"
                f"{real} | {c['status']}")
        nearest = (search.get("start_stations") or [{}])[0].get("name")
        fastest = next((o for o in data.get("options", []) if o.get("label") == "fastest"), None)
        if fastest and nearest:
            farther = fastest.get("board", {}).get("name") != nearest
            say(f"  CYCLING FARTHER HELPED: {'YES, fastest starts at ' + fastest['board']['name'] if farther else 'no (nearest station was best)'}")


def main():
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
    with open("validation_report.txt", "w", encoding="utf-8") as out:
        for i, trip in enumerate(TRIPS):
            if i:
                time.sleep(PAUSE_SECONDS)
            try:
                data, seconds = plan(base, trip)
                report(trip, data, seconds, out)
            except Exception as error:
                line = f"{trip[0]} -> {trip[3]}: FAILED {error}"
                print(line)
                out.write(line + "\n")
    print("\nSaved: validation_report.txt")


if __name__ == "__main__":
    main()
