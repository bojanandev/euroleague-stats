"""Standings page: one interactive page per season, ``site/<season>/standings.html``.

The official regular-season table after every round comes from the ``standings`` table, so
positions include the EuroLeague's tie-breakers. ``site/assets/standings.js`` adds what the
official table does not have: home / away tables and the table over the last N rounds (computed
from game results, ranked by wins then point difference), streaks and the strength of each team's
remaining schedule.

The page opens on the Teams view: the team cards in standings order (see clubs.team_cards).
"Detailed" switches to the table; the choice is kept in the URL (``#detailed``).
"""
from __future__ import annotations

import json
from html import escape

import pandas as pd

from . import report as R


def standings_data(season: str) -> dict:
    st = R.load("standings", season)
    st = st[st["group"] == "Regular Season"].sort_values(["round", "position"])
    games = R.load("games", season)
    rs = games[games["phase"] == "RS"].sort_values(["utc_date", "game_code"])
    table = [[int(r.round), r.team_code, int(r.position), int(r.wins), int(r.losses), int(r.points_for),
              int(r.points_against), r.home_record or "", r.away_record or "", r.last10_record or "",
              r.last5_form if isinstance(r.last5_form, str) else ""]
             for r in st.itertuples()]
    played, ahead = [], []
    for g in rs.itertuples():
        if g.played:
            played.append([int(g.round), g.home_code, g.away_code, int(g.home_score), int(g.away_score),
                           f"{pd.Timestamp(g.utc_date):%Y-%m-%d}"])
        else:
            ahead.append([int(g.round), g.home_code, g.away_code, f"{pd.Timestamp(g.utc_date):%Y-%m-%d}"])
    names = dict(zip(games["home_code"], games["home_name"])) | dict(zip(games["away_code"], games["away_name"]))
    teams = sorted(set(st["team_code"]))
    from .clubs import logos  # clubs imports this module
    crest = logos(season)
    return {
        "season": season, "label": R.season_label(season),
        "table": table, "games": played, "ahead": ahead,
        "rounds": int(rs["round"].max()) if not rs.empty else 0,
        "zones": [R.DIRECT_PLAYOFF, R.PLAY_IN],
        "teams": {c: {"short": R.team_label(c, names), "name": names.get(c, c),
                   "logo": crest.get(c, [None, None])} for c in teams},
    }


def render_standings(season: str, seasons: list[str], up: str = "../") -> str:
    """``up`` is the path to the site root: "../" for site/<season>/, "" for the home page."""
    data = standings_data(season)
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    done = sorted({r[0] for r in data["table"]})
    opts = "".join(f'<option value="{up}{s}/standings.html"{" selected" if s == season else ""}>'
                   f'{R.season_label(s)}</option>' for s in sorted(seasons, reverse=True))
    po, pi = data["zones"]
    meta = (f"Regular season · after round {done[-1]} of {data['rounds']}" if done else "No standings yet")
    from .clubs import CARDS_NOTE, team_cards  # clubs imports this module
    prefix = "" if up else f"{season}/"
    body = f"""
{R.tabs("Standings", up=up, season=season)}
<header class="page-head">
  <h1>EuroLeague {R.season_label(season)} standings</h1>
  <p class="meta">{escape(meta)}</p>
</header>
<main>
<div class="controls">
  <label>Season <select id="season-pick">{opts}</select></label>
  <div class="seg" role="group" aria-label="Standings view">
    <button type="button" data-mode="teams" aria-pressed="true">Teams</button>
    <button type="button" data-mode="detailed" aria-pressed="false">Detailed</button>
  </div>
</div>
<section id="teams" aria-label="Teams">
{team_cards(season, prefix)}
</section>
<section id="detailed" aria-label="Detailed standings" hidden>
  <div class="controls">
    <label>After round <select id="f-round"></select></label>
    <div class="seg" role="group" aria-label="Which games">
      <button type="button" data-view="official" aria-pressed="true">Official</button>
      <button type="button" data-view="home" aria-pressed="false">Home</button>
      <button type="button" data-view="away" aria-pressed="false">Away</button>
      <button type="button" data-view="last5" aria-pressed="false">Last 5 rounds</button>
      <button type="button" data-view="last10" aria-pressed="false">Last 10 rounds</button>
    </div>
  </div>
  <div class="legend"><span><i class="sw zone-po"></i>Playoffs (1–{po})</span>
    <span><i class="sw zone-pi"></i>Play-in ({po + 1}–{pi})</span></div>
  <p class="muted" id="table-note"></p>
  <div class="table-wrap"><table class="tsort standings" id="st-table"></table></div>
</section>
<noscript><p>The detailed table needs JavaScript.</p></noscript>
</main>
<footer>
  <p>{CARDS_NOTE}</p>
  <p>The official table includes the EuroLeague's tie-breakers. Home, away and last-N tables are computed
  from game results and ranked by wins, then point difference, so ties can differ from official rules.
  <em>SoS</em> (strength of schedule) is the average win% of a team's remaining regular-season opponents, as of
  the selected round; <em>SoS5</em> and <em>SoS10</em> cover only its next 5 and 10 games.
  Built from the official EuroLeague data by <code>python -m elstats refresh</code>.</p>
</footer>
<script type="application/json" id="standings-data">{blob}</script>
<script defer src="{up}assets/standings.js"></script>"""
    return R.page(f"Standings · EuroLeague {R.season_label(season)}", body, depth=1 if up else 0)
