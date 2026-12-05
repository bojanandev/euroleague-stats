"""Player stats page: one interactive page per season, ``site/<season>/players.html``.

Like the team stats page, it embeds one row per player per game played and
``site/assets/players.js`` sums them in the browser, so every filter (phase, team, home / away,
wins / losses, last N games, minimum games and minutes) and unit (per game, totals, per 40
minutes) works from the same totals. USG%, TS% and eFG% follow docs/ADVANCED_STATS.md.
"""
from __future__ import annotations

import json
from html import escape

import pandas as pd

from . import assisted as A
from . import clutch as K
from . import onoff as OO
from . import winshares as WS
from . import rapm as RA
from . import report as R
from .teams import PHASES

STATS = ["pts", "fg2m", "fg2a", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "ast", "stl", "tov",
         "blk", "pf", "fd", "pir", "pm"]


def player_game_rows(season: str) -> dict:
    pb = R.load("player_boxscores", season)
    pb = pb[pb["minutes"] > 0].rename(columns={"fouls_drawn": "fd", "plus_minus": "pm"})
    pa = R.load("player_advanced", season)[["game_code", "team_code", "player_id", "usage_poss", "team_usage_poss_on"]]
    tb = R.load("team_boxscores", season)[["game_code", "team_code", "won"]]
    g = R.load("games", season)[["game_code", "utc_date", "home_code", "away_code", "home_score", "away_score"]]
    d = (pb.merge(pa, on=["game_code", "team_code", "player_id"], how="left")
           .merge(tb, on=["game_code", "team_code"], how="left")
           .merge(g, on="game_code", how="left")
           .sort_values(["utc_date", "game_code"]))
    # the last name a player appeared under, and the teams in the order he played for them
    players = d.groupby("player_id")["player_name"].last()
    pid = {p: i for i, p in enumerate(players.index)}
    teams = sorted(d["team_code"].unique())
    tid = {t: i for i, t in enumerate(teams)}
    phases = [p for p in PHASES if p in set(d["phase"])]
    # the games they appear in, for the player card's game log: [date, home team, away team, home pts, away pts]
    gl = g[g["game_code"].isin(set(d["game_code"]))].sort_values(["utc_date", "game_code"])
    gid = {c: i for i, c in enumerate(gl["game_code"])}
    games_list = [[f"{pd.Timestamp(r.utc_date):%Y-%m-%d}", tid.get(r.home_code, -1), tid.get(r.away_code, -1),
                   int(r.home_score), int(r.away_score)] for r in gl.itertuples(index=False)]
    cols = ["p", "t", "g", "phase", "round", "home", "won", "start", "min", "upos", "tupos"] + STATS + A.COLS + OO.COLS + WS.COLS
    assisted = {(r.game_code, r.team_code, r.player_id): r for r in A.player_games(season).itertuples(index=False)}
    on_rows, team_rows = OO.player_games(season)
    on = {(r.game_code, r.team_code, r.player_id): r for r in on_rows.itertuples(index=False)}
    ws = {(r.game_code, r.team_code, r.player_id): r for r in WS.player_games(season).itertuples(index=False)}
    rows = []
    keys = []
    for r in d.itertuples(index=False):
        keys.append((r.game_code, r.team_code, r.player_id))
        rows.append([pid[r.player_id], tid[r.team_code], gid[r.game_code], phases.index(r.phase), int(r.round), int(r.is_home),
                     int(bool(r.won)), int(bool(r.is_starter)), round(float(r.minutes), 2),
                     round(float(r.usage_poss), 2) if pd.notna(r.usage_poss) else 0,
                     round(float(r.team_usage_poss_on), 2) if pd.notna(r.team_usage_poss_on) else 0]
                    + [int(getattr(r, c)) for c in STATS]
                    + [int(getattr(assisted[keys[-1]], c)) if keys[-1] in assisted else 0 for c in A.COLS]
                    + on_values(on.get(keys[-1]))
                    + ([round(float(ws[keys[-1]].ows), 3), round(float(ws[keys[-1]].dws), 3)] if keys[-1] in ws else [0, 0]))
    games = R.load("games", season)
    names = dict(zip(games["home_code"], games["home_name"])) | dict(zip(games["away_code"], games["away_name"]))
    return {
        "season": season, "label": R.season_label(season), "cols": cols, "rows": rows,
        "players": [R.player_label(n) for n in players.values],
        "ids": list(players.index),
        "bio": bios(season, list(players.index)),
        "games": games_list,
        "teams": [[t, R.team_label(t, names)] for t in teams],
        "phases": [[p, PHASES[p]] for p in phases],
        "last": f"{pd.Timestamp(d['utc_date'].max()):%Y-%m-%d}" if len(d) else "",
        "clutch": clutch_rows(season, keys),
        # the whole game for each team, for on/off: [game, team, points, allowed, possessions]
        "teamgames": [[gid[r.game_code], tid[r.team_code], int(r.tpts), int(r.topp), round(float(r.tposs), 1)]
                      for r in team_rows.itertuples(index=False) if r.game_code in gid and r.team_code in tid],
        "rapm": rapm_rows(season, pid),
    }


