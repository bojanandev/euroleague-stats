"""Static web site of round reports.

    site/index.html                    home page: the latest season's standings (first tab)
    site/rounds.html                   every round report, newest first, per season
    site/<season>/round-<nn>.html      one page per round (see report.py)
    site/<season>/rounds.json          headline facts per round, used to build the index
    site/<season>/teams.html           team stats: table and charts with filters (see teams.py)
    site/<season>/standings.html       standings by round, splits and race chart (see standings.py)
    site/<season>/players.html         player stats: table, leaders and usage chart (see players.py)
    site/<season>/shots.html           shot chart: hot spots, zones or every shot, by team (see shots.py)
    site/<season>/clubs.html           Teams: team cards in standings order, linking to each team's page
    site/<season>/team-<CODE>[-shots].html   one team's player stats and shot chart tabs (see clubs.py)
    site/<season>/data/*.js            player and shot rows shared by the team pages
    site/<season>/predictions.html     the next round: win chances, key matchups (see predictions.py)
    site/<season>/projections.html     the rest of the season simulated: final standings, playoff and Final Four odds
    site/<season>/tracker.html         how the published predictions did, round by round (see tracker.py)
    site/<season>/simulation.html      the next round played 10,000 times: box scores (see simulation.py); hidden, see SHOW_SIMULATION
    site/assets/site.css, site.js      shared styling, tooltips, table sorting and the search box
    site/assets/search-index.js        every team and player, loaded when the search box opens (see search.py)
    site/assets/{standings,players,teams,shots}.js   the season pages' tables and charts

Plain files with relative links: open ``site/index.html`` locally, or publish the folder
(the repo's GitHub Pages workflow does that on every push to main).
"""
from __future__ import annotations

import json
import logging
import os
from html import escape
from pathlib import Path

from . import report as R
from . import search as SE
from . import clubs as CL
from . import players as PL
from . import predictions as PR
from . import projections as PJ
from . import simulation as SIM
from . import shots as SH
from . import standings as ST
from . import teams as T
from . import tracker as TR

log = logging.getLogger("elstats")

# The simulation page (simulation.py) is built only when this is True (then add it to report.tabs). Hidden for now (bojan, 2026-12-05).
SHOW_SIMULATION = False

SITE_DIR = Path(os.environ.get("ELSTATS_SITE_DIR", "site"))


def round_file(rnd: int) -> str:
    return f"round-{rnd:02d}.html"


def build_rounds(season: str, rounds: list[int] | None = None, site_dir: Path | None = None) -> list[Path]:
    """Write round pages (default: every complete round), then the index. Returns the pages written."""
    site_dir = site_dir or SITE_DIR
    done = R.complete_rounds(season)
    rounds = sorted(rounds or done)
    out = site_dir / season
    out.mkdir(parents=True, exist_ok=True)
    facts_path = out / "rounds.json"
    facts = {int(k): v for k, v in json.loads(facts_path.read_text()).items()} if facts_path.exists() else {}
    written = []
    for rnd in rounds:
        nav = {"prev": round_file(rnd - 1) if rnd - 1 in done else None,
               "next": round_file(rnd + 1) if rnd + 1 in done else None}
        html, f = R.render_round(season, rnd, nav=nav)
        (out / round_file(rnd)).write_text(html)
        facts[rnd] = f
        written.append(out / round_file(rnd))
        log.info("wrote %s", out / round_file(rnd))
    # the previous round's page gains a "next" link once a new round exists
    for rnd in {r - 1 for r in rounds} - set(rounds):
        if rnd in done and (out / round_file(rnd)).exists():
            html, f = R.render_round(season, rnd, nav={"prev": round_file(rnd - 1) if rnd - 1 in done else None,
                                                       "next": round_file(rnd + 1)})
            (out / round_file(rnd)).write_text(html)
    facts_path.write_text(json.dumps({str(k): facts[k] for k in sorted(facts)}, indent=1))
    build_season_pages([season], site_dir)
    build_index(site_dir)
    return written


SEASON_PAGES = {"standings.html": ST.render_standings, "players.html": PL.render_players,
                "teams.html": T.render_teams, "shots.html": SH.render_shots}


def build_season_pages(seasons: list[str] | None = None, site_dir: Path | None = None) -> list[Path]:
    """Write the standings, Teams (with every team's page), player stats, team stats and shot chart pages for each season (default: every season on disk)."""
    site_dir = site_dir or SITE_DIR
    on_disk = R.available_seasons()
    written = []
    for season in seasons or on_disk:
        (site_dir / season).mkdir(parents=True, exist_ok=True)
        CL.write_data(season, site_dir)  # first, so the pages that load them link the new versions
        for name, render in SEASON_PAGES.items():
            out = site_dir / season / name
            out.write_text(render(season, on_disk))
            written.append(out)
            log.info("wrote %s", out)
        written += CL.build(season, on_disk, site_dir)
        if season == on_disk[-1]:  # the next round's predictions, their track record and the projections, latest season only
            TR.record(season)
            pages = [("predictions.html", PR.render_predictions), ("tracker.html", TR.render_tracker),
                     ("projections.html", PJ.render_projections)]
            if SHOW_SIMULATION:
                pages.append(("simulation.html", SIM.render_simulation))
            else:
                (site_dir / season / "simulation.html").unlink(missing_ok=True)
            for name, render in pages:
                out = site_dir / season / name
                html = render(season, on_disk)
                if html is None:
                    out.unlink(missing_ok=True)
                    continue
                out.write_text(html)
                written.append(out)
    write_assets(site_dir)
    return written


build_teams = build_season_pages  # earlier name


