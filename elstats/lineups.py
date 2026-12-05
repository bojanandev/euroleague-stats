"""Lineups and on/off: who was on the court for every stretch of play, from the play-by-play.

A *stint* is a stretch of a game with the same ten players on the court. Each game starts with
the box score's starters; every IN / OUT event then changes the five of that team. Per stint and
team we keep the seconds played, points scored and allowed, and possessions (FGA + 0.44 × FTA −
OREB + TOV counted from the play-by-play events, for each side).

Team pages sum the stints in the browser: five-man lineups (net rating = points per 100
possessions scored minus allowed) and on/off (the team's net rating with a player on the court,
with him off it, and the difference).
"""
from __future__ import annotations

import logging

import pandas as pd

from . import report as R

log = logging.getLogger("elstats")

FGA = {"2FGA", "2FGM", "3FGA", "3FGM"}
FTA = {"FTA", "FTM"}


def _period_secs(period: int) -> int:
    return 600 * min(period, 4) + 300 * max(0, period - 4)


def stints(season: str) -> pd.DataFrame:
    """One row per team per stint: game_code, team_code, opp_code, the five player ids, secs,
    pts, opp_pts, poss, opp_poss, and stint (its number in the game, shared by both teams' rows)."""
    pbp = R.load("play_by_play", season)
    pb = R.load("player_boxscores", season)
    games = R.load("games", season).set_index("game_code")
    if pbp.empty or pb.empty:
        return pd.DataFrame()
    starters = (pb[pb["is_starter"].astype(bool)].groupby(["game_code", "team_code"])["player_id"].apply(list).to_dict())
    rows = []
    bad = 0
    for code, ev in pbp.groupby("game_code", sort=False):
        if code not in games.index:
            continue
        home, away = games.at[code, "home_code"], games.at[code, "away_code"]
        on = {home: set(starters.get((code, home), [])), away: set(starters.get((code, away), []))}
        if len(on[home]) != 5 or len(on[away]) != 5:
            bad += 1
            continue
        cur = None  # running stint: {team: counts}

        n_stint = [0]

        def start(t0):
            n_stint[0] += 1
            return {"id": n_stint[0], "t0": t0, "on": {k: tuple(sorted(v)) for k, v in on.items()},
                    "pts": {home: 0, away: 0}, "poss": {home: 0.0, away: 0.0}}

        def close(t1):
            if cur is None:
                return
            secs = t1 - cur["t0"]
            if secs <= 0 and not any(cur["pts"].values()) and not any(cur["poss"].values()):
                return
            for team, opp in ((home, away), (away, home)):
                rows.append((code, team, opp, *cur["on"][team], secs, cur["pts"][team], cur["pts"][opp],
                             cur["poss"][team], cur["poss"][opp], cur["id"]))

        cur = start(0)
        last_h, last_a = 0, 0
        pending = False  # substitutions seen at this moment; the stint changes before the next play
        for e in ev.itertuples(index=False):
            pt, team, pid = e.play_type, e.team_code, e.player_id
            t = int(e.seconds_elapsed) if pd.notna(e.seconds_elapsed) else cur["t0"]
            if pt in ("IN", "OUT"):
                if team in on and isinstance(pid, str):
                    if not pending:
                        close(t)
                        pending = True
                        cur_t = t
                    (on[team].add if pt == "IN" else on[team].discard)(pid)
                continue
            if pending:
                cur = start(cur_t)
                pending = False
            if pt == "EG":
                break
            # points from the running score
            hs, as_ = e.home_score, e.away_score
            if pd.notna(hs) and pd.notna(as_):
                hs, as_ = int(hs), int(as_)
                if hs > last_h:
                    cur["pts"][home] += hs - last_h
                if as_ > last_a:
                    cur["pts"][away] += as_ - last_a
                last_h, last_a = max(last_h, hs), max(last_a, as_)
            if team in on:
                if pt in FGA:
                    cur["poss"][team] += 1
                elif pt in FTA:
                    cur["poss"][team] += 0.44
                elif pt == "O":
                    cur["poss"][team] -= 1
                elif pt == "TO":
                    cur["poss"][team] += 1
                # a player who acts while missing from the five (a sub the scorer skipped) joins it
                if isinstance(pid, str) and pid not in on[team] and pt not in ("CMT1", "CMT2", "CMTI", "CCH", "TOUT", "TOUT_TV"):
                    if len(on[team]) < 5:
                        on[team].add(pid)
                        cur["on"][team] = tuple(sorted(on[team]))
        end = ev["seconds_elapsed"].max()
        if pending:
            cur = start(cur_t)
        close(int(end) if pd.notna(end) else cur["t0"])
    if bad:
        log.info("%s lineups: %d game(s) without five starters a side skipped", season, bad)
    cols = ["game_code", "team_code", "opp_code", "p1", "p2", "p3", "p4", "p5", "secs", "pts", "opp_pts", "poss", "opp_poss", "stint"]
    df = pd.DataFrame([r for r in rows if len(r) == len(cols)], columns=cols)
    return df


