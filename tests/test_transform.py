import json
from pathlib import Path

from elstats import transform as T

FX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FX / name).read_text())


def test_games_table():
    df = T.games_table(load("games_E2026.json"))
    assert {"season", "game_code", "round", "home_code", "away_code", "home_score"} <= set(df.columns)
    played = df[df["played"]]
    assert (played["home_score"] != played["away_score"]).all()
    assert (played["winner_code"].isin(played["home_code"]) | played["winner_code"].isin(played["away_code"])).all()
    future = df[~df["played"]]
    assert future["home_score"].isna().all()


def test_boxscore_tables_add_up():
    players, teams = T.boxscore_tables(load("boxscore_E2025_1.json"), "E2025", 1, home_code="IST")
    assert len(teams) == 2
    assert set(teams["team_code"]) == {"IST", "TEL"}
    ist = teams.set_index("team_code").loc["IST"]
    assert ist["is_home"] and ist["pts"] == 85 and ist["won"]
    # player points sum to team points
    assert players.groupby("team_code")["pts"].sum().to_dict() == teams.set_index("team_code")["pts"].to_dict()
    # quarter points sum to final score
    q = teams[[f"pts_q{i}" for i in range(1, 5)]].sum(axis=1) + teams["pts_ot"]
    assert (q == teams["pts"]).all()
    assert players["player_id"].str.startswith("P").all()
    assert abs(players.loc[players.player_name == "LARKIN, SHANE", "minutes"].item() - 33.35) < 1e-6


def test_pbp_table():
    df = T.pbp_table(load("pbp_E2025_1.json"), "E2025", 1, home_code="IST")
    assert df["period"].unique().tolist() == [1, 2, 3, 4]
    assert df["home_score"].is_monotonic_increasing
    # the feed's clock jitters by a second or two, so only check bounds per period
    lo = (df["period"] - 1) * 600
    assert df["seconds_elapsed"].between(lo, lo + 600).all()
    assert df["home_score"].iloc[-1] == 85 and df["away_score"].iloc[-1] == 78
    assert df["seconds_elapsed"].max() == 2400


def test_pbp_overtime_periods():
    raw = {"CodeTeamA": "AAA", "CodeTeamB": "BBB", "ExtraTime": [
        {"NUMBEROFPLAY": 1, "PLAYTYPE": "BP", "MINUTE": 41, "MARKERTIME": "05:00"},
        {"NUMBEROFPLAY": 2, "PLAYTYPE": "EP", "MINUTE": 46, "MARKERTIME": "00:00"},
        {"NUMBEROFPLAY": 3, "PLAYTYPE": "BP", "MINUTE": 46, "MARKERTIME": "05:00"},
        {"NUMBEROFPLAY": 4, "PLAYTYPE": "EG", "MINUTE": 51, "MARKERTIME": ""},
    ]}
    df = T.pbp_table(raw, "E2024", 1)
    assert df["period"].tolist() == [5, 5, 6, 6]
    assert df["seconds_elapsed"].tolist() == [2400, 2700, 2700, 3000]


def test_pbp_late_entries_are_put_in_clock_order():
    raw = {"CodeTeamA": "AAA", "CodeTeamB": "BBB", "ForthQuarter": [
        {"NUMBEROFPLAY": 1, "PLAYTYPE": "2FGM", "MARKERTIME": "01:00", "POINTS_A": 80, "POINTS_B": 70},
        {"NUMBEROFPLAY": 2, "PLAYTYPE": "EG", "MARKERTIME": ""},
        # basket from 05:52 entered after the end of the game
        {"NUMBEROFPLAY": 3, "PLAYTYPE": "2FGM", "MARKERTIME": "05:52", "POINTS_A": 70, "POINTS_B": 60},
    ]}
    df = T.pbp_table(raw, "E2024", 1)
    assert df["event_num"].tolist() == [3, 1, 2]
    assert df["home_score"].iloc[-1] == 80


def test_shots_table():
    df = T.shots_table(load("shots_E2025_1.json"), "E2025", 1, home_code="IST")
    assert set(df["shot_type"]) == {"2PT", "3PT", "FT"}
    made = df[df["made"]]
    assert made.groupby("team_code")["points"].sum().to_dict() == {"IST": 85, "TEL": 78}


def test_standings_table():
    df = T.standings_table(load("standings_E2025_r10.json"), "E2025", 10)
    assert df["position"].tolist() == sorted(df["position"])
    assert (df["wins"] + df["losses"] == df["games_played"]).all()
    assert df["win_pct"].between(0, 1).all()
    assert (df["points_for"] - df["points_against"] == df["point_diff"]).all()


def test_people_table_keeps_players_latest_spell():
    raw = {"data": [
        {"type": "J", "person": {"code": "012345", "name": "DOE, JOHN", "height": 201, "birthDate": "2000-01-02T00:00:00",
                                 "country": {"name": "Spain"}}, "positionName": "Forward", "club": {"code": "MAD"},
         "dorsal": "7", "active": False, "startDate": "2026-07-01T00:00:00"},
        {"type": "J", "person": {"code": "012345", "name": "DOE, JOHN", "height": 201, "birthDate": "2000-01-02T00:00:00",
                                 "country": {"name": "Spain"}}, "positionName": "Forward", "club": {"code": "BAR"},
         "dorsal": "9", "active": True, "startDate": "2026-11-01T00:00:00"},
        {"type": "E", "person": {"code": "099999", "name": "COACH"}, "club": {"code": "BAR"}},
    ]}
    df = T.people_table(raw, "E2026")
    assert len(df) == 1
    r = df.iloc[0]
    assert r.player_id == "P012345" and r.club_code == "BAR" and r.position == "Forward" and r.height_cm == 201