def build_index(site_dir: Path | None = None) -> Path:
    site_dir = site_dir or SITE_DIR
    write_assets(site_dir)
    seasons = sorted((p.name for p in site_dir.iterdir()
                      if (p / "rounds.json").exists() or (p / "teams.html").exists()), reverse=True)
    blocks = []
    for s in seasons:
        fp = site_dir / s / "rounds.json"
        facts = json.loads(fp.read_text()) if fp.exists() else {}
        cards = []
        for k in sorted(facts, key=int, reverse=True):
            f = facts[k]
            lines = [f"<span class='k'>Leader</span><span>{escape(f['leader'])}</span>" if f.get("leader") else "",
                     f"<span class='k'>Best game</span><span>{escape(f['top'])}</span>" if f.get("top") else "",
                     f"<span class='k'>Closest</span><span>{f['closest']}</span>" if f.get("closest") else ""]
            cards.append(f'<a class="card" href="{s}/{round_file(int(k))}"><div class="card-title">Round {k}</div>'
                         f'<div class="card-meta">{escape(f["when"])}</div>'
                         + "".join(f"<div class='card-line'>{x}</div>" for x in lines if x) + "</a>")
        if not cards:
            continue
        blocks.append(f"<section id='{s}'><h2>{R.season_label(s)}</h2><div class='cards'>{''.join(cards)}</div></section>")
    body = f"""
{R.tabs("Round reports")}
<header class="page-head">
  <h1>EuroLeague round reports</h1>
  <p class="meta">Results, standout players, team form and comparisons with past seasons after every round.</p>
</header>
<main>{''.join(blocks) or '<p>No rounds yet.</p>'}</main>
<footer><p>Built from the official EuroLeague box scores by <code>python -m elstats refresh</code>.</p></footer>"""
    (site_dir / "rounds.html").write_text(R.page("EuroLeague round reports", body))
    # home page: the latest season's standings, the first tab
    path = site_dir / "index.html"
    on_disk = R.available_seasons()
    if on_disk:
        path.write_text(ST.render_standings(on_disk[-1], on_disk, up=""))
    else:
        path.write_text(R.page("EuroLeague stats", body))
    return path


def write_assets(site_dir: Path) -> None:
    a = site_dir / "assets"
    a.mkdir(parents=True, exist_ok=True)
    (a / "site.css").write_text(CSS)
    (a / "site.js").write_text(JS)
    try:
        (a / SE.FILE).write_text(SE.index_js())
    except Exception as e:  # no data on disk: the search box finds nothing
        log.warning("search index not written: %s", e)
    for js in ("teams.js", "standings.js", "players.js", "shots.js", "playercard.js", "lineups.js"):
        (a / js).write_text((Path(__file__).parent / "assets" / js).read_text())
    (site_dir / ".nojekyll").write_text("")


