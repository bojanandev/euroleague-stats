import pytest

from elstats import clutch as K


@pytest.mark.parametrize("season", ["E2026"])
def test_clutch_rows_add_up(season):
    try:
        df, games = K.player_games(season)
    except FileNotFoundError:
        pytest.skip("no processed data")
    if df.empty:
        pytest.skip("no processed data")
    assert games and set(df["game_code"]) <= games
    t = df.groupby(["game_code", "team_code"])[["cmin", "cpts", "cpm"]].sum().reset_index()
    # both teams have five on the court for the same clutch minutes (a few games have a sub the scorer missed)
    side = t.groupby("game_code")["cmin"].agg(["min", "max"])
    assert ((side["max"] - side["min"]) < 0.1).mean() > 0.95
    # a clutch game lasts at most its last 5 minutes and the overtimes, five players a side
    assert (t["cmin"] <= 5 * 5 * 6 + 0.1).all()
    # plus-minus over the team's five equals five times its clutch margin
    m = t.merge(t, on="game_code", suffixes=("", "_opp"))
    m = m[m["team_code"] != m["team_code_opp"]]
    assert ((m["cpm"] - 5 * (m["cpts"] - m["cpts_opp"])).abs() < 1).mean() > 0.95
