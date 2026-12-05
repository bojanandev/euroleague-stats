"""Assisted and unassisted makes: which made field goals came off a teammate's pass, from the play-by-play.

The play-by-play logs an assist (AS) as its own event, normally right after the made shot and at the
same game clock, but now and then a few events later or entered after the fact with the shot's
time. So each AS goes to the latest made field goal (2FGM / 3FGM) of the same team, at most
``WINDOW`` seconds before it, that has no assist yet. An AS that finds none is an assist on a
shooting foul (the pass led to free throws) and leaves every field goal unassisted.

Per player per game we keep his assisted 2- and 3-point makes; unassisted = makes − assisted.
The player stats page (Creation view) and the player card sum these rows in the browser.
"""
from __future__ import annotations

import pandas as pd

from . import report as R

WINDOW = 5  # seconds between a make and the assist logged for it
COLS = ["a2m", "a3m"]
MADE = {"2FGM": "a2m", "3FGM": "a3m"}


def player_games(season: str) -> pd.DataFrame:
    """One row per player per game with any assisted make: game_code, team_code, player_id, a2m, a3m."""
    pbp = R.load("play_by_play", season)
    cols = ["game_code", "team_code", "player_id"] + COLS
    if pbp.empty:
        return pd.DataFrame(columns=cols)
    out: dict[tuple, dict] = {}
    pbp = pbp[pbp["play_type"].isin(set(MADE) | {"AS"})]
    for code, ev in pbp.sort_values(["game_code", "event_num"]).groupby("game_code", sort=False):
        makes = []  # [team, seconds, player, column, assisted]
        for e in ev.itertuples(index=False):
            t = int(e.seconds_elapsed) if pd.notna(e.seconds_elapsed) else None
            if e.play_type in MADE:
                if isinstance(e.player_id, str) and t is not None:
                    makes.append([e.team_code, t, e.player_id, MADE[e.play_type], False])
                continue
            if t is None:
                continue
            best = None
            for m in makes:
                if m[0] == e.team_code and not m[4] and 0 <= t - m[1] <= WINDOW and (best is None or m[1] >= best[1]):
                    best = m
            if best is not None:
                best[4] = True
                k = (code, best[0], best[2])
                out.setdefault(k, dict.fromkeys(COLS, 0))[best[3]] += 1
    rows = [{"game_code": k[0], "team_code": k[1], "player_id": k[2], **v} for k, v in out.items()]
    return pd.DataFrame(rows, columns=cols)
