"""Win shares: how many of his team's wins a player produced, from the box scores.

Follows Basketball-Reference's win shares (Dean Oliver's points produced and individual defensive
rating), with EuroLeague league averages, worked out per player per game so the browser can sum
them over any set of games:

    marginal offense = points produced − 0.92 × league points per possession × offensive possessions
    marginal defense = (MIN ÷ team MIN) × team defensive possessions × (1.08 × league PPP − DRtg ÷ 100)
    marginal points per win = 0.32 × league points per game × (team pace ÷ league pace)
    OWS = marginal offense ÷ marginal points per win, DWS the same with marginal defense, WS = OWS + DWS

Points produced and offensive possessions use the team's totals in that game (Oliver's qAST, team
play% and offensive rebound weight); the defensive rating uses the player's stops (steals, blocks,
defensive rebounds and a minutes share of the team's forced misses and turnovers) against the
team's defensive rating in that game. A team's win shares add up to about its wins.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import report as R

COLS = ["ows", "dws"]


def _d(a, b):
    """a / b, 0 where b is 0."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    return np.divide(a, b, out=np.zeros(np.broadcast(a, b).shape), where=b != 0)


def player_games(season: str) -> pd.DataFrame:
    """One row per player per game played: game_code, team_code, player_id, ows, dws."""
    pb = R.load("player_boxscores", season)
    tb = R.load("team_boxscores", season)
    ta = R.load("team_advanced", season)[["game_code", "team_code", "poss", "pace"]]
    if pb.empty or tb.empty:
        return pd.DataFrame(columns=["game_code", "team_code", "player_id"] + COLS)
    pb = pb[pb["minutes"] > 0].copy()
    t = tb.merge(ta, on=["game_code", "team_code"], how="left")
    t["fgm"], t["fga"] = t["fg2m"] + t["fg3m"], t["fg2a"] + t["fg3a"]
    keep = ["game_code", "team_code", "minutes", "pts", "fgm", "fga", "fg3m", "ftm", "fta", "oreb", "dreb", "ast",
            "stl", "tov", "blk", "pf", "poss", "pace"]
    tm = t[keep].add_prefix("t_").rename(columns={"t_game_code": "game_code", "t_team_code": "team_code"})
    op = t[keep].add_prefix("o_").rename(columns={"o_game_code": "game_code", "o_team_code": "opp_code"})
    d = pb.merge(tm, on=["game_code", "team_code"]).merge(op, on=["game_code", "opp_code"])

    # league averages over the season
    lg_ppp = t["pts"].sum() / t["poss"].sum()
    lg_ppg = t["pts"].mean()
    lg_pace = t["pace"].mean()

    mp, pts, ftm, fta, ast, orb, tov = (d[c].astype(float) for c in ("minutes", "pts", "ftm", "fta", "ast", "oreb", "tov"))
    fgm = (d["fg2m"] + d["fg3m"]).astype(float)
    fga = (d["fg2a"] + d["fg3a"]).astype(float)
    fg3m = d["fg3m"].astype(float)
    T = {k: d["t_" + k].astype(float) for k in keep[2:]}
    O = {k: d["o_" + k].astype(float) for k in keep[2:]}

    # ---- offense: points produced and offensive possessions (Oliver)
    share = _d(mp, T["minutes"] / 5)
    q_ast = share * 1.14 * _d(T["ast"] - ast, T["fgm"]) + (
        _d(T["ast"] / T["minutes"] * mp * 5 - ast, T["fgm"] / T["minutes"] * mp * 5 - fgm) * (1 - share))
    ft_rate_team = 1 - (1 - _d(T["ftm"], T["fta"])) ** 2
    t_sc_poss = T["fgm"] + ft_rate_team * T["fta"] * 0.4
    t_orb_pct = _d(T["oreb"], T["oreb"] + O["dreb"])
    t_play = _d(t_sc_poss, T["fga"] + T["fta"] * 0.4 + T["tov"])
    t_orb_w = _d((1 - t_orb_pct) * t_play, (1 - t_orb_pct) * t_play + t_orb_pct * (1 - t_play))
    pts_fg = _d(pts - ftm, 2 * fga)
    fg_part = fgm * (1 - 0.5 * pts_fg * q_ast)
    ast_part = 0.5 * _d((T["pts"] - T["ftm"]) - (pts - ftm), 2 * (T["fga"] - fga)) * ast
    ft_part = (1 - (1 - _d(ftm, fta)) ** 2) * 0.4 * fta
    orb_part = orb * t_orb_w * t_play
    sc_scale = 1 - _d(T["oreb"], t_sc_poss) * t_orb_w * t_play
    sc_poss = (fg_part + ast_part + ft_part) * sc_scale + orb_part
    fgx_poss = (fga - fgm) * (1 - 1.07 * t_orb_pct)
    ftx_poss = (1 - _d(ftm, fta)) ** 2 * 0.4 * fta
    tot_poss = sc_poss + fgx_poss + ftx_poss + tov
    pprod_fg = 2 * (fgm + 0.5 * fg3m) * (1 - 0.5 * pts_fg * q_ast)
    pprod_ast = 2 * _d(T["fgm"] - fgm + 0.5 * (T["fg3m"] - fg3m), T["fgm"] - fgm) * ast_part
    pprod_orb = orb * t_orb_w * t_play * _d(T["pts"], t_sc_poss)
    pprod = (pprod_fg + pprod_ast + ftm) * sc_scale + pprod_orb
    marg_off = pprod - 0.92 * lg_ppp * tot_poss

    # ---- defense: individual defensive rating (Oliver)
    dor = _d(O["oreb"], O["oreb"] + T["dreb"])
    dfg = _d(O["fgm"], O["fga"])
    fmwt = _d(dfg * (1 - dor), dfg * (1 - dor) + (1 - dfg) * dor)
    stl, blk, drb, pf = (d[c].astype(float) for c in ("stl", "blk", "dreb", "pf"))
    stops1 = stl + blk * fmwt * (1 - 1.07 * dor) + drb * (1 - fmwt)
    stops2 = (_d(O["fga"] - O["fgm"] - T["blk"], T["minutes"]) * fmwt * (1 - 1.07 * dor)
              + _d(O["tov"] - T["stl"], T["minutes"])) * mp + _d(pf, T["pf"]) * 0.4 * O["fta"] * (1 - _d(O["ftm"], O["fta"])) ** 2
    stop_pct = _d((stops1 + stops2) * O["minutes"], T["poss"] * mp)
    t_drtg = 100 * _d(O["pts"], T["poss"])
    d_pts_sc = _d(O["pts"], O["fgm"] + (1 - (1 - _d(O["ftm"], O["fta"])) ** 2) * O["fta"] * 0.4)
    drtg = t_drtg + 0.2 * (100 * d_pts_sc * (1 - stop_pct) - t_drtg)
    marg_def = _d(mp, T["minutes"]) * O["poss"] * (1.08 * lg_ppp - drtg / 100)

    per_win = 0.32 * lg_ppg * _d(T["pace"], lg_pace)
    out = d[["game_code", "team_code", "player_id"]].copy()
    out["ows"] = _d(marg_off, per_win)
    out["dws"] = _d(marg_def, per_win)
    return out.reset_index(drop=True)
