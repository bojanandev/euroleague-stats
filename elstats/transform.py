"""Turn raw API JSON into tidy pandas DataFrames.

Each ``*_table`` function takes the raw JSON of one feed (plus the identifying
season / game code) and returns a DataFrame with snake_case columns. Column
meanings are documented in docs/DATA_DICTIONARY.md.
"""
from __future__ import annotations

import pandas as pd

PBP_PERIOD_KEYS = ["FirstQuarter", "SecondQuarter", "ThirdQuarter", "ForthQuarter", "ExtraTime"]
QUARTER_SECONDS = 600
OT_SECONDS = 300
LATE_ENTRY_SECONDS = 5


def _s(v):
    """Strip the fixed-width padding the live feeds put on codes and ids."""
    return v.strip() if isinstance(v, str) else v


def _none_if_blank(v):
    v = _s(v)
    return v if v not in ("", None) else None


def minutes_to_float(v) -> float | None:
    """'33:21' -> 33.35; 'DNP' / None -> None."""
    if not isinstance(v, str) or ":" not in v:
        return None
    m, s = v.split(":", 1)
    try:
        return round(int(m) + int(s) / 60, 4)
    except ValueError:
        return None


def clock_to_seconds(v) -> int | None:
    if not isinstance(v, str) or ":" not in v:
        return None
    m, s = v.split(":", 1)
    try:
        return int(m) * 60 + int(s)
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Schedule / results
# --------------------------------------------------------------------------
def games_table(raw: dict) -> pd.DataFrame:
    rows = []
    for g in raw["data"]:
        row = {
            "season": g["season"]["code"],
            "game_code": g["gameCode"],
            "game_id": g["identifier"],
            "phase": g["phaseType"]["code"],
            "phase_name": g["phaseType"]["name"],
            "round": g["round"],
            "round_name": g["roundName"],
            "played": bool(g["played"]),
            "game_status": g.get("gameStatus"),
            "utc_date": pd.to_datetime(g.get("utcDate"), utc=True),
            "local_date": pd.to_datetime(g.get("localDate")),
            "venue_code": (g.get("venue") or {}).get("code"),
            "venue_name": (g.get("venue") or {}).get("name"),
            "is_neutral_venue": bool(g.get("isNeutralVenue")),
            "attendance": g.get("audience") or None,
            "referees": ", ".join(
                r["name"] if isinstance(r, dict) and "name" in r else str(r)
                for r in (g.get(f"referee{i}") for i in range(1, 5))
                if r
            )
            or None,
        }
        for side, key in (("home", "local"), ("away", "road")):
            t = g[key]
            p = t.get("partials") or {}
            extra = p.get("extraPeriods") or {}
            row[f"{side}_code"] = t["club"]["code"]
            row[f"{side}_name"] = t["club"]["name"]
            row[f"{side}_score"] = t["score"] if g["played"] else None
            for q in range(1, 5):
                row[f"{side}_q{q}"] = p.get(f"partials{q}") if g["played"] else None
            row[f"{side}_ot"] = sum(v or 0 for v in extra.values()) if g["played"] else None
            row["ot_periods"] = len(extra)
        if g["played"]:
            row["winner_code"] = (
                row["home_code"] if row["home_score"] > row["away_score"] else row["away_code"]
            )
        else:
            row["winner_code"] = None
        rows.append(row)
    df = pd.DataFrame(rows)
    if not df.empty:
        df["attendance"] = df["attendance"].astype("Int64")
        df = df.sort_values(["season", "game_code"]).reset_index(drop=True)
    return df


# --------------------------------------------------------------------------
# Box scores
# --------------------------------------------------------------------------
STAT_COLS = {
    "Points": "pts",
    "FieldGoalsMade2": "fg2m",
    "FieldGoalsAttempted2": "fg2a",
    "FieldGoalsMade3": "fg3m",
    "FieldGoalsAttempted3": "fg3a",
    "FreeThrowsMade": "ftm",
    "FreeThrowsAttempted": "fta",
    "OffensiveRebounds": "oreb",
    "DefensiveRebounds": "dreb",
    "TotalRebounds": "reb",
    "Assistances": "ast",
    "Steals": "stl",
    "Turnovers": "tov",
    "BlocksFavour": "blk",
    "BlocksAgainst": "blk_against",
    "FoulsCommited": "pf",
    "FoulsReceived": "fouls_drawn",
    "Valuation": "pir",
}


def _team_code_of(team_stats: dict) -> str | None:
    for p in team_stats.get("PlayersStats", []):
        if _s(p.get("Team")):
            return _s(p["Team"])
    tmr = team_stats.get("tmr") or {}
    return _none_if_blank(tmr.get("Team"))


