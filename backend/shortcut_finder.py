"""The Shortcut Finder: Berlin Hop's own decision.

It looks at cycling-only, transit-only and the combined alternatives and gives ONE honest answer:
  faster   - a combined trip arrives clearly earlier than cycling and public transport
  transit  - public transport beats cycling and every combined trip
  easier   - a combined trip means much less cycling, and is not much later than cycling
  cycle    - nothing beats just cycling

Every journey starts at the same requested departure time and counts everything until arrival:
cycling, waiting, changes and riding. So the minutes are directly comparable.
"""

FASTER_MARGIN = 5          # minutes earlier than the best alternative to count as "faster"
EASIER_LESS_CYCLING = 10   # at least this many minutes less pedalling ...
EASIER_SHARE = 2 / 3       # ... or at most two thirds of the cycling
EASIER_MAX_LATER = 10      # and at most this many minutes later than cycling ...
EASIER_MAX_LATER_SHARE = 0.4  # ... and at most 40% longer than cycling (6 min extra on a 15 min ride)
EASIER_MIN_RIDE = 15       # less cycling only matters when cycling all the way takes at least 15 min


def recommend(cycle: dict | None, transit: dict | None, combined: list[dict]) -> tuple[str, str]:
    """Returns (answer, id of the recommended journey)."""
    alternatives = [o["minutes"] for o in (cycle, transit) if o]
    fastest = min(combined, key=lambda o: o["minutes"]) if combined else None

    if fastest and alternatives and fastest["minutes"] <= min(alternatives) - FASTER_MARGIN:
        return "faster", fastest["id"]

    if transit and (not cycle or transit["minutes"] < cycle["minutes"]) \
            and all(transit["minutes"] < o["minutes"] for o in combined):
        return "transit", transit["id"]

    if cycle:
        allowed_later = min(EASIER_MAX_LATER, cycle["minutes"] * EASIER_MAX_LATER_SHARE)
        easier = [o for o in combined if cycle["minutes"] >= EASIER_MIN_RIDE and _much_less_cycling(o, cycle)
                  and o["minutes"] <= cycle["minutes"] + allowed_later]
        if easier:
            return "easier", min(easier, key=lambda o: (o["minutes"], o["cycling_minutes"]))["id"]
        return "cycle", cycle["id"]

    if fastest:
        return "easier", fastest["id"]
    return "transit", transit["id"]


def _much_less_cycling(option, cycle):
    less = cycle["cycling_minutes"] - option["cycling_minutes"]
    return less >= EASIER_LESS_CYCLING or option["cycling_minutes"] <= cycle["cycling_minutes"] * EASIER_SHARE
