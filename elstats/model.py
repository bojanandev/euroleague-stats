"""Game model shared by the predictions and simulation pages.

For every team it builds a profile from the games played before a cut-off date: recency-weighted
totals (each game counts half as much as one ``HALF_LIFE`` games newer), topped up early in a
season with the team's previous-season profile, worth ``PRIOR_GAMES`` games. From the totals come
the ratings (ORTG, DRTG, pace) and the four factors on offense and defense (eFG%, TOV%, OREB%, FT
rate) plus 3PA rate.

A game's expected points per 100 possessions for each side blend two estimates:

- ratings: own ORTG + opponent DRTG − league ORTG;
- style matchup: own offensive four factors against what the opponent allows, each as own +
  allowed − league, turned into points per 100 with a regression fitted on every team game.

The home side gains ``HOME_EDGE`` points per 100 (half on each end), pace is own + opponent −
league, and the margin is treated as normal with standard deviation ``MARGIN_SD`` to give a win
chance. The constants were fitted by predicting every 2023-24 to 2026-27 game from the games
before it (see ``backtest``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import report as R

HALF_LIFE = 20       # games
PRIOR_GAMES = 20     # previous season's weight at the start of a season, in games
STYLE_WEIGHT = 0.5   # share of the style-matchup estimate in the blend
HOME_EDGE = 4.6      # points per 100 possessions
MARGIN_SD = 11.7     # points

COLS = ["min", "poss", "pts", "fg2m", "fg2a", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "tov",
        "ast", "stl", "blk", "pf"]
FACTORS = {  # key: (label, higher is better for the offense)
    "efg": ("shooting (eFG%)", True),
    "tov": ("ball security (TOV%)", False),
    "oreb": ("offensive rebounding (OREB%)", True),
    "ftr": ("getting to the line (FT rate)", True),
}


def team_games(seasons: list[str]) -> pd.DataFrame:
    """One row per team per played game with own (no prefix) and opponent (o_) totals."""
    tb = R.load("team_boxscores", seasons[0]) if len(seasons) == 1 else pd.concat(
        [R.load("team_boxscores", s) for s in seasons], ignore_index=True)
    ta = pd.concat([R.load("team_advanced", s)[["season", "game_code", "team_code", "poss", "utc_date"]]
                    for s in seasons], ignore_index=True)
    tb = tb.assign(min=tb["minutes"] / 5)
    own = tb[["season", "game_code", "phase", "round", "team_code", "opp_code", "is_home", "won"] + COLS[:1] + COLS[2:]]
    opp = tb[["season", "game_code", "team_code"] + COLS[2:]].rename(
        columns={c: f"o_{c}" for c in COLS[2:]} | {"team_code": "opp_code"})
    d = own.merge(opp, on=["season", "game_code", "opp_code"]).merge(ta, on=["season", "game_code", "team_code"])
    d["utc_date"] = pd.to_datetime(d["utc_date"], utc=True)
    return d.sort_values(["utc_date", "game_code", "team_code"]).reset_index(drop=True)


SUMS = COLS + [f"o_{c}" for c in COLS[2:]]


def rates(t: pd.Series | dict) -> dict:
    """Ratings and four factors from (weighted) totals."""
    g = lambda k: float(t[k])
    fga, ofga = g("fg2a") + g("fg3a"), g("o_fg2a") + g("o_fg3a")
    p = g("poss") or float("nan")
    return {
        "ortg": 100 * g("pts") / p, "drtg": 100 * g("o_pts") / p, "pace": 40 * p / g("min"),
        "efg": (g("fg2m") + 1.5 * g("fg3m")) / fga, "o_efg": (g("o_fg2m") + 1.5 * g("o_fg3m")) / ofga,
        "tov": g("tov") / p, "o_tov": g("o_tov") / p,
        "oreb": g("oreb") / (g("oreb") + g("o_dreb")), "o_oreb": g("o_oreb") / (g("o_oreb") + g("dreb")),
        "ftr": g("fta") / fga, "o_ftr": g("o_fta") / ofga,
        "f3r": g("fg3a") / fga, "o_f3r": g("o_fg3a") / ofga,
        "fg2": g("fg2m") / g("fg2a"), "fg3": g("fg3m") / g("fg3a"), "ft": g("ftm") / max(g("fta"), 1),
        "o_fg2": g("o_fg2m") / g("o_fg2a"), "o_fg3": g("o_fg3m") / g("o_fg3a"),
    }


@dataclass
class Profiles:
    teams: dict[str, dict]    # code -> rates (+ "games", "w", "l")
    league: dict              # league rates over the same games
    totals: dict[str, pd.Series]


def weighted_totals(d: pd.DataFrame) -> pd.DataFrame:
    """Recency-weighted sums per team (rows must be one team's games or many, in date order)."""
    d = d.copy()
    age = d.groupby("team_code").cumcount(ascending=False)
    d["_w"] = 0.5 ** (age / HALF_LIFE)
    tot = d[SUMS].mul(d["_w"], axis=0).groupby(d["team_code"]).sum()
    tot["_w"] = d.groupby("team_code")["_w"].sum()
    return tot


def profiles(games: pd.DataFrame, season: str, before: pd.Timestamp) -> Profiles:
    """Team profiles for ``season`` from its games before ``before`` (plus last season as a prior)."""
    cur = games[(games["season"] == season) & (games["utc_date"] < before)]
    prev_season = f"E{int(season[1:]) - 1}"
    prev = games[games["season"] == prev_season]
    tot = weighted_totals(cur) if len(cur) else pd.DataFrame(columns=SUMS + ["_w"])
    ptot = weighted_totals(prev) if len(prev) else pd.DataFrame(columns=SUMS + ["_w"])
    n_games = cur.groupby("team_code").size()
    teams = set(games.loc[games["season"] == season, "team_code"])
    out_tot = {}
    for t in teams:
        row = tot.loc[t] if t in tot.index else pd.Series(0.0, index=SUMS + ["_w"])
        n = int(n_games.get(t, 0))
        k = PRIOR_GAMES * max(0.0, 1 - n / 60)  # the prior fades out over a 60-game season
        if t in ptot.index and k > 0:
            pr = ptot.loc[t]
            row = row + pr * (k / pr["_w"])
        elif k > 0 or row["_w"] == 0:  # new team: league average as prior
            lg_t = (ptot if len(ptot) else tot)[SUMS].sum()
            lg_w = (ptot if len(ptot) else tot)["_w"].sum()
            if lg_w:
                row = row + pd.concat([lg_t * (max(k, 1) / lg_w), pd.Series({"_w": max(k, 1)})])
        out_tot[t] = row
    league_tot = sum(out_tot.values())
    lg = rates(league_tot)
    res = {}
    for t, row in out_tot.items():
        r = rates(row)
        played = cur[cur["team_code"] == t]
        r.update(games=len(played), w=int(played["won"].sum()), l=int(len(played) - played["won"].sum()))
        last5 = played.tail(5)
        r["form"] = "".join("W" if w else "L" for w in last5["won"])
        if len(last5):
            p5 = last5["poss"].sum()
            r["net5"] = 100 * (last5["pts"].sum() - last5["o_pts"].sum()) / p5
        res[t] = r
    return Profiles(res, lg, out_tot)


# Points per 100 possessions from the four factors, fitted on every team game 2023-24 to 2026-27
# (see fit_style): ORTG ≈ a + b·eFG + c·TOV + d·OREB + e·FTR.
STYLE = {"a": 34.9, "efg": 143.8, "tov": -138.2, "oreb": 62.0, "ftr": 16.5}


def fit_style(games: pd.DataFrame) -> dict:
    d = games
    fga = d["fg2a"] + d["fg3a"]
    X = np.column_stack([np.ones(len(d)), (d["fg2m"] + 1.5 * d["fg3m"]) / fga, d["tov"] / d["poss"],
                         d["oreb"] / (d["oreb"] + d["o_dreb"]), d["fta"] / fga])
    y = 100 * d["pts"] / d["poss"]
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return dict(zip(["a", "efg", "tov", "oreb", "ftr"], [round(float(c), 1) for c in coef]))


@dataclass
class Matchup:
    home: str
    away: str
    pace: float
    ortg: dict          # side -> expected points per 100
    pts: dict           # side -> expected points
    margin: float       # home minus away
    p_home: float
    factors: dict       # side -> {factor: (expected value, contribution to ORTG vs league)}


def expected_factors(o: dict, d: dict, lg: dict) -> dict:
    return {
        "efg": o["efg"] + d["o_efg"] - lg["efg"],
        "tov": o["tov"] + d["o_tov"] - lg["tov"],
        "oreb": o["oreb"] + d["o_oreb"] - lg["oreb"],
        "ftr": o["ftr"] + d["o_ftr"] - lg["ftr"],
        "f3r": o["f3r"] + d["o_f3r"] - lg["f3r"],
    }


def matchup(p: Profiles, home: str, away: str, neutral: bool = False) -> Matchup:
    lg = p.league
    T = p.teams
    pace = T[home]["pace"] + T[away]["pace"] - lg["pace"]
    ortg, pts, facs = {}, {}, {}
    for side, o, d in (("home", home, away), ("away", away, home)):
        rt = T[o]["ortg"] + T[d]["drtg"] - lg["ortg"]
        f = expected_factors(T[o], T[d], lg)
        contrib = {k: STYLE[k] * (f[k] - lg[k]) for k in FACTORS}
        st = lg["ortg"] + sum(contrib.values())  # the league ORTG moved by each factor's edge
        x = (1 - STYLE_WEIGHT) * rt + STYLE_WEIGHT * st
        if not neutral:
            x += HOME_EDGE / 2 if side == "home" else -HOME_EDGE / 2
        ortg[side] = x
        pts[side] = x * pace / 100
        facs[side] = {k: (f[k], contrib.get(k, 0.0)) for k in f}
    margin = pts["home"] - pts["away"]
    p_home = 0.5 * (1 + math.erf(margin / (MARGIN_SD * math.sqrt(2))))
    return Matchup(home, away, pace, ortg, pts, margin, p_home, facs)


def backtest(seasons: list[str], first_games: int = 0) -> pd.DataFrame:
    """Predict every played game of ``seasons`` from the games before its date."""
    games = team_games(sorted(set(seasons) | {f"E{int(s[1:]) - 1}" for s in seasons} & set(R.available_seasons())))
    rows = []
    for season in seasons:
        g = R.load("games", season)
        g = g[g["played"]].copy()
        g["utc_date"] = pd.to_datetime(g["utc_date"], utc=True)
        g["day"] = g["utc_date"].dt.floor("D")
        for day, gd in g.groupby("day"):
            prof = profiles(games, season, day)
            for r in gd.itertuples():
                if r.home_code not in prof.teams or r.away_code not in prof.teams:
                    continue
                m = matchup(prof, r.home_code, r.away_code, bool(r.is_neutral_venue))
                rows.append({"season": season, "phase": r.phase, "round": int(r.round), "game_code": r.game_code,
                             "home": r.home_code, "away": r.away_code, "p_home": m.p_home, "margin": m.margin,
                             "pts_home": m.pts["home"], "pts_away": m.pts["away"],
                             "actual": int(r.home_score) - int(r.away_score),
                             "home_score": int(r.home_score), "away_score": int(r.away_score),
                             "games_before": min(prof.teams[r.home_code]["games"], prof.teams[r.away_code]["games"])})
    out = pd.DataFrame(rows)
    if len(out):
        out["hit"] = (out["p_home"] >= 0.5) == (out["actual"] > 0)
    return out


def upcoming(season: str) -> pd.DataFrame:
    """The next round's unplayed games (earliest phase and round with a game still to play)."""
    g = R.load("games", season)
    todo = g[~g["played"] & g["home_code"].notna() & g["away_code"].notna()].copy()
    if todo.empty:
        return todo
    todo["utc_date"] = pd.to_datetime(todo["utc_date"], utc=True)
    first = todo.sort_values("utc_date").iloc[0]
    out = todo[(todo["phase"] == first["phase"]) & (todo["round"] == first["round"])]
    return out.sort_values(["utc_date", "game_code"])


def cutoff(games: pd.DataFrame) -> pd.Timestamp:
    """Profiles for a round use the games before its first day."""
    return pd.to_datetime(games["utc_date"], utc=True).min().floor("D")
