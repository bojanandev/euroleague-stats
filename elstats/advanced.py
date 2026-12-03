"""Advanced stats derived from the box scores.

All formulas are the standard box-score estimates (Dean Oliver / Basketball-Reference
style), adapted to 40-minute games. Definitions are in docs/ADVANCED_STATS.md.

Tables produced (per season):
  team_advanced    one row per team per game: possessions, pace, ratings, four factors
  player_advanced  one row per player per game: usage, TS%, eFG%, rebound/assist/steal/block %
  team_form        one row per team per game: season-to-date and last-5-games ratings
  player_season    one row per player per team per season phase: totals, averages, advanced
"""
from __future__ import annotations

import numpy as np
import pandas as pd

FT_WEIGHT = 0.44  # share of free-throw attempts that end a possession
FORM_WINDOW = 5   # games in the "last N" rolling form


def _div(a, b):
    """Safe division: NaN where the denominator is 0 or missing."""
    a = pd.to_numeric(a, errors="coerce").astype(float)
    b = pd.to_numeric(b, errors="coerce").astype(float)
    return a / b.where(b != 0)


def _add_shooting(df: pd.DataFrame) -> pd.DataFrame:
    df["fgm"] = df["fg2m"] + df["fg3m"]
    df["fga"] = df["fg2a"] + df["fg3a"]
    return df


def possessions(fga, fta, oreb, tov):
    return fga + FT_WEIGHT * fta - oreb + tov


def _team_metrics(d: pd.DataFrame, prefix_opp: str = "opp_") -> pd.DataFrame:
    """Rating / four-factor columns from (possibly aggregated) team + opponent totals.

    Expects columns: pts, fgm, fga, fg3m, fg3a, ftm, fta, oreb, dreb, ast, tov, stl, blk,
    the same with ``opp_`` prefix, plus ``poss`` (game possessions) and ``minutes``.
    """
    o = prefix_opp
    out = pd.DataFrame(index=d.index)
    out["pace"] = _div(d["poss"] * 40, d["minutes"] / 5)
    out["ortg"] = 100 * _div(d["pts"], d["poss"])
    out["drtg"] = 100 * _div(d[f"{o}pts"], d["poss"])
    out["net_rtg"] = out["ortg"] - out["drtg"]
    # four factors, own and allowed
    for side, p in (("", ""), ("opp_", o)):
        out[f"{side}efg_pct"] = _div(d[f"{p}fgm"] + 0.5 * d[f"{p}fg3m"], d[f"{p}fga"])
        out[f"{side}tov_pct"] = _div(d[f"{p}tov"], possessions(d[f"{p}fga"], d[f"{p}fta"], d[f"{p}oreb"], d[f"{p}tov"]))
        out[f"{side}ft_rate"] = _div(d[f"{p}fta"], d[f"{p}fga"])
    out["oreb_pct"] = _div(d["oreb"], d["oreb"] + d[f"{o}dreb"])
    out["dreb_pct"] = _div(d["dreb"], d["dreb"] + d[f"{o}oreb"])
    out["ts_pct"] = _div(d["pts"], 2 * (d["fga"] + FT_WEIGHT * d["fta"]))
    out["fg3a_rate"] = _div(d["fg3a"], d["fga"])
    out["ast_rate"] = _div(d["ast"], d["fgm"])  # share of made field goals assisted
    out["fg2_pct"] = _div(d["fg2m"], d["fg2a"])
    out["fg3_pct"] = _div(d["fg3m"], d["fg3a"])
    out["ft_pct"] = _div(d["ftm"], d["fta"])
    return out


TEAM_SUM_COLS = ["pts", "fgm", "fga", "fg2m", "fg2a", "fg3m", "fg3a", "ftm", "fta",
                 "oreb", "dreb", "reb", "ast", "stl", "tov", "blk", "pf", "pir"]


