"""Team stats page: one interactive page per season, ``site/<season>/teams.html``.

The page embeds one row per team per game (own and opponent box score totals, possessions and
minutes) and ``site/assets/teams.js`` aggregates them in the browser, so every filter (phase,
home / away, wins / losses, last N games), unit (per game, totals, per 100 possessions) and
chart works from the same summed totals. Ratings follow docs/ADVANCED_STATS.md: they are
computed from summed totals, not averaged over games.

Written by ``python -m elstats refresh`` / ``report`` for the season being built (see site.py),
and for every season on disk by ``python -m elstats teams``.
"""
from __future__ import annotations

import json
from html import escape

import pandas as pd

from . import report as R

# Box score columns carried for each side, in the order the page's data rows use.
STATS = ["pts", "fg2m", "fg2a", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "reb",
         "ast", "stl", "tov", "blk", "pf", "fd"]
PHASES = {"RS": "Regular season", "PI": "Play-in", "PO": "Playoffs", "FF": "Final Four"}


def team_game_rows(season: str) -> tuple[list[str], list[list], dict[str, str]]:
    """(columns, rows, team names): one row per team per played game, own and opponent stats."""
    tb = R.load("team_boxscores", season).rename(columns={"fouls_drawn": "fd"})
    ta = R.load("team_advanced", season)[["game_code", "team_code", "poss", "utc_date"]]
    if tb.empty:
        return [], [], {}
    opp = tb[["game_code", "team_code"] + STATS].rename(
        columns={c: f"o_{c}" for c in STATS} | {"team_code": "opp_code"})
    d = (tb.merge(opp, on=["game_code", "opp_code"], how="left")
           .merge(ta, on=["game_code", "team_code"], how="left")
           .sort_values(["utc_date", "game_code", "team_code"]))
    d["date"] = pd.to_datetime(d["utc_date"]).dt.strftime("%Y-%m-%d")
    d["min"] = d["minutes"] / 5  # team minutes are summed over five players on court
    cols = ["team", "opp", "phase", "round", "date", "home", "won", "min", "poss"] + STATS + [f"o_{c}" for c in STATS]
    d = d.rename(columns={"team_code": "team", "opp_code": "opp", "is_home": "home"})
    d["home"] = d["home"].astype(int)
    d["won"] = d["won"].astype(int)
    d["poss"] = d["poss"].round(2)
    rows = []
    for r in d[cols].itertuples(index=False):
        rows.append([v.item() if hasattr(v, "item") else v for v in r])
    names = dict(zip(tb["team_code"], tb["team_name"]))
    return cols, rows, names


def render_teams(season: str, seasons: list[str]) -> str:
    """HTML for one season's team stats page (``seasons`` feeds the season switcher)."""
    cols, rows, names = team_game_rows(season)
    phases = [p for p in PHASES if any(r[2] == p for r in rows)]
    data = {
        "season": season,
        "label": R.season_label(season),
        "cols": cols,
        "rows": rows,
        "teams": {c: {"short": R.team_label(c), "name": n} for c, n in sorted(names.items())},
        "phases": [[p, PHASES[p]] for p in phases],
    }
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    opts = "".join(f'<option value="../{s}/teams.html"{" selected" if s == season else ""}>'
                   f'{R.season_label(s)}</option>' for s in sorted(seasons, reverse=True))
    last = max((r[4] for r in rows), default="")
    body = f"""
{R.tabs("Team stats", up="../", season=season)}
<header class="page-head">
  <h1>EuroLeague {R.season_label(season)} team stats</h1>
  <p class="meta">{len(names)} teams · {len(rows) // 2} games · through {escape(last)}</p>
  <nav class="toc"><a href="#table">Table</a><a href="#charts">Charts</a></nav>
</header>
<main>
<section id="table">
  <h2>Team table</h2>
  <details class="filters" id="filters" open>
  <summary><span class="filters-title">Filters</span> <span class="muted" id="filter-summary"></span></summary>
  <div class="controls">
    <label>Season <select id="season-pick">{opts}</select></label>
    <label>Phase <select id="f-phase"></select></label>
    <label>Games <select id="f-split">
      <option value="all">All games</option><option value="home">Home</option><option value="away">Away</option>
      <option value="won">Wins</option><option value="lost">Losses</option>
      <option value="last5">Last 5</option><option value="last10">Last 10</option></select></label>
  </div>
  </details>
  <div class="controls">
    <div class="seg" role="group" aria-label="Table view">
      <button type="button" data-view="basic" aria-pressed="true">Basic</button>
      <button type="button" data-view="advanced" aria-pressed="false">Advanced</button>
    </div>
    <div class="seg" role="group" aria-label="Units" id="unit-seg">
      <button type="button" data-unit="game" aria-pressed="true">Per game</button>
      <button type="button" data-unit="total" aria-pressed="false">Totals</button>
      <button type="button" data-unit="poss" aria-pressed="false">Per 100 poss.</button>
    </div>
    <div class="seg" role="group" aria-label="Whose stats" id="side-seg">
      <button type="button" data-side="team" aria-pressed="true">Team</button>
      <button type="button" data-side="opp" aria-pressed="false">Opponents</button>
    </div>
    <button type="button" class="link-btn" id="csv">Download CSV</button>
  </div>
  <p class="muted" id="table-note"></p>
  <div class="table-wrap"><table class="tsort" id="team-table"></table></div>
</section>
<section id="charts">
  <h2>Charts</h2>
  <div class="controls">
    <label>Chart <select id="c-preset"></select></label>
  </div>
  <div class="controls" id="custom" hidden>
    <span class="muted">Bar</span>
    <label><select id="c-a1"></select></label><span class="muted">per</span><label><select id="c-b1"></select></label>
    <label class="check"><input type="checkbox" id="c-two"> Second metric (scatter)</label>
    <span id="c-second" class="controls inline" hidden><label><select id="c-a2"></select></label><span class="muted">per</span>
      <label><select id="c-b2"></select></label></span>
  </div>
  <figure>
    <h3 id="c-title"></h3>
    <div id="chart"></div>
    <figcaption id="c-caption"></figcaption>
  </figure>
  <details class="teams-pick">
    <summary>Show or hide teams</summary>
    <div class="chips" id="team-chips"></div>
  </details>
  <p class="muted">Charts follow the phase and games filters above.</p>
</section>
<noscript><p>This page needs JavaScript to build its tables and charts.</p></noscript>
</main>
<footer>
  <p>Possessions = FGA + 0.44 × FTA − OREB + TOV, averaged with the opponent's estimate for each game.
  Pace = possessions per 40 minutes. ORTG / DRTG = points scored / allowed per 100 possessions.
  eFG% = (FGM + 0.5 × 3PM) ÷ FGA. TS% = PTS ÷ (2 × (FGA + 0.44 × FTA)). TOV% = turnovers per own possession.
  OREB% / DREB% = share of available offensive / defensive rebounds. FT rate = FTA per 100 FGA, 3PA rate = share of shots from three. AST% = share of
  made field goals that were assisted. STOCKS = steals + blocks. All rates come from summed totals over the
  selected games. Built from the official EuroLeague box scores by <code>python -m elstats refresh</code>.</p>
</footer>
<script type="application/json" id="team-data">{blob}</script>
<script defer src="../assets/teams.js"></script>"""
    return R.page(f"Team stats · EuroLeague {R.season_label(season)}", body, depth=1)
