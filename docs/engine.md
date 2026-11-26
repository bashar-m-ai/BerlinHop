# Berlin Hop engine: how the bike + transit search works

Git tag `engine-same-line-v1` (26 Nov 2026). Code: `backend/combos.py` (search), `backend/planner.py` (building journeys), `backend/shortcut_finder.py` (the recommendation).

## The core idea
With your own bike you can reach stations that are too far to walk to, at both ends of the trip. VBB plans as if you walk, so it never suggests "cycle 2.5 km to a line that goes straight there". Berlin Hop finds those trips itself.

## The search (combos.py)
1. **Stations at both ends**: tram, U-Bahn and S-Bahn stops within the active cycling budget (20 min), with the lines that stop there.
2. **Same line at both ends (the key idea)**: a line that stops near the start AND near the destination gives a direct ride with no change. Board at its stop closest to the start, get off at its stop closest to the destination.
   Example: Graefestr. → cycle to Warschauer Str. → M13 → Möllendorffstr. → cycle to Alfred-Jung-Straße.
3. **VBB suggestions**: from the 3 best start stations, and to the 3 best end stations. This adds trips with one change.
4. **Estimate and shortlist**: a varied shortlist (quickest, least cycling, most active, direct, same-line), at most 7.
5. **Build for real**: real cycling routes (BRouter) and the next real departure that allows bikes, all from the same departure time.
6. **Distinct alternatives**: Fastest (a tie goes to fewer changes), Less cycling, More active. Never invented.

## The recommendation (shortcut_finder.py)
- Faster: a shortcut ≥5 min earlier than cycling and transit.
- Take public transport: beats cycling and every shortcut.
- Easier: much less cycling, not much later, and only when cycling all the way takes ≥15 min.
- Just cycle: otherwise.

## Settings to tune (top of combos.py)
Cycling budget 12 / 20 min per end · 3 start + 3 end stations · 4 same-line candidates · 7 built · max 1 change · bike on tram, U-Bahn, S-Bahn.

## Load per trip
About 15–20 VBB requests (limit 100/min for everyone) and up to about 15 BRouter requests. Same trip cached for 60 s.

## Next ideas
- Try 2–3 stops per line at each end and pick the best direction.
- Our own two-line transfer search.
- Learn real cycling and ride times (Berlin ML).
- Validate with `scripts/validate_trips.py` and record the results here.