def boxscore_tables(raw: dict, season: str, game_code: int, home_code: str | None = None):
    """Return (player_boxscores, team_boxscores) DataFrames for one game."""
    stats = raw.get("Stats") or []
    codes = [_team_code_of(t) for t in stats]
    by_q = {_s(q["Team"]): q for q in raw.get("ByQuarter") or []}

    players, teams = [], []
    for i, t in enumerate(stats):
        code = codes[i]
        opp = codes[1 - i] if len(codes) == 2 else None
        is_home = (code == home_code) if home_code else (i == 0)
        for p in t.get("PlayersStats", []):
            pid = _none_if_blank(p.get("Player_ID"))
            if pid is None:
                continue
            row = {
                "season": season,
                "game_code": game_code,
                "team_code": code,
                "opp_code": opp,
                "is_home": is_home,
                "player_id": pid,
                "player_name": _s(p.get("Player")),
                "dorsal": _none_if_blank(p.get("Dorsal")),
                "is_starter": bool(p.get("IsStarter")),
                "minutes": minutes_to_float(p.get("Minutes")),
                "did_play": minutes_to_float(p.get("Minutes")) is not None,
            }
            for src, dst in STAT_COLS.items():
                row[dst] = p.get(src)
            row["plus_minus"] = p.get("Plusminus")
            players.append(row)

        tot = t.get("totr") or {}
        tmr = t.get("tmr") or {}
        q = by_q.get(_s(t.get("Team")), {})
        trow = {
            "season": season,
            "game_code": game_code,
            "team_code": code,
            "team_name": _s(t.get("Team")),
            "opp_code": opp,
            "is_home": is_home,
            "coach": _s(t.get("Coach")),
            "minutes": minutes_to_float(tot.get("Minutes")),
        }
        for src, dst in STAT_COLS.items():
            trow[dst] = tot.get(src)
        # "Team" rebounds/turnovers not credited to a player
        trow["team_oreb"] = tmr.get("OffensiveRebounds")
        trow["team_dreb"] = tmr.get("DefensiveRebounds")
        trow["team_tov"] = tmr.get("Turnovers")
        for k in range(1, 5):
            trow[f"pts_q{k}"] = q.get(f"Quarter{k}")
        extra = [v for key, v in q.items() if key.startswith("Extra") and v is not None]
        trow["pts_ot"] = sum(extra) if extra else 0
        teams.append(trow)

    pdf, tdf = pd.DataFrame(players), pd.DataFrame(teams)
    if not tdf.empty and len(tdf) == 2:
        tdf["opp_pts"] = tdf["pts"].iloc[::-1].to_numpy()
        tdf["won"] = tdf["pts"] > tdf["opp_pts"]
    return pdf, tdf


# --------------------------------------------------------------------------
# Play-by-play
# --------------------------------------------------------------------------
def _period_start(period: int) -> int:
    if period <= 4:
        return (period - 1) * QUARTER_SECONDS
    return 4 * QUARTER_SECONDS + (period - 5) * OT_SECONDS


def pbp_table(raw: dict, season: str, game_code: int, home_code: str | None = None) -> pd.DataFrame:
    code_a = _s(raw.get("CodeTeamA"))
    a_is_home = True if home_code is None else (code_a == home_code)
    rows = []
    for key in PBP_PERIOD_KEYS:
        period = PBP_PERIOD_KEYS.index(key) + 1  # ExtraTime -> 5 (first OT)
        ot_begins = 0
        for e in raw.get(key) or []:
            if key == "ExtraTime" and _s(e.get("PLAYTYPE")) == "BP":
                # every overtime period starts with a "Begin Period" event
                ot_begins += 1
                period = 4 + ot_begins
            plen = QUARTER_SECONDS if period <= 4 else OT_SECONDS
            remaining = clock_to_seconds(e.get("MARKERTIME"))
            if remaining is None:
                # period start/end markers often come without a clock
                ptype = _s(e.get("PLAYTYPE"))
                remaining = plen if ptype == "BP" else 0 if ptype in ("EP", "EG") else None
            elapsed = (
                _period_start(period) + plen - remaining if remaining is not None else None
            )
            pa, pb = e.get("POINTS_A"), e.get("POINTS_B")
            rows.append(
                {
                    "season": season,
                    "game_code": game_code,
                    "event_num": e.get("NUMBEROFPLAY"),
                    "period": period,
                    "minute": e.get("MINUTE"),
                    "clock": _none_if_blank(e.get("MARKERTIME")),
                    "seconds_elapsed": elapsed,
                    "play_type": _s(e.get("PLAYTYPE")),
                    "play_info": _s(e.get("PLAYINFO")),
                    "team_code": _none_if_blank(e.get("CODETEAM")),
                    "player_id": _none_if_blank(e.get("PLAYER_ID")),
                    "player_name": _none_if_blank(e.get("PLAYER")),
                    "dorsal": _none_if_blank(e.get("DORSAL")),
                    "home_score": pa if a_is_home else pb,
                    "away_score": pb if a_is_home else pa,
                    "comment": _none_if_blank(e.get("COMMENT")),
                }
            )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df.sort_values(["period", "event_num"], kind="stable").reset_index(drop=True)
    # Fill missing clocks with the previous event's value.
    df["seconds_elapsed"] = df["seconds_elapsed"].ffill().astype("Int64")
    # event_num is entry order, which is game order except that scorers sometimes
    # add a missed play minutes later. The clock itself jitters by a second or two,
    # so only events more than LATE_ENTRY_SECONDS behind the clock so far are moved
    # back to their clock position; everything else keeps entry order.
    run_max = df.groupby("period")["seconds_elapsed"].cummax()
    late = df["seconds_elapsed"] < run_max - LATE_ENTRY_SECONDS
    df["_key"] = run_max.where(~late, df["seconds_elapsed"])
    df["_late"] = late.astype(int)
    df = (df.sort_values(["period", "_key", "_late", "event_num"], kind="stable")
            .drop(columns=["_key", "_late"]).reset_index(drop=True))
    # Scores are only filled on scoring plays: carry them forward (they never go down).
    for col in ("home_score", "away_score"):
        df[col] = df[col].ffill().fillna(0).cummax().astype("Int64")
    return df