def rapm_rows(season: str, pid: dict) -> dict:
    """The season's RAPM per player: [player index, O-RAPM, D-RAPM, RAPM, on-court possessions]."""
    r, lam = RA.cached(season)
    rows = [[pid[x.player_id], round(float(x.orapm), 2), round(float(x.drapm), 2), round(float(x.rapm), 2), int(round(x.poss))]
            for x in r.itertuples(index=False) if x.player_id in pid]
    return {"lambda": lam, "rows": rows}


def on_values(r) -> list:
    """A player's on-court points, points allowed and possessions in one game (zeros when the stints miss him)."""
    if r is None:
        return [0, 0, 0]
    return [int(r.opts), int(r.oopp), round(float(r.oposs), 1)]


def clutch_rows(season: str, keys: list[tuple]) -> dict:
    """Clutch numbers for the rows above, sparse: only rows from games that had clutch time, as
    [row index, *K.COLS], or just [row index] when he sat out the clutch time. players.js adds them to
    every row: cgame 1 for these, and zeros elsewhere."""
    cp, clutch_games = K.player_games(season)
    by = {(r.game_code, r.team_code, r.player_id): r for r in cp.itertuples(index=False)}
    out = []
    for i, k in enumerate(keys):
        if k[0] not in clutch_games:
            continue
        r = by.get(k)
        out.append([i] if r is None else [i, round(float(r.cmin), 2)] + [int(getattr(r, c)) for c in K.COLS[1:]])
    return {"cols": ["cgame"] + K.COLS, "rows": out}


POSITIONS = {"Guard": "G", "Forward": "F", "Center": "C"}


def bios(season: str, ids: list[str]) -> list[list]:
    """Per player: [position G/F/C or "", height in cm or 0, birth date or "", country or ""]."""
    try:
        pp = R.load("people", season)
    except Exception:  # the roster table is optional (older data folders lack it)
        pp = pd.DataFrame()
    by = {r.player_id: r for r in pp.itertuples(index=False)} if len(pp) else {}
    out = []
    for i in ids:
        r = by.get(i)
        if r is None:
            out.append(["", 0, "", ""])
            continue
        out.append([POSITIONS.get(r.position, ""), int(r.height_cm) if pd.notna(r.height_cm) and r.height_cm else 0,
                    str(r.birth_date) if pd.notna(r.birth_date) and r.birth_date else "",
                    r.country if isinstance(r.country, str) else ""])
    return out


def render_players(season: str, seasons: list[str]) -> str:
    """The rows live in the shared data file (data/players.js, see write_data): the page itself stays
    small and paints at once, and the browser caches the rows for the team pages and player cards."""
    data = player_game_rows(season)
    opts = "".join(f'<option value="../{s}/players.html"{" selected" if s == season else ""}>'
                   f'{R.season_label(s)}</option>' for s in sorted(seasons, reverse=True))
    body = f"""
{R.tabs("Player stats", up="../", season=season)}
<header class="page-head">
  <h1>EuroLeague {R.season_label(season)} player stats</h1>
  <p class="meta">{len(data["players"])} players · through {escape(data["last"])}</p>
  <nav class="toc"><a href="#table">Table</a><a href="#charts">Charts</a></nav>
</header>
{main_html(opts)}
<script defer src="{R.data_src(season, "players")}"></script>
<script defer src="../assets/players.js"></script>
<script defer src="../assets/playercard.js"></script>"""
    return R.page(f"Player stats · EuroLeague {R.season_label(season)}", body, depth=1)


