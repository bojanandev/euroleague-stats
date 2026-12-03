import json
from pathlib import Path

import pandas as pd
import pytest

from elstats import advanced as A
from elstats import transform as T

FX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def game():
    raw = json.loads((FX / "boxscore_E2025_1.json").read_text())
    players, teams = T.boxscore_tables(raw, "E2025", 1, home_code="IST")
    for df in (players, teams):
        df["phase"], df["round"] = "RS", 1
    games = pd.DataFrame({"season": ["E2025"], "game_code": [1],
                          "utc_date": [pd.Timestamp("2025-09-30T17:45Z")]})
    ta = A.team_advanced(teams, games)
    pa = A.player_advanced(players, teams, ta)
    return teams, players, ta, pa


def test_possessions_and_ratings(game):
    teams, _, ta, _ = game
    t = teams.set_index("team_code")
    # IST: 37+29 FGA, 15 FTA, 14 OREB, 14 TOV (fixture box score)
    ist = 66 + 0.44 * t.loc["IST", "fta"] - t.loc["IST", "oreb"] + t.loc["IST", "tov"]
    tel = (t.loc["TEL", "fg2a"] + t.loc["TEL", "fg3a"] + 0.44 * t.loc["TEL", "fta"]
           - t.loc["TEL", "oreb"] + t.loc["TEL", "tov"])
    poss = (ist + tel) / 2
    a = ta.set_index("team_code")
    assert a.loc["IST", "poss"] == pytest.approx(poss)
    assert a.loc["IST", "pace"] == pytest.approx(poss)  # 40-minute game
    assert a.loc["IST", "ortg"] == pytest.approx(100 * 85 / poss)
    assert a.loc["IST", "drtg"] == pytest.approx(a.loc["TEL", "ortg"])
    assert a.loc["IST", "net_rtg"] == pytest.approx(-a.loc["TEL", "net_rtg"])
    assert a.loc["IST", "oreb_pct"] + a.loc["TEL", "dreb_pct"] == pytest.approx(1)
    assert a.loc["IST", "efg_pct"] == pytest.approx((23 + 9 + 0.5 * 9) / 66)


def test_player_usage_averages_to_a_fifth(game):
    _, _, _, pa = game
    played = pa[pa["minutes"] > 0]
    for team, g in played.groupby("team_code"):
        avg = (g["usg_pct"] * g["minutes"]).sum() / g["minutes"].sum()
        # 20% minus the share of team turnovers not credited to a player
        assert 18 < avg <= 20.0001, team


def test_dnp_players_have_no_rates(game):
    _, players, _, pa = game
    dnp = pa[~(pa["minutes"] > 0)]
    assert dnp[["usg_pct", "ts_pct"]].isna().all().all()


def test_team_form_and_player_totals(game):
    teams, _, ta, pa = game
    # two copies of the game as consecutive rounds for the same teams
    t2 = teams.assign(game_code=2, round=2)
    ta2 = ta.assign(game_code=2, round=2, utc_date=ta["utc_date"] + pd.Timedelta(days=7))
    form = A.team_form(pd.concat([teams, t2]), pd.concat([ta, ta2]))
    ist = form[form["team_code"] == "IST"].sort_values("round")
    assert ist["games_to_date"].tolist() == [1, 2]
    assert ist["wins_to_date"].tolist() == [1, 2]
    # identical games -> season-to-date ratings equal the single-game ratings
    assert ist["ortg_std"].iloc[1] == pytest.approx(ta.set_index("team_code").loc["IST", "ortg"])
    tot = A.player_totals(pd.concat([pa, pa.assign(game_code=2)]))
    larkin = tot[tot["player_name"] == "LARKIN, SHANE"].iloc[0]
    assert larkin["games"] == 2 and larkin["pts_pg"] == 14
    single = pa[pa["player_name"] == "LARKIN, SHANE"].iloc[0]
    assert larkin["usg_pct"] == pytest.approx(single["usg_pct"])