CSS = """\
:root {
  color-scheme: light;
  --bg: #ffffff; --surface: #f6f6f4; --ink: #191919; --ink-2: #666666; --line: #e4e4e0;
  --accent: #257de0; --up: #257de0; --down: #ec4647; --base: #ababab;
  --win: #e3efe5; --win-ink: #1d6b2a; --loss: #f8e3e3; --loss-ink: #a42e2e;
  --zone-po: #257de0; --zone-pi: #84b9f3;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --bg: #161616; --surface: #202020; --ink: #efefef; --ink-2: #9c9c9c; --line: #333333;
    --accent: #338ced; --up: #338ced; --down: #eb6263; --base: #6f6f6f;
    --win: #1d3322; --win-ink: #8fd19c; --loss: #3a2020; --loss-ink: #f0a0a0;
    --zone-po: #338ced; --zone-pi: #1b64be;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #161616; --surface: #202020; --ink: #efefef; --ink-2: #9c9c9c; --line: #333333;
  --accent: #338ced; --up: #338ced; --down: #eb6263; --base: #6f6f6f;
  --win: #1d3322; --win-ink: #8fd19c; --loss: #3a2020; --loss-ink: #f0a0a0;
  --zone-po: #338ced; --zone-pi: #1b64be;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
.page-head, main, footer { max-width: 1040px; margin: 0 auto; padding: 0 16px; }
.page-head { padding-top: 24px; }
h1 { font-size: 1.75rem; line-height: 1.2; margin: 8px 0 4px; letter-spacing: -0.01em; }
h2 { font-size: 1.3rem; margin: 40px 0 12px; padding-top: 8px; border-top: 1px solid var(--line); }
h3 { font-size: 1.02rem; margin: 24px 0 6px; }
p { margin: 8px 0; }
a { color: var(--accent); }
.meta, .muted, figcaption, .lede { color: var(--ink-2); }
.lede { max-width: 70ch; }
small { color: var(--ink-2); }
ul { padding-left: 20px; }
li { margin: 4px 0; }
code { font-size: 0.9em; }
.crumbs { display: flex; gap: 16px; flex-wrap: wrap; font-size: 0.9rem; }
.toc { display: flex; gap: 6px; flex-wrap: wrap; margin: 12px 0 0; }
.toc a { text-decoration: none; padding: 4px 10px; border: 1px solid var(--line); border-radius: 999px;
  font-size: 0.85rem; color: var(--ink); }
.toc a:hover { border-color: var(--accent); }
footer { margin-top: 48px; padding-bottom: 32px; border-top: 1px solid var(--line); color: var(--ink-2);
  font-size: 0.85rem; }

.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; margin: 8px 0 16px; }
.tile { background: var(--surface); border-radius: 10px; padding: 10px 14px; }
.tile-label { font-size: 0.78rem; color: var(--ink-2); text-transform: uppercase; letter-spacing: 0.04em; }
.tile-value { font-size: 1.6rem; font-weight: 650; font-variant-numeric: tabular-nums; }
.tile-sub { font-size: 0.8rem; color: var(--ink-2); }

.table-wrap { overflow-x: auto; margin: 8px 0; -webkit-overflow-scrolling: touch; }
table { border-collapse: collapse; width: 100%; font-size: 0.9rem; font-variant-numeric: tabular-nums; }
th, td { padding: 6px 10px; border-bottom: 1px solid var(--line); text-align: left; white-space: nowrap; }
th { font-size: 0.78rem; color: var(--ink-2); font-weight: 600; text-transform: uppercase; letter-spacing: 0.03em; }
.num { text-align: right; }
tbody tr:hover { background: var(--surface); }
table.sortable th { cursor: pointer; user-select: none; }
table.sortable th:hover { color: var(--ink); }
th[aria-sort="ascending"]::after { content: " ▲"; }
th[aria-sort="descending"]::after { content: " ▼"; }
.up { color: var(--up); } .down { color: var(--down); }
.pos { display: inline-block; min-width: 1.6em; padding-right: 6px; border-right: 3px solid transparent; }
.pos.z-po { border-right-color: var(--zone-po); } .pos.z-pi { border-right-color: var(--zone-pi); }
.form { display: inline-flex; gap: 2px; }
.res { font-style: normal; font-size: 0.72rem; font-weight: 700; width: 1.45em; text-align: center;
  border-radius: 4px; line-height: 1.5; }
.res.w { background: var(--win); color: var(--win-ink); } .res.l { background: var(--loss); color: var(--loss-ink); }

figure { margin: 20px 0; }
figcaption { font-size: 0.82rem; margin-top: 4px; }
.legend { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 0.82rem; color: var(--ink-2); margin-bottom: 4px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.sw { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: var(--base); }
.sw.hi, .sw.up { background: var(--accent); } .sw.down { background: var(--down); }

.chart-wrap { overflow-x: auto; -webkit-overflow-scrolling: touch; }
.chart-wrap svg.chart { min-width: 560px; }
svg.chart .ref-label { paint-order: stroke; stroke: var(--bg); stroke-width: 3px; }
svg.chart { width: 100%; height: auto; display: block; overflow: visible; }
svg.chart text { fill: var(--ink-2); font-size: 11px; font-family: inherit; }
svg.chart .label, svg.chart .value { fill: var(--ink); font-size: 11px; }
svg.chart .name { fill: var(--ink); font-size: 12px; }
svg.chart .panel-title { fill: var(--ink); font-weight: 600; font-size: 12px; }
svg.chart .axis-label { font-size: 11.5px; }
svg.chart .grid { stroke: var(--line); stroke-width: 1; }
svg.chart .zero { stroke: var(--ink-2); stroke-width: 1; }
svg.chart .ref { stroke: var(--ink-2); stroke-width: 1; stroke-dasharray: 4 3; }
svg.chart .trend { fill: none; stroke: var(--base); stroke-width: 2; }
svg.chart .dot { fill: var(--base); stroke: var(--bg); stroke-width: 1.5; }
svg.chart .dot.hi, svg.chart .dot.up { fill: var(--accent); stroke-width: 2; }
svg.chart .dot.down { fill: var(--down); stroke-width: 2; }
svg.chart .bar { stroke-width: 2.5; stroke-linecap: round; }
svg.chart .bar.up { stroke: var(--up); } svg.chart .bar.down { stroke: var(--down); }
svg.chart .hit { fill: transparent; }
svg.chart .mark { cursor: default; outline: none; }
svg.chart .mark:hover .dot, svg.chart .mark:focus .dot { stroke: var(--ink); }
svg.chart .row:hover .hit, svg.chart .row:focus .hit { fill: var(--surface); }

#tip { position: fixed; z-index: 10; pointer-events: none; max-width: min(320px, calc(100vw - 24px));
  background: var(--ink); color: var(--bg); font-size: 0.8rem; line-height: 1.4; padding: 6px 9px;
  border-radius: 6px; box-shadow: 0 2px 10px rgba(0,0,0,0.2); }

.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 12px; }
.card { display: block; text-decoration: none; color: var(--ink); background: var(--surface);
  border: 1px solid transparent; border-radius: 12px; padding: 12px 14px; }
.card:hover { border-color: var(--accent); }
.card-title { font-weight: 650; font-size: 1.05rem; }
.card-meta { color: var(--ink-2); font-size: 0.82rem; margin-bottom: 6px; }
.card-line { font-size: 0.86rem; display: grid; grid-template-columns: 5.6em 1fr; gap: 6px; }
.card-line .k { color: var(--ink-2); }

.pill { display: inline-block; text-decoration: none; padding: 6px 14px; border: 1px solid var(--accent);
  border-radius: 999px; font-size: 0.9rem; }
.pill:hover { background: var(--surface); }

.controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; margin: 10px 0; font-size: 0.88rem; }
.controls label { display: inline-flex; align-items: center; gap: 6px; color: var(--ink-2); }
select, .seg button, .link-btn { font: inherit; font-size: 0.88rem; color: var(--ink); background: var(--bg);
  border: 1px solid var(--line); border-radius: 8px; padding: 5px 9px; }
select { max-width: 100%; }
.seg { display: inline-flex; }
.seg button { border-radius: 0; margin-left: -1px; cursor: pointer; }
.seg button:first-child { border-radius: 8px 0 0 8px; margin-left: 0; }
.seg button:last-child { border-radius: 0 8px 8px 0; }
.seg button[aria-pressed="true"] { background: var(--accent); border-color: var(--accent); color: #fff; }
.link-btn { cursor: pointer; color: var(--accent); }
.link-btn:hover, .seg button:hover { border-color: var(--accent); }
.controls[hidden], [hidden] { display: none !important; }
.check { cursor: pointer; }
input[type="number"], input[type="search"] { font: inherit; font-size: 0.88rem; color: var(--ink); background: var(--bg);
  border: 1px solid var(--line); border-radius: 8px; padding: 5px 9px; }
input[type="number"] { width: 5.5em; } input[type="search"] { width: 12em; }
svg.chart .hbar { fill: var(--accent); }

.court-fig { max-width: 720px; margin: 8px 0; }
.court-layout { display: grid; grid-template-columns: minmax(0, 600px) minmax(300px, 1fr); gap: 20px; align-items: start; }
.zone-panel { background: var(--surface); border-radius: 12px; padding: 12px 14px; position: sticky; top: 12px;
  max-height: calc(100vh - 24px); overflow-y: auto; margin-top: 8px; }
.zone-panel h3 { margin: 0; }
.zone-panel .panel-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.zone-panel table { font-size: 0.85rem; } .zone-panel th, .zone-panel td { padding: 5px 6px; }
.zone-panel tr.muted td { color: var(--ink-2); }
.zone-panel td:first-child { white-space: normal; }
.zone-panel .seg { margin: 4px 0 6px; }
@media (max-width: 900px) { .court-layout { grid-template-columns: 1fr; } .zone-panel { position: static; max-height: none; } }
svg.court .pick { cursor: pointer; }
svg.court .hex.sel, svg.court .zone-badge.sel { stroke: var(--ink); stroke-width: 9; }
tr.pick { cursor: pointer; } tr.pick.sel td { background: var(--surface); font-weight: 600; }
svg.court { background: var(--surface); border-radius: 10px; }
svg.court .court-lines * { fill: none; stroke: var(--ink-2); stroke-width: 4; opacity: 0.7; }
svg.court .hex { stroke: var(--surface); stroke-width: 3; }
svg.court .mark:hover .hex, svg.court .mark:focus .hex, svg.court .mark:hover .zone-badge { stroke: var(--ink); stroke-width: 5; }
.cm2 { --heat: var(--down); } .cm1 { --heat: color-mix(in srgb, var(--down) 55%, var(--base)); }
.c0 { --heat: var(--base); } .cp1 { --heat: color-mix(in srgb, var(--up) 55%, var(--base)); } .cp2 { --heat: var(--up); }
svg.court .hex, svg.court .zone-badge { fill: var(--heat); }
svg.court .zone-badge { opacity: 0.92; }
svg.court text.zone-pct { fill: #fff; font-size: 40px; font-weight: 700; }
svg.court text.zone-n { fill: #fff; font-size: 28px; }
svg.court .shot { stroke-width: 3; }
svg.court .shot.made { fill: var(--accent); stroke: var(--surface); }
svg.court .shot.miss { fill: none; stroke: var(--down); opacity: 0.75; }
.sw.heat { background: var(--heat); border-radius: 2px; }
.sw.dotsw.made { background: var(--accent); } .sw.dotsw.miss { background: none; border: 2px solid var(--down); }
svg.chart .row:hover .hbar, svg.chart .row:focus .hbar { fill: var(--ink); }
.controls.inline { display: inline-flex; margin: 0; }
table.tsort th { cursor: pointer; user-select: none; }
table.tsort th:hover { color: var(--ink); }
th.keepcase { text-transform: none; }
tfoot td { font-weight: 600; border-top: 2px solid var(--line); color: var(--ink-2); }
details.filters { border: 1px solid var(--line); border-radius: 10px; padding: 4px 12px; margin: 10px 0; }
details.filters > summary { cursor: pointer; padding: 6px 0; font-size: 0.9rem; list-style-position: inside; }
details.filters > summary .filters-title { font-weight: 600; color: var(--ink); }
details.filters[open] > summary { border-bottom: 1px solid var(--line); margin-bottom: 4px; }
.teams-pick summary { cursor: pointer; color: var(--accent); font-size: 0.9rem; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.chip { font-size: 0.84rem; border: 1px solid var(--line); border-radius: 999px; padding: 3px 10px; cursor: pointer; }
figure h3 { margin-top: 8px; }
svg.chart .bar.flat { stroke: var(--base); }
.site-bar { border-bottom: 1px solid var(--line); background: var(--surface); }
.site-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 20px; padding: 0 max(16px, calc((100% - 1120px) / 2 + 16px)); }
.site-name { font-weight: 700; color: var(--ink); text-decoration: none; padding: 12px 0; }
.tabs { display: flex; gap: 2px; overflow-x: auto; }
.tabs a { padding: 12px 12px 10px; color: var(--ink-2); text-decoration: none; font-weight: 600; font-size: 0.92rem;
  border-bottom: 2px solid transparent; white-space: nowrap; }
.tabs a:hover { color: var(--ink); }
.tabs a[aria-current="page"] { color: var(--ink); border-bottom-color: var(--accent); }
.theme-switch { margin-left: auto; display: inline-flex; align-items: center; gap: 6px; padding: 6px 0;
  background: none; border: 0; color: var(--ink-2); font: inherit; font-size: 0.9rem; cursor: pointer; }
.theme-switch:hover { color: var(--ink); }
.theme-switch:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 4px; }
.theme-track { position: relative; width: 34px; height: 20px; border-radius: 999px; background: var(--line);
  transition: background 0.15s; }
.theme-knob { position: absolute; top: 2px; left: 2px; width: 16px; height: 16px; border-radius: 50%;
  background: var(--bg); box-shadow: 0 1px 2px rgba(0, 0, 0, 0.3); transition: transform 0.15s; }
.theme-switch[aria-checked="true"] .theme-track { background: var(--accent); }
.theme-switch[aria-checked="true"] .theme-knob { transform: translateX(14px); }
@media (prefers-reduced-motion: reduce) { .theme-track, .theme-knob { transition: none; } }
@media (max-width: 900px) {  /* keep the search and the switch beside the site name when the tabs wrap */
  .site-name { flex: 1 0 auto; } .theme-switch { order: 1; } .tabs { order: 2; flex-basis: 100%; }
}
.crumbs a[aria-current] { color: var(--ink); text-decoration: none; font-weight: 600; }
.sw.zone-po { background: var(--zone-po); border-radius: 2px; } .sw.zone-pi { background: var(--zone-pi); border-radius: 2px; }
svg.race .band.po { fill: var(--zone-po); opacity: 0.08; } svg.race .band.pi { fill: var(--zone-pi); opacity: 0.12; }
svg.race .track { fill: none; stroke: var(--base); stroke-width: 1.5; opacity: 0.45; }
svg.race .dot { fill: var(--base); stroke: none; opacity: 0.6; }
svg.race .line.hi .track { stroke: var(--accent); stroke-width: 2.5; opacity: 1; }
svg.race .line.hi .dot { fill: var(--accent); opacity: 1; stroke: var(--bg); stroke-width: 1.5; }
svg.race .line { cursor: pointer; }
svg.race .line:hover .track { stroke: var(--ink); opacity: 1; stroke-width: 2.5; }
svg.race .line:hover .dot { fill: var(--ink); opacity: 1; }
svg.race .name { fill: var(--ink-2); font-size: 11px; }
svg.race .name.strong { fill: var(--ink); font-weight: 600; }
svg.chart .halo { paint-order: stroke; stroke: var(--bg); stroke-width: 3px; }

.team-cards { grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); margin-top: 12px; }
.tcard-head { display: flex; align-items: baseline; gap: 8px; }
.tcard-head .card-title { flex: 1; }
.tcard-rec { font-variant-numeric: tabular-nums; font-weight: 600; }
.tcard-foot { margin-top: 8px; min-height: 1.2em; }
.tcard.tc { background: var(--tc); color: var(--tc-ink); border: 0; border-top: 5px solid var(--tc-accent);
  box-shadow: inset 0 0 0 1px rgba(127,127,127,0.25); padding-top: 8px; transition: transform 0.12s; }
.tcard.tc:hover { transform: translateY(-2px); box-shadow: inset 0 0 0 1px rgba(127,127,127,0.25), 0 4px 14px rgba(0,0,0,0.18); }
.tcard.tc .pos { background: var(--bg); color: var(--ink); border-radius: 6px; padding: 0 6px; text-align: center; }
.tcard.tc .ranks { color: var(--ink); }
.tcard.tc .rk { box-shadow: 0 1px 2px rgba(0,0,0,0.15); }
.ranks { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 8px; }
.page-head .ranks { max-width: 420px; margin: 12px 0; }
.rk { background: var(--bg); border-radius: 8px; padding: 6px 8px; display: flex; flex-direction: column;
  border-left: 3px solid var(--line); }
.rk.good { border-left-color: var(--up); } .rk.bad { border-left-color: var(--down); }
.rk-label { font-size: 0.72rem; color: var(--ink-2); text-transform: uppercase; letter-spacing: 0.04em; }
.rk-num { font-size: 1.25rem; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.2; }
.rk.good .rk-num { color: var(--up); } .rk.bad .rk-num { color: var(--down); }
.rk-val { font-size: 0.78rem; color: var(--ink-2); font-variant-numeric: tabular-nums; }
.page-head .rk { background: var(--surface); }
.sw.good { background: var(--up); border-radius: 2px; } .sw.bad { background: var(--down); border-radius: 2px; }
.subtabs { display: flex; gap: 4px; margin: 16px 0 0; border-bottom: 1px solid var(--line); }
.subtabs a { padding: 8px 14px; text-decoration: none; color: var(--ink-2); font-weight: 600; font-size: 0.92rem;
  border-bottom: 2px solid transparent; margin-bottom: -1px; }
.subtabs a:hover { color: var(--ink); }
.subtabs a[aria-current="page"] { color: var(--ink); border-bottom-color: var(--accent); }
h1 .muted { font-weight: 400; }
main[data-team] > section:first-child > h2:first-child { border-top: 0; margin-top: 16px; }

.pcards { display: grid; grid-template-columns: repeat(auto-fill, minmax(460px, 1fr)); gap: 14px; }
@media (max-width: 560px) { .pcards { grid-template-columns: 1fr; } }
.pcard { background: var(--surface); border-radius: 12px; padding: 12px 14px; }
.pcard-head { font-size: 0.8rem; }
.pteams { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 8px; margin-top: 6px; }
.pteam { display: flex; align-items: baseline; gap: 8px; color: var(--ink-2); }
.pteam.right { justify-content: flex-end; }
.pteam .pname { font-weight: 650; font-size: 1.05rem; }
.pteam.fav { color: var(--ink); } .pteam.fav .ppct { color: var(--accent); }
.ppct { font-weight: 700; font-variant-numeric: tabular-nums; font-size: 1.05rem; }
.pscore { font-variant-numeric: tabular-nums; color: var(--ink-2); font-weight: 600; }
.pbar { height: 8px; border-radius: 4px; background: var(--down); overflow: hidden; margin: 6px 0 8px; opacity: 0.85; }
.pbar span { display: block; height: 100%; background: var(--accent); }
.pverdict { font-size: 0.88rem; }
.pkey { font-size: 0.88rem; background: var(--bg); border-radius: 8px; padding: 8px 10px; margin: 8px 0; }
.pkey .k { display: block; font-size: 0.72rem; color: var(--ink-2); text-transform: uppercase; letter-spacing: 0.04em; }
.rk-inline { font-weight: 700; }
.ptable { font-size: 0.84rem; } .ptable th, .ptable td { padding: 5px 6px; white-space: normal; }
.ptable tbody th { text-transform: none; font-size: 0.8rem; }
.ptable td.num { text-align: left; }
svg.margin-hist { max-width: 560px; }
svg.chart .hbar.up { fill: var(--up); } svg.chart .hbar.down { fill: var(--down); }
svg.chart .mark:hover .hbar { fill: var(--ink); }
table.simbox td:first-child { white-space: nowrap; }
.simgame h2 { margin-top: 48px; }

@media (min-width: 901px) {  /* eight tabs: keep the bar on one line, the tabs scroll if they must */
  .site-bar { flex-wrap: nowrap; column-gap: 12px; } .site-name { white-space: nowrap; flex: none; }
  .tabs { min-width: 0; } .tabs a { padding-left: 8px; padding-right: 8px; } .theme-switch, .search-btn { flex: none; }
}
td.pj { min-width: 3.2em; } td.pj-strong { color: #fff; font-weight: 600; }
table.pj-grid { font-size: 0.8rem; } table.pj-grid th, table.pj-grid td { padding: 4px 5px; }
table.pj-grid td.pj { min-width: 2.6em; } th.pj-po { border-bottom: 3px solid var(--zone-po); } th.pj-pi { border-bottom: 3px solid var(--zone-pi); }
svg.chart .tr-bar { fill: var(--accent); opacity: 0.8; } svg.chart .tr-bar.recon { opacity: 0.35; }
svg.chart .mark:hover .tr-bar, svg.chart .mark:focus .tr-bar { opacity: 1; }
svg.chart .tr-run { fill: none; stroke: var(--ink); stroke-width: 2; }
.plink { font: inherit; color: var(--accent); background: none; border: 0; padding: 0; cursor: pointer; text-align: left; }
.plink:hover { text-decoration: underline; }
svg.chart .plink-svg { cursor: pointer; }
dialog.pc { width: min(980px, calc(100vw - 24px)); max-height: calc(100vh - 24px); padding: 0; border: 1px solid var(--line);
  border-radius: 14px; background: var(--bg); color: var(--ink); box-shadow: 0 10px 40px rgba(0,0,0,0.35); }
dialog.pc::backdrop { background: rgba(0,0,0,0.45); }
.pc-card { padding: 16px 20px 20px; }
.pc-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.pc-name { margin: 0; padding: 0; border: 0; font-size: 1.5rem; }
.pc-close { font: inherit; font-size: 1.6rem; line-height: 1; background: none; border: 0; color: var(--ink-2); cursor: pointer;
  padding: 2px 8px; border-radius: 8px; }
.pc-close:hover { color: var(--ink); background: var(--surface); }
.pc-tiles { grid-template-columns: repeat(auto-fit, minmax(105px, 1fr)); }
.pc-tiles .tile-value { font-size: 1.3rem; }
.pc-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 20px; }
@media (max-width: 760px) { .pc-grid { grid-template-columns: 1fr; } }
.pc-sec h3 { margin: 16px 0 8px; }
.pc-sec-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
.pc-sec-head h3 { margin: 16px 0 8px; }
.pc-ranks { display: grid; gap: 4px; }
.pc-rank { display: grid; grid-template-columns: 7.5em 1fr 2.2em 3.4em; align-items: center; gap: 8px; font-size: 0.86rem; }
.pc-rank-num { font-weight: 700; text-align: right; font-variant-numeric: tabular-nums; }
.pc-rank-val { text-align: right; font-variant-numeric: tabular-nums; }
.pc-bar { height: 10px; background: var(--surface); border-radius: 5px; overflow: hidden; }
.pc-bar span { display: block; height: 100%; background: var(--base); border-radius: 5px; }
.pc-bar span.good { background: var(--up); } .pc-bar span.bad { background: var(--down); }
.pc-note { font-size: 0.8rem; }
.pc-court svg.court { max-width: 460px; }
svg.chart .pc-gbar.w { fill: var(--up); opacity: 0.75; } svg.chart .pc-gbar.l { fill: var(--down); opacity: 0.75; }
svg.chart .pc-roll { fill: none; stroke: var(--ink); stroke-width: 2; }
svg.chart .mark:hover .pc-gbar, svg.chart .mark:focus .pc-gbar { opacity: 1; }
@media (max-width: 600px) {
  .pc-card { padding: 12px 12px 16px; }
  .pc-tiles { grid-template-columns: repeat(4, 1fr); gap: 6px; }
  .pc-tiles .tile { padding: 6px 8px; } .pc-tiles .tile-value { font-size: 1.05rem; }
  .pc-tiles .tile-label { font-size: 0.66rem; } .pc-tiles .tile-sub { display: none; }
}
.pc-log { font-size: 0.84rem; } .pc-log th, .pc-log td { padding: 4px 7px; }

/* site-wide search: button in the site bar, dialog built by site.js */
.search-btn { margin-left: auto; display: inline-flex; align-items: center; gap: 6px; font: inherit; font-size: 0.88rem;
  color: var(--ink-2); background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 5px 8px; cursor: pointer; }
.search-btn:hover { color: var(--ink); border-color: var(--accent); }
.search-btn:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.search-btn + .theme-switch { margin-left: 0; }
.search-label { display: none; }  /* icon and "/" only: the eight tabs need the room */
.search-kbd, .search-close { font: inherit; font-size: 0.75rem; color: var(--ink-2); border: 1px solid var(--line);
  border-radius: 4px; padding: 0 5px; background: var(--surface); }
dialog.search-dlg { width: min(560px, calc(100vw - 24px)); margin: 10vh auto auto; padding: 0; border: 1px solid var(--line);
  border-radius: 12px; background: var(--bg); color: var(--ink); box-shadow: 0 10px 40px rgba(0,0,0,0.35); }
dialog.search-dlg::backdrop { background: rgba(0,0,0,0.45); }
.search-box { display: flex; align-items: center; gap: 8px; padding: 10px 12px; border-bottom: 1px solid var(--line); }
.search-box input[type="search"] { flex: 1; width: auto; min-width: 0; font-size: 1rem; border: 0; padding: 6px 2px;
  background: transparent; outline: none; }
.search-close { cursor: pointer; padding: 2px 6px; }
.search-results { list-style: none; margin: 0; padding: 4px 0; max-height: min(60vh, 520px); overflow-y: auto; }
.search-results li { margin: 0; }
.search-results a { display: grid; grid-template-columns: 4em 1fr; column-gap: 10px; padding: 7px 14px;
  text-decoration: none; color: var(--ink); }
.search-results li[aria-selected="true"] a { background: var(--surface); }
.search-kind { grid-row: span 2; align-self: center; font-size: 0.72rem; color: var(--ink-2); text-transform: uppercase;
  letter-spacing: 0.04em; }
.search-name { font-weight: 600; }
.search-meta { font-size: 0.8rem; color: var(--ink-2); }
.search-status { margin: 0; padding: 4px 14px 10px; font-size: 0.82rem; }
.search-status:empty { display: none; }

/* phones */
@media (max-width: 900px) {
  .search-btn { order: 1; margin-left: 0; padding: 6px 9px; } .search-kbd { display: none; }
  .site-name { flex: 1 0 auto; } .theme-switch { order: 1; margin-left: 4px; }
}
.tabs { scrollbar-width: none; } .tabs::-webkit-scrollbar { display: none; }
.tabs.overflow:not(.at-end) { -webkit-mask-image: linear-gradient(to right, #000 calc(100% - 32px), transparent);
  mask-image: linear-gradient(to right, #000 calc(100% - 32px), transparent); }
@media (hover: none) { .search-kbd { display: none; } }
@media (max-width: 700px) {
  /* the long tables keep the rank and name in view while the numbers scroll */
  #player-table th:nth-child(1), #player-table td:nth-child(1), #team-table th:nth-child(1), #team-table td:nth-child(1) {
    position: sticky; left: 0; z-index: 1; background: var(--bg); width: 2.4em; min-width: 2.4em; max-width: 2.4em; padding-right: 4px; }
  #player-table th:nth-child(2), #player-table td:nth-child(2), #team-table th:nth-child(2), #team-table td:nth-child(2) {
    position: sticky; left: 2.4em; z-index: 1; background: var(--bg); box-shadow: 1px 0 0 var(--line); }
  #player-table td:nth-child(2) { max-width: 9.5em; overflow: hidden; text-overflow: ellipsis; }
  #player-table tbody tr:hover td, #team-table tbody tr:hover td { background: var(--surface); }
  .tiles:not(.pc-tiles) { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
  .tile { padding: 7px 9px; } .tile-value { font-size: 1.2rem; } .tile-label { font-size: 0.68rem; }
  .tile-sub { font-size: 0.72rem; }
  .pteams { grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); }
  .pteam { flex-wrap: wrap; column-gap: 6px; row-gap: 0; min-width: 0; }
  .pteam .pname { font-size: 0.98rem; }
  .controls { gap: 8px 10px; }
  .page-head { padding-top: 16px; }
  h2 { margin-top: 28px; }
}

@media (max-width: 600px) {
  body { font-size: 14px; }
  h1 { font-size: 1.4rem; }
  th, td { padding: 5px 7px; }
}
"""

