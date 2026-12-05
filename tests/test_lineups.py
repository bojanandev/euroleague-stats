import pytest

from elstats import lineups as L
from elstats import report as R


@pytest.mark.parametrize("season", ["E2026"])
def test_stints_add_up_to_the_box_scores(season):
    s = L.stints(season)
    if s.empty:
        pytest.skip("no processed data")
    pts = s.groupby(["game_code", "team_code"])["pts"].sum()
    tb = R.load("team_boxscores", season).set_index(["game_code", "team_code"])["pts"]
    assert (pts - tb.reindex(pts.index)).abs().max() == 0
    secs = s.groupby(["game_code", "team_code"])["secs"].sum()
    assert secs.min() >= 2400  # every regulation second has a five on the court
