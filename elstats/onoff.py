"""On/off swing: how much a team's net rating changes with a player on the court versus on the bench.

Built on the lineup stints (elstats/lineups.py). Per player per game we keep the points his team
scored and allowed and the possessions played while he was on the court; per team per game the
same over the whole game. The browser sums both over the selected games, so *off* = team − on, and

    ON NET  = 100 × (pts on − allowed on) ÷ poss on
    OFF NET = 100 × (pts off − allowed off) ÷ poss off
    SWING   = ON NET − OFF NET

Possessions are the average of the two sides' counts in each stint, as on the team pages' On / off tab.
"""
from __future__ import annotations

import pandas as pd

from . import lineups as LU

COLS = ["opts", "oopp", "oposs"]  # on court: points scored, allowed, possessions


def _poss(s: pd.DataFrame) -> pd.Series:
    return (s["poss"] + s["opp_poss"]) / 2


def player_games(season: str, stints: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(players, teams). players: one row per player per game he was on the court: game_code,
    team_code, player_id, opts, oopp, oposs. teams: one row per team per game: game_code,
    team_code, tpts, topp, tposs."""
    s = LU.stints(season) if stints is None else stints
    if s.empty:
        return (pd.DataFrame(columns=["game_code", "team_code", "player_id"] + COLS),
                pd.DataFrame(columns=["game_code", "team_code", "tpts", "topp", "tposs"]))
    s = s.assign(pp=_poss(s))
    long = s.melt(id_vars=["game_code", "team_code", "pts", "opp_pts", "pp"], value_vars=["p1", "p2", "p3", "p4", "p5"],
                  value_name="player_id")
    players = (long.groupby(["game_code", "team_code", "player_id"], as_index=False)
               .agg(opts=("pts", "sum"), oopp=("opp_pts", "sum"), oposs=("pp", "sum")))
    teams = (s.groupby(["game_code", "team_code"], as_index=False)
             .agg(tpts=("pts", "sum"), topp=("opp_pts", "sum"), tposs=("pp", "sum")))
    return players, teams
