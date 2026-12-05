import numpy as np
import pytest

from elstats import report as R
from elstats import winshares as W


@pytest.mark.parametrize("season", ["E2025", "E2026"])
def test_team_win_shares_track_wins(season):
    try:
        ws = W.player_games(season)
        tb = R.load("team_boxscores", season)
    except FileNotFoundError:
        pytest.skip("no processed data")
    if ws.empty:
        pytest.skip("no processed data")
    assert np.isfinite(ws[W.COLS].to_numpy()).all()
    team = (ws["ows"] + ws["dws"]).groupby(ws["team_code"]).sum()
    wins = tb.groupby("team_code")["won"].sum().reindex(team.index)
    assert np.corrcoef(team, wins)[0, 1] > 0.85
    assert 0.8 < team.sum() / wins.sum() < 1.2
