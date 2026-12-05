"""Clutch stats: what players do in the last 5 minutes of close games, from the play-by-play.

*Clutch time* is the last 5 minutes of the fourth quarter and all of overtime, while the score is
within 5 points (the margin before each play counts). Per player per game we keep the seconds he
was on the court in clutch time, his shooting, rebounds, assists, steals, turnovers and blocks in
it, and his plus-minus over it. Who is on the court comes from the box score's starters and the
IN / OUT events, as for the lineups (elstats/lineups.py).

The player stats page and the player card sum these rows in the browser.
"""
from __future__ import annotations

import logging

import pandas as pd

from . import report as R

log = logging.getLogger("elstats")

CLUTCH_SECS = 300   # last 5 minutes
CLUTCH_MARGIN = 5   # score within 5
COLS = ["cmin", "cpts", "cfg2m", "cfg2a", "cfg3m", "cfg3a", "cftm", "cfta", "coreb", "cdreb", "cast", "cstl",
        "ctov", "cblk", "cpm"]
# play type -> the stats it adds to the player who made it
EVENTS = {
    "2FGM": {"cpts": 2, "cfg2m": 1, "cfg2a": 1}, "2FGA": {"cfg2a": 1},
    "3FGM": {"cpts": 3, "cfg3m": 1, "cfg3a": 1}, "3FGA": {"cfg3a": 1},
    "FTM": {"cpts": 1, "cftm": 1, "cfta": 1}, "FTA": {"cfta": 1},
    "O": {"coreb": 1}, "D": {"cdreb": 1}, "AS": {"cast": 1}, "ST": {"cstl": 1}, "TO": {"ctov": 1}, "FV": {"cblk": 1},
}
NOT_ON_COURT = {"CMT1", "CMT2", "CMTI", "CCH", "C", "B", "TOUT", "TOUT_TV"}


def _period_end(period: int) -> int:
    return 600 * min(period, 4) + 300 * max(0, period - 4)


def player_games(season: str) -> tuple[pd.DataFrame, set]:
    """One row per player per game with clutch time he was part of: game_code, team_code,
    player_id and COLS (cmin in minutes). Also the set of game codes that had any clutch time."""
    pbp = R.load("play_by_play", season)
    pb = R.load("player_boxscores", season)
    games = R.load("games", season).set_index("game_code")
    if pbp.empty or pb.empty:
        return pd.DataFrame(columns=["game_code", "team_code", "player_id"] + COLS), set()
    starters = pb[pb["is_starter"].astype(bool)].groupby(["game_code", "team_code"])["player_id"].apply(list).to_dict()
    out: dict[tuple, dict] = {}
    clutch_games: set = set()
    bad = 0

    def stat(code, team, pid):
        k = (code, team, pid)
        if k not in out:
            out[k] = dict.fromkeys(COLS, 0)
        return out[k]

    for code, ev in pbp.sort_values(["game_code", "event_num"]).groupby("game_code", sort=False):
        if code not in games.index:
            continue
        home, away = games.at[code, "home_code"], games.at[code, "away_code"]
        on = {home: set(starters.get((code, home), [])), away: set(starters.get((code, away), []))}
        if len(on[home]) != 5 or len(on[away]) != 5:
            bad += 1
            continue
        hs = as_ = 0       # running score
        last_t = 0         # time already accounted for
        period = 1

        def accrue(t):
            """Credit on-court players with the clutch seconds between last_t and t."""
            nonlocal last_t
            if t <= last_t:
                return
            if period >= 4 and abs(hs - as_) <= CLUTCH_MARGIN:
                start = max(last_t, _period_end(period) - CLUTCH_SECS)
                secs = t - start
                if secs > 0:
                    clutch_games.add(code)
                    for team in (home, away):
                        for pid in on[team]:
                            stat(code, team, pid)["cmin"] += secs / 60
            last_t = t

        for e in ev.itertuples(index=False):
            pt, team, pid = e.play_type, e.team_code, e.player_id
            if pd.notna(e.period) and int(e.period) != period:
                accrue(_period_end(period))
                period = int(e.period)
                last_t = max(last_t, _period_end(period - 1))
            t = int(e.seconds_elapsed) if pd.notna(e.seconds_elapsed) else last_t
            accrue(t)
            if pt == "EG":
                break
            if pt in ("IN", "OUT"):
                if team in on and isinstance(pid, str):
                    (on[team].add if pt == "IN" else on[team].discard)(pid)
                continue
            clutch = period >= 4 and t >= _period_end(period) - CLUTCH_SECS and abs(hs - as_) <= CLUTCH_MARGIN
            # a player who acts while missing from the five (a sub the scorer skipped) joins it
            if team in on and isinstance(pid, str) and pid not in on[team] and pt not in NOT_ON_COURT and len(on[team]) < 5:
                on[team].add(pid)
            if clutch:
                clutch_games.add(code)
                if team in on and isinstance(pid, str) and pt in EVENTS:
                    s = stat(code, team, pid)
                    for k, v in EVENTS[pt].items():
                        s[k] += v
            nh = int(e.home_score) if pd.notna(e.home_score) else hs
            na = int(e.away_score) if pd.notna(e.away_score) else as_
            if clutch and (nh > hs or na > as_):
                diff = (nh - hs) - (na - as_)  # home's net points on this play
                for t2, sign in ((home, 1), (away, -1)):
                    for p2 in on[t2]:
                        stat(code, t2, p2)["cpm"] += sign * diff
            hs, as_ = max(hs, nh), max(as_, na)
    if bad:
        log.info("%s clutch: %d game(s) without five starters a side skipped", season, bad)
    rows = [{"game_code": k[0], "team_code": k[1], "player_id": k[2], **v} for k, v in out.items()]
    df = pd.DataFrame(rows, columns=["game_code", "team_code", "player_id"] + COLS)
    return df, clutch_games
