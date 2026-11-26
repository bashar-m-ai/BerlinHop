"""The Shortcut Finder: Berlin Hop's own decision.

It compares the three journeys and gives ONE honest answer:
  faster   - bike + tram arrives clearly earlier than cycling and public transport
  transit  - public transport beats cycling and every bike + tram option
  easier   - bike + tram means much less cycling, and is not much later than cycling
  cycle    - nothing beats just cycling

All three journeys start at the same requested departure time, so minutes are comparable.
"""

FASTER_MARGIN = 5          # minutes earlier than the best alternative to count as "faster"
EASIER_LESS_CYCLING = 10   # at least this many minutes less pedalling ...
EASIER_SHARE = 2 / 3       # ... or at most two thirds of the cycling
EASIER_MAX_LATER = 10      # and at most this many minutes later than cycling


def recommend(cycle: dict | None, transit: dict | None, combined: dict | None) -> str:
    alternatives = [o["minutes"] for o in (cycle, transit) if o]

    if combined and alternatives and combined["minutes"] <= min(alternatives) - FASTER_MARGIN:
        return "faster"

    if transit and (not cycle or transit["minutes"] < cycle["minutes"]) \
            and (not combined or transit["minutes"] < combined["minutes"]):
        return "transit"

    if combined and cycle:
        less = cycle["cycling_minutes"] - combined["cycling_minutes"]
        much_less = less >= EASIER_LESS_CYCLING or \
            combined["cycling_minutes"] <= cycle["cycling_minutes"] * EASIER_SHARE
        if much_less and combined["minutes"] <= cycle["minutes"] + EASIER_MAX_LATER:
            return "easier"

    if cycle:
        return "cycle"
    if combined:
        return "easier"
    return "transit"


def option_for(answer: str) -> str:
    return {"faster": "bike_tram", "easier": "bike_tram", "transit": "transit", "cycle": "cycle"}[answer]
