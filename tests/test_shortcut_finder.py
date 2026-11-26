from backend.shortcut_finder import recommend


def opt(i, minutes, cycling):
    return {"id": i, "minutes": minutes, "cycling_minutes": cycling}


CYCLE = opt("cycle", 35, 35)
TRANSIT = opt("transit", 44, 0)


def test_faster_when_clearly_earlier():
    assert recommend(CYCLE, TRANSIT, [opt("combo-1", 28, 12)]) == ("faster", "combo-1")


def test_two_minutes_is_not_faster_but_easier():
    assert recommend(CYCLE, TRANSIT, [opt("combo-1", 33, 15)]) == ("easier", "combo-1")


def test_easier_picks_the_quickest_qualifying_alternative():
    combos = [opt("combo-1", 33, 20), opt("combo-2", 38, 6)]
    assert recommend(CYCLE, TRANSIT, combos) == ("easier", "combo-1")


def test_transit_wins_when_it_beats_everything():
    assert recommend(opt("cycle", 40, 40), opt("transit", 25, 0), [opt("combo-1", 38, 20)]) == ("transit", "transit")


def test_just_cycle_when_nothing_helps():
    assert recommend(opt("cycle", 22, 22), TRANSIT, [opt("combo-1", 36, 18)]) == ("cycle", "cycle")


def test_no_combination():
    assert recommend(opt("cycle", 22, 22), TRANSIT, []) == ("cycle", "cycle")
