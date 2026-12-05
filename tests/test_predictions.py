"""Game model, predictions page and simulation on the committed tables."""
import math

import numpy as np
import pandas as pd

from elstats import model as M
from elstats import predictions as PR
from elstats import report as R
from elstats import simulation as SIM


def _profiles():
    games = M.upcoming("E2026")
    return games, M.profiles(M.team_games(["E2025", "E2026"]), "E2026", M.cutoff(games))


def test_profiles_use_only_earlier_games():
    games, prof = _profiles()
    assert len(prof.teams) == 20
    played = R.load("games", "E2026")
    before = played[played["played"] & (pd.to_datetime(played["utc_date"], utc=True) < M.cutoff(games))]
    for code, t in prof.teams.items():
        assert t["games"] == ((before["home_code"] == code) | (before["away_code"] == code)).sum()
    assert 60 < prof.league["pace"] < 85 and 100 < prof.league["ortg"] < 130


def test_matchup_is_symmetric_on_neutral_court_and_home_edge():
    _, prof = _profiles()
    a, b = sorted(prof.teams)[:2]
    m1, m2 = M.matchup(prof, a, b, neutral=True), M.matchup(prof, b, a, neutral=True)
    assert math.isclose(m1.p_home, 1 - m2.p_home) and math.isclose(m1.margin, -m2.margin)
    assert M.matchup(prof, a, b).p_home > m1.p_home  # home court helps


def test_backtest_beats_a_coin():
    bt = PR.season_backtest("E2026")
    assert len(bt) >= 100 and bt["hit"].mean() > 0.55


def test_predictions_page():
    html = PR.render_predictions("E2026", R.available_seasons())
    games = M.upcoming("E2026")
    assert f"Round {int(games['round'].iloc[0])} predictions" in html
    assert html.count('class="pcard"') == len(games)
    assert "Key matchup" in html and "Player to watch" in html


def test_simulation_matches_model_points(monkeypatch):
    monkeypatch.setattr(SIM, "RUNS", 2000)
    P = PR.predict_round("E2026")
    x = P["games"][0]
    S = SIM.simulate_game(x["m"], P["prof"], "E2026", P["before"], seed=7)
    assert abs(S["hp"].mean() - x["m"].pts["home"]) < 1.5
    assert abs(S["ap"].mean() - x["m"].pts["away"]) < 1.5
    assert not np.any(S["hp"] == S["ap"])  # overtime settles every run
    for side, pts in (("home", S["hp"]), ("away", S["ap"])):
        assert math.isclose(sum(p["pts"] for p in S[side]["players"]), pts.mean(), rel_tol=1e-6)
        assert math.isclose(sum(p["min"] for p in S[side]["players"]), 200 * (1 + S["ot"] / 8), rel_tol=0.05)
    assert abs(S["p_home"] - x["m"].p_home) < 0.1


def test_projections_add_up():
    from elstats import projections as PJ
    S = PJ.simulate("E2026", sims=500, seed=1)
    T = S["teams"]
    assert len(T) == 20
    assert math.isclose(sum(t["title"] for t in T), 1) and math.isclose(sum(t["ff"] for t in T), 4)
    assert math.isclose(sum(t["playoffs"] for t in T), 8) and math.isclose(sum(t["top6"] for t in T), 6)
    for t in T:
        assert t["w"] <= t["proj_w"] <= t["w"] + S["left"] and math.isclose(t["pos"].sum(), 1)