def main_html(opts: str, team: str | None = None) -> str:
    """The page's controls, table and charts. ``team`` (a team page) fixes the team and hides its filter."""
    hide = " hidden" if team else ""
    attr = f' data-team="{escape(team)}"' if team else ""
    return f"""<main{attr}>
<section id="table">
  <h2>Player table</h2>
  <details class="filters" id="filters">
  <summary><span class="filters-title">Filters</span> <span class="muted" id="filter-summary"></span></summary>
  <div class="controls">
    <label>Season <select id="season-pick">{opts}</select></label>
    <label>Phase <select id="f-phase"></select></label>
    <label{hide}>Team <select id="f-team"><option value="">All teams</option></select></label>
    <label>Games <select id="f-split">
      <option value="all">All games</option><option value="home">Home</option><option value="away">Away</option>
      <option value="won">Wins</option><option value="lost">Losses</option>
      <option value="last5">Last 5</option><option value="last10">Last 10</option></select></label>
  </div>
  <div class="controls">
    <label>Min. games <input type="number" id="f-games" min="0" step="1" inputmode="numeric"></label>
    <label>Min. minutes per game <input type="number" id="f-mins" min="0" step="1" value="10" inputmode="numeric"></label>
    <label>Find <input type="search" id="f-name" placeholder="Player name"></label>
  </div>
  </details>
  <div class="controls">
    <div class="seg" role="group" aria-label="Table view">
      <button type="button" data-view="basic" aria-pressed="true">Basic</button>
      <button type="button" data-view="shooting" aria-pressed="false">Shooting</button>
      <button type="button" data-view="advanced" aria-pressed="false">Advanced</button>
      <button type="button" data-view="clutch" aria-pressed="false" title="Last 5 minutes of the 4th quarter and overtime, score within 5">Clutch</button>
      <button type="button" data-view="creation" aria-pressed="false" title="Assisted and unassisted makes: who creates his own shot">Creation</button>
      <button type="button" data-view="onoff" aria-pressed="false" title="His team's net rating with him on the court and on the bench">On/off</button>
      <button type="button" data-view="value" aria-pressed="false" title="Win shares: how many wins he produced">Value</button>
      <button type="button" data-view="impact" aria-pressed="false" title="RAPM: impact on scoring margin, adjusted for teammates and opponents">Impact</button>
    </div>
    <div class="seg" role="group" aria-label="Units" id="unit-seg">
      <button type="button" data-unit="game" aria-pressed="true">Per game</button>
      <button type="button" data-unit="total" aria-pressed="false">Totals</button>
      <button type="button" data-unit="per40" aria-pressed="false">Per 40 min.</button>
    </div>
    <button type="button" class="link-btn" id="csv">Download CSV</button>
  </div>
  <p class="muted" id="table-note"></p>
  <div class="table-wrap"><table class="tsort" id="player-table"></table></div>
  <p><button type="button" class="link-btn" id="more" hidden>Show more</button></p>
</section>
<section id="charts">
  <h2>Charts</h2>
  <div class="controls">
    <label>Leaders in <select id="c-stat"></select></label>
    <label>Show <select id="c-n"><option>10</option><option selected>20</option><option>30</option></select></label>
  </div>
  <figure>
    <h3 id="c-title"></h3>
    <div id="leaders"></div>
    <figcaption id="c-caption"></figcaption>
  </figure>
  <figure>
    <h3>Usage and efficiency</h3>
    <div id="scatter"></div>
    <figcaption>Each dot is a player who passes the filters above. Right means more of his team's possessions used
    while on court, higher means more efficient scoring. Dashed lines are averages of the players shown.
    Players found with the search box are highlighted.</figcaption>
  </figure>
</section>
<noscript><p>This page needs JavaScript to build its tables and charts.</p></noscript>
</main>
<footer>
  <p>PIR is the EuroLeague's performance index rating. USG% = share of team possessions a player used while
  on court: (FGA + 0.44 × FTA + TOV) ÷ the team's total while he played. TS% = PTS ÷ (2 × (FGA + 0.44 × FTA)).
  eFG% = (FGM + 0.5 × 3PM) ÷ FGA. FT rate = FTA per 100 FGA. Clutch time is the last 5 minutes of the 4th quarter
  and all of overtime while the score is within 5 points; clutch minutes and plus-minus come from who was on the court in the
  play-by-play. A make is assisted when the play-by-play logs a teammate's assist on it, unassisted otherwise
  (assists on shooting fouls leave the make count alone). On/off: the team's points scored and allowed per 100 possessions with him on the court
  (ON) and on the bench (OFF) in the games he played, from the lineups built from the play-by-play; SWING = ON NET −
  OFF NET. Win shares (WS) estimate the wins a player produced, offense (OWS) plus defense (DWS),
  following Basketball-Reference's method with EuroLeague averages, game by game; a team's win shares add up to
  about its wins. WS/40 = win shares per 40 minutes (about 0.090 is average).   RAPM (regularized adjusted plus-minus) is a player's effect on his team's scoring margin per
  100 possessions, adjusted for the teammates and opponents on the court with him: a ridge regression over every
  stint of the season, so players with little time stay near 0. O-RAPM is points added on offense, D-RAPM points
  saved on defense. It is fit on the whole season, so the game filters don't change it. All rates come from summed totals over the
  selected games. Built from the official EuroLeague box scores by <code>python -m elstats refresh</code>.</p>
</footer>"""


def write_data(season: str, path) -> None:
    """The season's rows as a script for the player stats page, team pages and player cards: ``window.EL_PLAYER_DATA = {...}``."""
    blob = json.dumps(player_game_rows(season), separators=(",", ":")).replace("</", "<\\/")
    R.write_data_script(season, "players", path, "window.EL_PLAYER_DATA = " + blob + ";\n")