# --------------------------------------------------------------------------
# Shots
# --------------------------------------------------------------------------
def shots_table(raw: dict, season: str, game_code: int, home_code: str | None = None) -> pd.DataFrame:
    rows = []
    for r in (raw or {}).get("Rows") or []:
        action = _s(r.get("ID_ACTION")) or ""
        team = _s(r.get("TEAM"))
        is_ft = action.startswith("FT")
        rows.append(
            {
                "season": season,
                "game_code": game_code,
                "event_num": r.get("NUM_ANOT"),
                "team_code": team,
                "is_home": (team == home_code) if home_code else None,
                "player_id": _none_if_blank(r.get("ID_PLAYER")),
                "player_name": _s(r.get("PLAYER")),
                "action_id": action,
                "action": _s(r.get("ACTION")),
                "shot_type": "FT" if is_ft else ("3PT" if action.startswith("3") else "2PT"),
                "made": (r.get("POINTS") or 0) > 0,
                "points": r.get("POINTS"),
                # free throws carry a dummy (-1, -1) location
                "coord_x": None if is_ft else r.get("COORD_X"),
                "coord_y": None if is_ft else r.get("COORD_Y"),
                "zone": _none_if_blank(r.get("ZONE")),
                "fastbreak": str(r.get("FASTBREAK")) == "1",
                "second_chance": str(r.get("SECOND_CHANCE")) == "1",
                "points_off_turnover": str(r.get("POINTS_OFF_TURNOVER")) == "1",
                "minute": r.get("MINUTE"),
                "clock": _none_if_blank(r.get("CONSOLE")),
                "score_a": r.get("POINTS_A"),
                "score_b": r.get("POINTS_B"),
                "utc": pd.to_datetime(_s(r.get("UTC")), format="%Y%m%d%H%M%S", errors="coerce", utc=True),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# Standings
# --------------------------------------------------------------------------
def _int(v):
    if v is None:
        return None
    try:
        return int(str(v).replace("+", "").replace("%", "").strip())
    except ValueError:
        return None


def standings_table(raw: dict, season: str, round_number: int) -> pd.DataFrame:
    rows = []
    for t in (raw or {}).get("teams") or []:
        pct = t.get("winPercentage")
        rows.append(
            {
                "season": season,
                "round": round_number,
                "group": t.get("groupName"),
                "position": t.get("position"),
                "team_code": t["club"]["code"],
                "team_name": t["club"]["name"],
                "games_played": t.get("gamesPlayed"),
                "wins": t.get("gamesWon"),
                "losses": t.get("gamesLost"),
                "win_pct": (_int(pct) / 100) if _int(pct) is not None else None,
                "points_for": t.get("pointsFor"),
                "points_against": t.get("pointsAgainst"),
                "point_diff": _int(t.get("pointsDifference")),
                "home_record": t.get("homeRecord"),
                "away_record": t.get("awayRecord"),
                "last10_record": t.get("lastTenRecord"),
                "last5_form": "".join(t.get("last5Form") or []) or None,
                "position_change": t.get("positionChange"),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# Rosters (players' position, height, age)
# --------------------------------------------------------------------------
def people_table(raw: dict, season: str) -> pd.DataFrame:
    """One row per player registered this season (latest club spell wins), keyed like the box scores."""
    rows = []
    for e in (raw or {}).get("data", raw if isinstance(raw, list) else []):
        if e.get("type") != "J":
            continue
        p = e.get("person") or {}
        code = _s(p.get("code"))
        if not code:
            continue
        birth = p.get("birthDate")
        rows.append({
            "season": season,
            "player_id": f"P{code}",
            "player_name": p.get("name"),
            "position": e.get("positionName") or None,
            "height_cm": int(p["height"]) if p.get("height") else None,
            "birth_date": pd.Timestamp(birth).date() if birth else None,
            "country": (p.get("country") or {}).get("name"),
            "club_code": (e.get("club") or {}).get("code"),
            "dorsal": _none_if_blank(e.get("dorsal")),
            "active": bool(e.get("active")),
            "start_date": e.get("startDate"),
        })
    cols = ["season", "player_id", "player_name", "position", "height_cm", "birth_date", "country",
            "club_code", "dorsal", "active"]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows).sort_values(["player_id", "active", "start_date"])
    df = df.drop_duplicates("player_id", keep="last")
    return df[cols].reset_index(drop=True)
