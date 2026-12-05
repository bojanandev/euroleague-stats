import pytest

from elstats import onoff as OO


@pytest.mark.parametrize("season", ["E2026"])
def test_on_court_sums_are_five_times_the_game(season):
    try:
        players, teams = OO.player_games(season)
    except FileNotFoundError:
        pytest.skip("no processed data")
    if players.empty:
        pytest.skip("no processed data")
    on = players.groupby(["game_code", "team_code"])[OO.COLS].sum().reset_index().merge(teams, on=["game_code", "team_code"])
    # five players on the court for every point and possession of the game
    assert ((on["opts"] - 5 * on["tpts"]).abs() < 1e-6).all()
    assert ((on["oopp"] - 5 * on["topp"]).abs() < 1e-6).all()
    assert ((on["oposs"] - 5 * on["tposs"]).abs() < 1e-3).all()
    # whole-game possessions are basketball-shaped
    assert teams["tposs"].between(55, 110).mean() > 0.95
