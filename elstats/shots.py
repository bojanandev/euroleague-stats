"""Shot chart page: one interactive page per season, ``site/<season>/shots.html``.

Every field-goal attempt with court coordinates is embedded (column-wise, to keep the page
small) and ``site/assets/shots.js`` draws a half court with three views: hexagons sized by
how often a spot is used and coloured by FG% against the league in the same zone, court
zones with their numbers, or every shot as a dot. Filters: team (its own shots or what it
allowed), player, phase, home / away, last N games, 2 / 3 pointers and shot context.

Coordinates are centimetres from the basket (x across the court, y towards half court), as
stored in the ``shots`` table; the page stores them in whole centimetres.
"""
from __future__ import annotations

import json
from html import escape

import pandas as pd

from . import report as R
from .teams import PHASES


def shot_data(season: str) -> dict:
    s = R.load("shots", season)
    s = s[(s["shot_type"] != "FT") & s["coord_x"].notna() & s["coord_y"].notna()]
    tb = R.load("team_boxscores", season)[["game_code", "team_code", "opp_code"]]
    games = R.load("games", season)
    order = games.sort_values(["utc_date", "game_code"])["game_code"].tolist()
    gidx = {g: i for i, g in enumerate(order)}
    d = s.merge(tb, on=["game_code", "team_code"], how="left")
    teams = sorted(set(d["team_code"]) | set(d["opp_code"].dropna()))
    tid = {t: i for i, t in enumerate(teams)}
    players = d.groupby("player_id")["player_name"].last()
    pid = {p: i for i, p in enumerate(players.index)}
    phases = [p for p in PHASES if p in set(d["phase"])]
    flags = (d["fastbreak"].fillna(False).astype(int) + 2 * d["second_chance"].fillna(False).astype(int)
             + 4 * d["points_off_turnover"].fillna(False).astype(int))
    cols = {
        "t": [tid[t] for t in d["team_code"]],
        "o": [tid.get(t, -1) for t in d["opp_code"]],
        "p": [pid[p] for p in d["player_id"]],
        "g": [gidx[g] for g in d["game_code"]],
        "ph": [phases.index(p) for p in d["phase"]],
        "h": d["is_home"].astype(int).tolist(),
        "x": d["coord_x"].round().astype(int).tolist(),
        "y": d["coord_y"].round().astype(int).tolist(),
        "m": d["made"].astype(int).tolist(),
        "v": [3 if t == "3PT" else 2 for t in d["shot_type"]],
        "f": flags.astype(int).tolist(),
    }
    names = dict(zip(games["home_code"], games["home_name"])) | dict(zip(games["away_code"], games["away_name"]))
    played = games[games["played"]]
    return {
        "season": season, "label": R.season_label(season), "cols": cols,
        "teams": [[t, R.team_label(t, names)] for t in teams],
        "players": [R.player_label(n) for n in players.values],
        "ids": list(players.index),
        "phases": [[p, PHASES[p]] for p in phases],
        "last": f"{pd.Timestamp(played['utc_date'].max()):%Y-%m-%d}" if len(played) else "",
    }


def render_shots(season: str, seasons: list[str]) -> str:
    data = shot_data(season)
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    opts = "".join(f'<option value="../{s}/shots.html"{" selected" if s == season else ""}>'
                   f'{R.season_label(s)}</option>' for s in sorted(seasons, reverse=True))
    n = len(data["cols"]["x"])
    body = f"""
{R.tabs("Shot chart", up="../", season=season)}
<header class="page-head">
  <h1>EuroLeague {R.season_label(season)} shot chart</h1>
  <p class="meta">{n:,} field-goal attempts with court location · through {escape(data["last"])}</p>
</header>
{main_html(opts)}
<script type="application/json" id="shot-data">{blob}</script>
<script defer src="../assets/shots.js"></script>"""
    return R.page(f"Shot chart · EuroLeague {R.season_label(season)}", body, depth=1)


def main_html(opts: str, team: str | None = None) -> str:
    """The page's controls, table and charts. ``team`` (a team page) fixes the team and hides its filter."""
    hide = " hidden" if team else ""
    attr = f' data-team="{escape(team)}"' if team else ""
    return f"""<main{attr}>
<section id="chart">
  <div class="controls">
    <label{hide}>Team <select id="f-team"><option value="-1">All teams</option></select></label>
    <div class="seg" role="group" aria-label="Whose shots" id="side-seg">
      <button type="button" data-side="off" aria-pressed="true">Shots taken</button>
      <button type="button" data-side="def" aria-pressed="false">Shots allowed</button>
    </div>
  </div>
  <details class="filters" id="filters">
  <summary><span class="filters-title">Filters</span> <span class="muted" id="filter-summary"></span></summary>
  <div class="controls">
    <label>Season <select id="season-pick">{opts}</select></label>
    <label id="player-wrap">Player <select id="f-player"><option value="-1">All players</option></select></label>
    <label>Phase <select id="f-phase"></select></label>
    <label>Games <select id="f-split">
      <option value="all">All games</option><option value="home">Home</option><option value="away">Away</option>
      <option value="last5">Last 5</option><option value="last10">Last 10</option></select></label>
  </div>
  <div class="controls">
    <label>Shots <select id="f-type"><option value="0">2 and 3 pointers</option><option value="2">2 pointers</option>
      <option value="3">3 pointers</option></select></label>
    <label>Context <select id="f-ctx"><option value="0">Any</option><option value="1">Fast break</option>
      <option value="2">Second chance</option><option value="4">Off turnovers</option></select></label>
  </div>
  </details>
  <div class="tiles" id="tiles"></div>
  <div class="controls">
    <div class="seg" role="group" aria-label="Chart view">
      <button type="button" data-view="hex" aria-pressed="true">Hot spots</button>
      <button type="button" data-view="zones" aria-pressed="false">Zones</button>
      <button type="button" data-view="dots" aria-pressed="false">Every shot</button>
    </div>
  </div>
  <div class="court-layout">
    <figure class="court-fig">
      <div class="legend" id="legend"></div>
      <div id="court"></div>
      <figcaption id="caption"></figcaption>
    </figure>
    <aside class="zone-panel" id="zone-panel" aria-live="polite"></aside>
  </div>
  <h3>By zone</h3>
  <p class="muted">Click a column to sort, or a row to list its shooters.</p>
  <div class="table-wrap"><table id="zone-table"></table></div>
</section>
<noscript><p>This page needs JavaScript to draw the shot chart.</p></noscript>
</main>
<footer>
  <p>Field-goal attempts only; free throws have no location. League comparisons use every team's shots under the
  same phase, games and shot filters. eFG% = (FGM + 0.5 × 3PM) ÷ FGA. Points per shot = points from field goals ÷ FGA.
  Zones: restricted area (within 1.25 m of the basket), rest of the paint, mid-range (baseline, wings, top),
  corner threes and above-the-break threes (wings, top). Built from the official EuroLeague shot data by
  <code>python -m elstats refresh</code>.</p>
</footer>"""


def write_data(season: str, path) -> None:
    """The season's rows as a script for team pages: ``window.EL_SHOT_DATA = {...}``."""
    blob = json.dumps(shot_data(season), separators=(",", ":")).replace("</", "<\\/")
    path.write_text("window.EL_SHOT_DATA = " + blob + ";\n")