def team_data(season: str, team: str, all_stints: pd.DataFrame | None = None) -> dict:
    """One team's stints for its Lineups tab, compact: players, games and rows of numbers."""
    from .teams import PHASES
    s = stints(season) if all_stints is None else all_stints
    s = s[s["team_code"] == team]
    games = R.load("games", season).set_index("game_code")
    pb = R.load("player_boxscores", season)
    names = pb.groupby("player_id")["player_name"].last()
    order = games.loc[sorted(set(s["game_code"]))].sort_values("utc_date")
    gid = {c: i for i, c in enumerate(order.index)}
    ids = sorted(set(s[["p1", "p2", "p3", "p4", "p5"]].to_numpy().ravel()))
    pid = {p: i for i, p in enumerate(ids)}
    phases = [p for p in PHASES if p in set(order["phase"])]
    all_names = dict(zip(games["home_code"], games["home_name"])) | dict(zip(games["away_code"], games["away_name"]))
    glist = []
    for code, g in order.iterrows():
        home = g["home_code"] == team
        opp = g["away_code"] if home else g["home_code"]
        own, other = (g["home_score"], g["away_score"]) if home else (g["away_score"], g["home_score"])
        glist.append([f"{pd.Timestamp(g['utc_date']):%Y-%m-%d}", phases.index(g["phase"]), int(home),
                      R.team_label(opp, all_names), int(own), int(other)])
    rows = [[gid[r.game_code], pid[r.p1], pid[r.p2], pid[r.p3], pid[r.p4], pid[r.p5], int(r.secs), int(r.pts),
             int(r.opp_pts), round(float(r.poss), 2), round(float(r.opp_poss), 2)] for r in s.itertuples(index=False)]
    return {
        "team": team, "season": season, "label": R.season_label(season),
        "players": [R.player_label(names.get(p, p)) for p in ids],
        "short": [R.last_name(names.get(p, p)) for p in ids],
        "phases": [[p, PHASES[p]] for p in phases],
        "games": glist, "rows": rows,
    }


def main_html(opts: str) -> str:
    return f"""<main data-team>
<section id="lineups">
  <h2>Lineups</h2>
  <details class="filters" id="filters">
  <summary><span class="filters-title">Filters</span> <span class="muted" id="filter-summary"></span></summary>
  <div class="controls">
    <label>Season <select id="season-pick">{opts}</select></label>
    <label>Phase <select id="f-phase"></select></label>
    <label>Games <select id="f-split">
      <option value="all">All games</option><option value="home">Home</option><option value="away">Away</option>
      <option value="won">Wins</option><option value="lost">Losses</option>
      <option value="last5">Last 5</option><option value="last10">Last 10</option></select></label>
    <label>Min. minutes together <input type="number" id="f-mins" min="0" step="1" value="15" inputmode="numeric"></label>
  </div>
  </details>
  <div class="controls">
    <div class="seg" role="group" aria-label="Lineup size">
      <button type="button" data-size="5" aria-pressed="true">Five-man</button>
      <button type="button" data-size="3" aria-pressed="false">Three-man</button>
      <button type="button" data-size="2" aria-pressed="false">Two-man</button>
    </div>
  </div>
  <p class="muted" id="lineup-note"></p>
  <div class="table-wrap"><table class="tsort" id="lineup-table"></table></div>
  <p><button type="button" class="link-btn" id="more" hidden>Show more</button></p>
</section>
<section id="onoff">
  <h2>On / off</h2>
  <p class="lede">How the team does with each player on the court and with him on the bench, per 100 possessions.</p>
  <figure>
    <div id="onoff-chart"></div>
    <figcaption id="onoff-caption"></figcaption>
  </figure>
  <div class="table-wrap"><table class="tsort" id="onoff-table"></table></div>
</section>
<noscript><p>This page needs JavaScript to build its tables and charts.</p></noscript>
</main>
<footer>
  <p>Built from the play-by-play: each game starts with the box score's starters and every substitution changes the
  five on the court. Possessions = FGA + 0.44 × FTA − OREB + TOV, counted for each side while a lineup played; ratings
  use the average of the two sides' counts. ORTG / DRTG = points scored / allowed per 100 possessions, NET = ORTG −
  DRTG. Small samples swing a lot: a lineup's numbers over a few minutes say little. Built from the official
  EuroLeague play-by-play by <code>python -m elstats refresh</code>.</p>
</footer>"""