def team_advanced(team_box: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    if team_box.empty:
        return pd.DataFrame()
    t = _add_shooting(team_box.drop(columns=["opp_pts"], errors="ignore"))
    t["team_poss"] = possessions(t["fga"], t["fta"], t["oreb"], t["tov"])
    opp = t[["season", "game_code", "team_code"] + TEAM_SUM_COLS + ["team_poss"]].rename(
        columns={c: f"opp_{c}" for c in TEAM_SUM_COLS + ["team_poss", "team_code"]}
    )
    d = t.merge(opp, left_on=["season", "game_code", "opp_code"],
                right_on=["season", "game_code", "opp_team_code"], how="left").drop(columns="opp_team_code")
    # game possessions: average of both teams' estimates (they differ by a few)
    d["poss"] = (d["team_poss"] + d["opp_team_poss"]) / 2
    m = _team_metrics(d)
    when = games[["season", "game_code", "utc_date"]]
    keep = ["season", "game_code", "phase", "round", "team_code", "opp_code", "is_home", "won",
            "minutes", "poss", "pts", "opp_pts"]
    out = pd.concat([d[keep], m], axis=1).merge(when, on=["season", "game_code"], how="left")
    return out.sort_values(["season", "utc_date", "game_code", "team_code"]).reset_index(drop=True)


def player_advanced(player_box: pd.DataFrame, team_box: pd.DataFrame, team_adv: pd.DataFrame) -> pd.DataFrame:
    if player_box.empty:
        return pd.DataFrame()
    p = _add_shooting(player_box.copy())
    t = _add_shooting(team_box.copy())
    tcols = ["minutes", "fgm", "fga", "fg2a", "fta", "tov", "oreb", "dreb"]
    tm = t[["season", "game_code", "team_code"] + tcols].rename(columns={c: f"tm_{c}" for c in tcols})
    op = t[["season", "game_code", "team_code", "fg2a", "oreb", "dreb"]].rename(
        columns={"team_code": "opp_code", "fg2a": "op_fg2a", "oreb": "op_oreb", "dreb": "op_dreb"})
    d = (p.merge(tm, on=["season", "game_code", "team_code"], how="left")
          .merge(op, on=["season", "game_code", "opp_code"], how="left")
          .merge(team_adv[["season", "game_code", "team_code", "poss"]],
                 on=["season", "game_code", "team_code"], how="left"))
    share = _div(d["minutes"], d["tm_minutes"] / 5)  # fraction of the game on court
    d["usage_poss"] = d["fga"] + FT_WEIGHT * d["fta"] + d["tov"]
    d["team_usage_poss_on"] = (d["tm_fga"] + FT_WEIGHT * d["tm_fta"] + d["tm_tov"]) * share
    out = d[["season", "game_code", "phase", "round", "team_code", "opp_code", "is_home",
             "player_id", "player_name", "is_starter", "minutes", "pts", "reb", "ast", "pir",
             "plus_minus", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "tov",
             "usage_poss", "team_usage_poss_on"]].copy()
    out["usg_pct"] = 100 * _div(d["usage_poss"], d["team_usage_poss_on"])
    out["ts_pct"] = _div(d["pts"], 2 * (d["fga"] + FT_WEIGHT * d["fta"]))
    out["efg_pct"] = _div(d["fgm"] + 0.5 * d["fg3m"], d["fga"])
    out["ast_pct"] = 100 * _div(d["ast"], share * d["tm_fgm"] - d["fgm"])
    out["tov_pct"] = 100 * _div(d["tov"], d["usage_poss"])
    out["oreb_pct"] = 100 * _div(d["oreb"], share * (d["tm_oreb"] + d["op_dreb"]))
    out["dreb_pct"] = 100 * _div(d["dreb"], share * (d["tm_dreb"] + d["op_oreb"]))
    out["stl_pct"] = 100 * _div(d["stl"], share * d["poss"])
    out["blk_pct"] = 100 * _div(d["blk"], share * d["op_fg2a"])
    out["pts_per40"] = 40 * _div(d["pts"], d["minutes"])
    # players who did not play get NaN rates rather than 0s
    rate_cols = [c for c in out.columns if c.endswith(("_pct", "_per40"))]
    out.loc[~(d["minutes"] > 0), rate_cols] = np.nan
    return out.reset_index(drop=True)


def _cumulative_team(d: pd.DataFrame, window: int | None) -> pd.DataFrame:
    """Season-to-date (window=None) or rolling-window sums, per team, in date order."""
    cols = ["minutes", "poss"] + TEAM_SUM_COLS + [f"opp_{c}" for c in TEAM_SUM_COLS]
    g = d.groupby(["season", "team_code"], sort=False)[cols]
    s = g.cumsum() if window is None else g.rolling(window, min_periods=1).sum().reset_index(level=[0, 1], drop=True)
    return s.loc[d.index]


def team_form(team_box: pd.DataFrame, team_adv: pd.DataFrame) -> pd.DataFrame:
    """Per team-game: ratings using all games so far this season and the last FORM_WINDOW games."""
    if team_adv.empty:
        return pd.DataFrame()
    t = _add_shooting(team_box.copy())[["season", "game_code", "team_code"] + TEAM_SUM_COLS]
    opp = t.rename(columns={c: f"opp_{c}" for c in TEAM_SUM_COLS + ["team_code"]})
    d = (team_adv[["season", "game_code", "phase", "round", "utc_date", "team_code", "opp_code",
                   "won", "minutes", "poss"]]
         .merge(t, on=["season", "game_code", "team_code"])
         .merge(opp, left_on=["season", "game_code", "opp_code"], right_on=["season", "game_code", "opp_team_code"])
         .drop(columns="opp_team_code")
         .sort_values(["season", "utc_date", "game_code"]).reset_index(drop=True))
    out = d[["season", "game_code", "phase", "round", "utc_date", "team_code", "opp_code", "won"]].copy()
    grp = d.groupby(["season", "team_code"], sort=False)
    out["games_to_date"] = grp.cumcount() + 1
    out["wins_to_date"] = grp["won"].cumsum()
    out[f"wins_last{FORM_WINDOW}"] = (
        grp["won"].rolling(FORM_WINDOW, min_periods=1).sum().reset_index(level=[0, 1], drop=True).loc[d.index]
    )
    for label, window in (("std", None), (f"last{FORM_WINDOW}", FORM_WINDOW)):
        sums = _cumulative_team(d, window)
        m = _team_metrics(sums)
        pick = ["pace", "ortg", "drtg", "net_rtg", "efg_pct", "opp_efg_pct", "tov_pct", "opp_tov_pct",
                "oreb_pct", "dreb_pct", "ft_rate", "opp_ft_rate", "ts_pct", "fg3a_rate", "fg3_pct"]
        for c in pick:
            out[f"{c}_{label}"] = m[c]
    return out


PLAYER_SUM_COLS = ["minutes", "pts", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "reb", "ast",
                   "tov", "pir", "plus_minus", "usage_poss", "team_usage_poss_on"]


def player_totals(player_adv: pd.DataFrame, by: list[str] | None = None) -> pd.DataFrame:
    """Aggregate any slice of ``player_advanced`` (e.g. rounds 1-10) into totals and rates."""
    by = by or ["season", "phase_group", "team_code", "player_id"]
    d = player_adv[player_adv["minutes"] > 0].copy()
    if "phase_group" in by and "phase_group" not in d:
        d["phase_group"] = np.where(d["phase"] == "RS", "RS", "POST")  # play-in, playoffs, Final Four
    agg = d.groupby(by, dropna=False).agg(
        player_name=("player_name", "last"),
        games=("game_code", "nunique"),
        starts=("is_starter", "sum"),
        **{c: (c, "sum") for c in PLAYER_SUM_COLS},
    ).reset_index()
    for c in ["minutes", "pts", "reb", "ast", "pir", "plus_minus"]:
        agg[f"{c}_pg"] = _div(agg[c], agg["games"])
    agg["usg_pct"] = 100 * _div(agg["usage_poss"], agg["team_usage_poss_on"])
    agg["ts_pct"] = _div(agg["pts"], 2 * (agg["fga"] + FT_WEIGHT * agg["fta"]))
    agg["efg_pct"] = _div(agg["fgm"] + 0.5 * agg["fg3m"], agg["fga"])
    agg["fg3_pct"] = _div(agg["fg3m"], agg["fg3a"])
    agg["ft_pct"] = _div(agg["ftm"], agg["fta"])
    agg["pts_per40"] = 40 * _div(agg["pts"], agg["minutes"])
    agg["tov_pct"] = 100 * _div(agg["tov"], agg["usage_poss"])
    return agg


def build(tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Compute all advanced tables from one season's base tables."""
    ta = team_advanced(tables["team_boxscores"], tables["games"])
    if ta.empty:
        empty = pd.DataFrame()
        return {"team_advanced": empty, "player_advanced": empty, "team_form": empty, "player_season": empty}
    pa = player_advanced(tables["player_boxscores"], tables["team_boxscores"], ta)
    return {
        "team_advanced": ta,
        "player_advanced": pa,
        "team_form": team_form(tables["team_boxscores"], ta),
        "player_season": player_totals(pa),
    }
