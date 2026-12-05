import pytest

from elstats import assisted as A
from elstats import report as R


@pytest.mark.parametrize("season", ["E2026"])
def test_assisted_makes_fit_the_box_score(season):
    try:
        df = A.player_games(season)
        pb = R.load("player_boxscores", season)
    except FileNotFoundError:
        pytest.skip("no processed data")
    if df.empty:
        pytest.skip("no processed data")
    m = df.merge(pb, on=["game_code", "team_code", "player_id"], how="left")
    # a player can't have more assisted makes than makes
    assert (m["a2m"] <= m["fg2m"]).all() and (m["a3m"] <= m["fg3m"]).all()
    # assisted makes per team and game never exceed the team's assists, and account for most of them
    t = m.groupby(["game_code", "team_code"])[["a2m", "a3m"]].sum().sum(axis=1)
    ast = pb.groupby(["game_code", "team_code"])["ast"].sum().reindex(t.index)
    assert (t <= ast).all()
    assert t.sum() / ast.sum() > 0.8
