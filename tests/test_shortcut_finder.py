from backend.shortcut_finder import recommend


def opt(minutes, cycling):
    return {"minutes": minutes, "cycling_minutes": cycling}


def test_faster_when_clearly_earlier():
    assert recommend(opt(35, 35), opt(44, 0), opt(28, 12)) == "faster"


def test_two_minutes_is_not_faster_but_easier():
    assert recommend(opt(35, 35), opt(44, 0), opt(33, 15)) == "easier"


def test_transit_wins_when_it_beats_everything():
    assert recommend(opt(40, 40), opt(25, 0), opt(38, 20)) == "transit"


def test_just_cycle_when_nothing_helps():
    assert recommend(opt(22, 22), opt(40, 0), opt(36, 18)) == "cycle"


def test_no_tram_option():
    assert recommend(opt(22, 22), opt(40, 0), None) == "cycle"