JS = """\
// Tooltips for chart marks (hover, keyboard focus, tap), click-to-sort tables and the light / dark switch.
(function () {
  const root = document.documentElement;
  const dark = window.matchMedia('(prefers-color-scheme: dark)');
  function isDark() {
    const t = root.getAttribute('data-theme');
    return t ? t === 'dark' : dark.matches;
  }
  const switches = document.querySelectorAll('.theme-switch');
  function sync() { switches.forEach(function (b) { b.setAttribute('aria-checked', isDark() ? 'true' : 'false'); }); }
  switches.forEach(function (b) {
    b.addEventListener('click', function () {
      const next = isDark() ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('elstats-theme', next); } catch (e) {}
      sync();
    });
  });
  if (dark.addEventListener) dark.addEventListener('change', sync);
  sync();

  const tip = document.getElementById('tip');
  function show(el, x, y) {
    tip.textContent = el.getAttribute('data-tip');
    tip.hidden = false;
    const r = tip.getBoundingClientRect();
    let left = x + 14, top = y + 14;
    if (left + r.width > window.innerWidth - 8) left = x - r.width - 14;
    if (left < 8) left = 8;
    if (top + r.height > window.innerHeight - 8) top = y - r.height - 14;
    tip.style.left = left + 'px'; tip.style.top = top + 'px';
  }
  function hide() { if (tip) tip.hidden = true; }
  if (tip) {
    // delegated, so marks drawn later by page scripts get tooltips too
    const target = function (e) { return e.target.closest ? e.target.closest('[data-tip]') : null; };
    document.addEventListener('pointermove', function (e) {
      const el = target(e);
      if (el) show(el, e.clientX, e.clientY); else hide();
    });
    document.addEventListener('focusin', function (e) {
      const el = target(e);
      if (!el) return;
      const b = el.getBoundingClientRect(); show(el, b.left + b.width / 2, b.top + b.height / 2);
    });
    document.addEventListener('focusout', hide);
    window.addEventListener('scroll', hide, { passive: true });
  }

  function value(td) {
    const t = td.textContent.trim().replace('\\u2212', '-').replace('%', '');
    if (t === '' || t === '\\u2013') return null;
    const m = t.match(/^[-+]?\\d+(\\.\\d+)?/);
    return m && /^[-+]?[\\d.]+(\\u2013\\d+)?$/.test(t.split(' ')[0]) ? parseFloat(m[0]) : t.toLowerCase();
  }
  document.querySelectorAll('table.sortable').forEach(function (table) {
    const ths = table.querySelectorAll('th');
    ths.forEach(function (th, i) {
      th.tabIndex = 0;
      function sort() {
        const desc = th.getAttribute('aria-sort') !== 'descending';
        ths.forEach(function (h) { h.removeAttribute('aria-sort'); });
        th.setAttribute('aria-sort', desc ? 'descending' : 'ascending');
        const body = table.tBodies[0];
        const rows = Array.from(body.rows);
        rows.sort(function (a, b) {
          const x = value(a.cells[i]), y = value(b.cells[i]);
          if (x === null) return 1; if (y === null) return -1;
          const c = (typeof x === 'number' && typeof y === 'number') ? x - y : String(x).localeCompare(String(y));
          return desc ? -c : c;
        });
        rows.forEach(function (r) { body.appendChild(r); });
      }
      th.addEventListener('click', sort);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); sort(); } });
    });
  });
})();
// Site-wide search: the button in the site bar (or the / key) opens a dialog; the index of every
// team and player (assets/search-index.js, see elstats/search.py) loads the first time it opens.
(function () {
  const btn = document.querySelector('.search-btn');
  if (!btn) return;
  const root = btn.getAttribute('data-root') || '';
  let dlg, input, list, status, hits = [], active = -1, loading = false;
  function fold(s) { return s.normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase(); }
  function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function build() {
    dlg = el('dialog', 'search-dlg');
    dlg.setAttribute('aria-label', 'Search players and teams');
    const box = el('div', 'search-box');
    input = el('input');
    input.type = 'search'; input.placeholder = 'Search players and teams'; input.autocomplete = 'off';
    input.setAttribute('role', 'combobox'); input.setAttribute('aria-controls', 'search-results');
    input.setAttribute('aria-expanded', 'true'); input.setAttribute('aria-label', 'Search players and teams');
    const close = el('button', 'search-close', 'Esc'); close.type = 'button'; close.setAttribute('aria-label', 'Close search');
    close.addEventListener('click', function () { dlg.close(); });
    box.appendChild(input); box.appendChild(close);
    list = el('ul', 'search-results'); list.id = 'search-results'; list.setAttribute('role', 'listbox');
    status = el('p', 'search-status muted'); status.setAttribute('aria-live', 'polite');
    dlg.appendChild(box); dlg.appendChild(list); dlg.appendChild(status);
    document.body.appendChild(dlg);
    dlg.addEventListener('click', function (e) { if (e.target === dlg) dlg.close(); });  // click on the backdrop
    input.addEventListener('input', run);
    input.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (hits.length) mark((active + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % hits.length);
      } else if (e.key === 'Enter' && hits.length) {
        e.preventDefault();
        location.href = hits[Math.max(active, 0)].href;
      }
    });
  }
  function load(done) {
    if (window.EL_SEARCH) { done(); return; }
    if (loading) return;
    loading = true;
    status.textContent = 'Loading\\u2026';
    const s = document.createElement('script');
    s.src = btn.getAttribute('data-index');
    s.onload = function () { loading = false; done(); };
    s.onerror = function () { loading = false; status.textContent = 'Search is not available right now.'; };
    document.head.appendChild(s);
  }
  let items = null;
  function index() {
    if (items) return items;
    const X = window.EL_SEARCH, seasons = X.seasons;
    items = [];
    X.teams.forEach(function (t) {
      const s = seasons[t[3]];
      items.push({ kind: 'Team', name: t[2] === t[1] ? t[1] : t[1] + ' \\u00b7 ' + t[2], key: fold(t[1] + ' ' + t[2] + ' ' + t[0]),
        meta: t[3] ? 'Last in ' + s[1] : s[1], href: root + s[0] + '/team-' + t[0] + '.html', rank: 0, season: t[3] });
    });
    X.players.forEach(function (p) {
      const s = seasons[p[2]];
      items.push({ kind: 'Player', name: p[0], key: fold(p[0]), meta: p[3] + ' \\u00b7 ' + s[1] + (p[4] > 1 ? ' \\u00b7 ' + p[4] + ' seasons' : ''),
        href: root + s[0] + '/players.html#player-' + encodeURIComponent(p[1]), rank: 1, season: p[2] });
    });
    return items;
  }
  function score(it, q, words) {
    // every typed word must start a word of the name; the whole query starting the name ranks first
    const parts = it.key.split(/[^a-z0-9]+/);
    for (let i = 0; i < words.length; i++) {
      if (!parts.some(function (w) { return w.indexOf(words[i]) === 0; })) return -1;
    }
    return (it.key.indexOf(q) === 0 ? 0 : 10) + it.rank * 2 + it.season;
  }
  function run() {
    if (!window.EL_SEARCH) { load(run); return; }
    const q = fold(input.value.trim());
    list.textContent = '';
    hits = []; active = -1;
    if (!q) { status.textContent = 'Type a player or team name.'; return; }
    const words = q.split(/[^a-z0-9]+/).filter(Boolean);
    const found = [];
    index().forEach(function (it) { const s = score(it, q, words); if (s >= 0) found.push([s, it]); });
    found.sort(function (a, b) { return a[0] - b[0] || a[1].name.localeCompare(b[1].name); });
    found.slice(0, 12).forEach(function (f, i) {
      const it = f[1];
      const li = el('li'); li.setAttribute('role', 'option'); li.id = 'search-hit-' + i;
      const a = el('a'); a.href = it.href; a.tabIndex = -1;
      a.appendChild(el('span', 'search-kind', it.kind));
      a.appendChild(el('span', 'search-name', it.name));
      a.appendChild(el('span', 'search-meta', it.meta));
      a.addEventListener('mousemove', function () { mark(i); });
      a.addEventListener('click', function () { if (a.pathname === location.pathname) dlg.close(); });
      li.appendChild(a); list.appendChild(li);
      hits.push(a);
    });
    status.textContent = found.length ? (found.length > 12 ? 'Top 12 of ' + found.length + ' matches' : '') : 'No players or teams match.';
    if (hits.length) mark(0);
  }
  function mark(i) {
    if (active >= 0 && hits[active]) hits[active].parentNode.removeAttribute('aria-selected');
    active = i;
    hits[i].parentNode.setAttribute('aria-selected', 'true');
    input.setAttribute('aria-activedescendant', hits[i].parentNode.id);
    hits[i].scrollIntoView({ block: 'nearest' });
  }
  function open() {
    if (!dlg) build();
    if (!dlg.open) dlg.showModal();
    input.select();
    run();
  }
  btn.addEventListener('click', open);
  document.addEventListener('keydown', function (e) {
    const t = e.target, typing = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    if (e.key === '/' && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); open(); }
  });
})();

// Narrow screens: the tab row scrolls sideways. Fade its cut edge and bring the current tab into view.
(function () {
  const tabs = document.querySelector('.tabs');
  if (!tabs) return;
  const cur = tabs.querySelector('a[aria-current="page"]');
  function fit() {
    const over = tabs.scrollWidth > tabs.clientWidth + 1;
    tabs.classList.toggle('overflow', over);
    tabs.classList.toggle('at-end', tabs.scrollLeft + tabs.clientWidth >= tabs.scrollWidth - 2);
    return over;
  }
  if (fit() && cur) {
    const t = tabs.getBoundingClientRect(), c = cur.getBoundingClientRect();
    if (c.left < t.left || c.right > t.right - 28) tabs.scrollLeft += c.left - t.left - (t.width - c.width) / 2;
  }
  fit();
  tabs.addEventListener('scroll', fit, { passive: true });
  window.addEventListener('resize', fit);
})();
"""
