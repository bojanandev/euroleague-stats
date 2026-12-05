# euroleague-stats

Personal EuroLeague analysis: round-by-round (gameday) look at the current season,
with past seasons for context.

This repo currently holds the data pipeline (step 1), the gameday refresh with advanced stats (step 2)
and round reports published as a web page (step 3). It pulls from the official
EuroLeague APIs (free, no key) and saves clean tables for the current season plus
the three before it.

## What you get

| table | grain |
|---|---|
| `games` | one row per scheduled game: date, teams, score, quarters, venue, referees |
| `team_boxscores` | one row per team per game |
| `player_boxscores` | one row per player per game |
| `play_by_play` | every logged event with running score and game clock |
| `shots` | every shot / free throw with court coordinates |
| `standings` | regular-season table after every round |
| `team_advanced` | per team per game: possessions, pace, offensive/defensive/net rating, four factors |
| `player_advanced` | per player per game: usage, TS%, eFG%, assist/rebound/steal/block rates |
| `team_form` | per team per game: season-to-date and last-5-games ratings |
| `player_season` | per player: totals, per-game averages and advanced rates for the regular season and postseason |
| `people` | per player: position, height, birth date, nationality, latest club |

Column definitions: [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md) for the base tables and
[docs/ADVANCED_STATS.md](docs/ADVANCED_STATS.md) for the advanced ones, with formulas.

Tables are Parquet files in `data/processed/<season>/`, e.g. `data/processed/E2026/shots.parquet`
(season codes use the start year, so `E2026` = 2026-27).

```python
from elstats import load

games = load("games", "E2026")
players = load("player_boxscores")             # all seasons
round14 = players[(players.season == "E2026") & (players.phase == "RS") & (players["round"] == 14)]
```

## Running it

```bash
pip install -r requirements.txt

python -m elstats refresh                    # after a gameday: new games in, all stats recalculated
python -m elstats sync                       # current season + 3 past ones (first run takes about an hour)
python -m elstats sync --seasons 2025 2026   # specific seasons
python -m elstats build                      # rebuild tables from the local raw cache, no network
python -m elstats pages                      # standings, player, team and shot pages for every season, no network
```

`sync` is incremental. Raw API responses are cached in `data/raw/` (git-ignored); a finished
game's box score, play-by-play and shots never change, so they are downloaded once. Each run
re-reads the schedule, fetches only newly played games, refreshes standings for any round that
was incomplete, then rebuilds the season's tables, advanced stats included.

A scheduled workflow (`.github/workflows/refresh.yml`) runs `refresh` every day at 23:00 UTC (midnight Berlin),
commits any new data and pages to `main` and publishes the site. Start it by hand from the
Actions tab ("Daily data refresh" > Run workflow) after a late game.

`refresh` does that for the current season and prints what changed:

```
E2026 refresh: 10 new game(s), 150/380 played this season.

RS round 15:
  BES 76-88 PRS
  ...

Latest round: RS round 15, 10/10 played (complete).
Next: RS round 16, 10 games from Tue 08 Dec 2026.
```

The EuroLeague CDN rate-limits bursts (HTTP 429), so requests are throttled to just over one per
second and retried with backoff. Any game whose feeds still fail is reported at the end and
picked up again on the next run.

## Round report website

`refresh` finishes by writing a web page for the latest complete round to
`site/<season>/round-<nn>.html` and updating the round list at `site/rounds.html`. Pages are plain
HTML with interactive charts (hover or tap a mark for details, click a table column to sort) and
follow the system's light or dark mode until you flip the switch at the top right, which the browser
remembers. The search button next to it (or the `/` key) finds any player or team from every season:
a team opens its page, a player their player card. Open `site/index.html` locally, or see the published copy
on GitHub Pages: a workflow (`.github/workflows/pages.yml`) publishes `site/` whenever it changes
on main.

```bash
python -m elstats report                     # rebuild the latest complete round's page, no network
python -m elstats report --round 14          # a specific round
python -m elstats report --all               # every complete round of the season
python -m elstats report --season 2025 --all # a past season
python -m elstats refresh --no-report        # refresh without touching the site
```

Each round page has:

- **Results**: scores, margins, pace and each game's top performer; home record, average margin,
  closest and most lopsided games.
- **Standout players**: the round's 10 best games by PIR with TS% and usage, compared with each
  player's own average before the round; the biggest jumps and the quiet rounds from regular producers;
  a usage vs true shooting chart.
- **Team form**: standings with movement since the previous round, and season vs last-5 net rating
  (table and chart), naming who is heating up and cooling off.
- **Compared with past seasons**: league pace, offensive rating, 3-point rate and eFG% through the
  same round in each season; what past teams with the same record after this round went on to do
  (top 6 and top 10 finishes); best record and individual leaders at the same point.

## Layout

```
elstats/
  client.py      HTTP client for api-live.euroleague.net and live.euroleague.net
  transform.py   raw JSON -> tidy DataFrames
  advanced.py    possessions, ratings, four factors, usage, form tables
  report.py      round report page (HTML)
  svg.py         inline SVG charts with tooltips
  site.py        site index, shared CSS / JS
  pipeline.py    incremental fetch, table build, load()
  __main__.py    CLI
tests/           unit tests on saved API responses (pytest)
docs/            data dictionary and advanced-stat formulas
data/processed/  output tables (committed)
data/raw/        API cache (not committed)
site/            round report website (committed, published by GitHub Pages)
```

## Tests

```bash
python -m pytest
```

## Season pages: standings and team stats

The site has five tabs, plus Predictions and Projections while the season has games ahead: **Standings** (the home page,
`site/index.html`, shows the latest season), **Player stats**, **Team stats**, **Shot chart** and **Round reports**
(`site/rounds.html`). Each season has a standings page (`site/<season>/standings.html`), a player
stats page (`players.html`), a team stats page (`teams.html`) and a shot chart (`shots.html`). `refresh` rebuilds the current season's
pages; `python -m elstats pages` rebuilds every season.

Standings has two views, switched at the top of the page (the choice is kept in the URL as `#detailed`):

- **Teams** (default): every team as a card in standings order, with its record, last 5 form and its offensive
  (ORTG), defensive (DRTG) and net rating ranks from regular-season games. Top 4 and bottom 4
  ranks are coloured. (The old Teams tab, `clubs.html`, now redirects here.)
- **Detailed**: the official table after any round (tie-breakers included), with places moved since
  the previous round, W–L, win%, games behind, points for and against, home and away records,
  last 10, last 5 form, current streak, and strength of schedule: SoS (average win% of all
  remaining opponents), SoS5 and SoS10 (the next 5 and 10 opponents). Playoff (1–6) and play-in (7–10) places are marked.
  Splits: home-only, away-only, last 5 rounds and last 10 rounds tables, computed from the
  results and ranked by wins, then point difference.

Team pages:

- A card opens the team's page (`team-<CODE>.html`): the same ranks, place, home / away record and
  pace, and two tabs: **Player stats** (the player stats table and charts, fixed to the team and
  showing every player who played for it) and **Shot chart** (`team-<CODE>-shots.html`, shots taken
  or allowed). Both reuse the season pages' scripts and read the season's rows from
  `site/<season>/data/players.js` and `shots.js`, which the season's player stats and shot chart
  pages load too: the pages stay small and paint at once, and the browser downloads the rows once
  for all of them. Shot rows are packed (about 15 characters a shot) and unpacked in the browser.

Predictions (`predictions.html`, latest season only, the next round):

- For every game: predicted winner and win chance, expected score and pace, home court edge, last
  5 form and net rating, ORTG / DRTG / pace / 3PA rate with ranks, the **key matchup** (the
  four-factor edge that moves the expected score most, e.g. one team's offensive rebounding against
  the other's defensive rebounding) and a player to watch per team (best PIR over his last 5).
- The model (`elstats/model.py`): recency-weighted team profiles (plus last season's as a fading
  prior), expected points per 100 blending ratings with the four-factor style matchup, a home edge,
  and a normal margin. A **Model record** section shows how it did this season and last round,
  each game predicted only from the games before it.

Simulation (`simulation.html`, hidden for now: set `SHOW_SIMULATION = True` in `elstats/site.py` to build and link it): every game of the next round played 10,000 times, possession by
possession and player by player (`elstats/simulation.py`). Win %, average score with an 80% range,
overtime %, a final-margin chart, and both teams' average box scores (minutes, points, rebounds,
assists, steals, blocks, turnovers, 2P / 3P / FT), with the chance of 20+ points and of being the
team's top scorer. Average points are tuned to match the predictions page.

Player stats:

- **Table**: Basic (GP, GS, minutes, points, rebounds, assists, steals, blocks, turnovers, fouls,
  PIR, +/−), Shooting (FG, 2P, 3P, FT, eFG%, TS%) and Advanced (USG%, TS%, eFG%, 3PA and FT
  rates, AST/TOV, per-40 rates) views; per game, totals or per 40 minutes; CSV download.
- **Filters**: season, phase, team, games (all, home, away, wins, losses, last 5, last 10),
  minimum games and minutes per game, and a name search.
- **Charts**: top 10/20/30 in any of 18 stats (shooting leaders need a minimum volume), and
  usage vs true shooting for every player who passes the filters.

Shot chart:

- A half court with three views: **hot spots** (hexagons sized by how often a spot is used and
  coloured by FG% against the league from the same zones), **zones** (FG% and made/attempted in
  12 court zones) and **every shot** (made and missed dots).
- **Filters**: team, its shots taken or allowed, player, phase, home / away, last 5 or 10 games,
  2 or 3 pointers, and context (fast break, second chance, off turnovers).
- Click a zone, hexagon, shot or zone-table row to open a side panel listing every player who shot
  from there, with makes, attempts, FG% and the difference from the league in that zone.
- Tiles for FGA, FG%, eFG%, points per shot, 3PA share and share at the rim, each with the league
  figure, and a by-zone table.

Team stats:

- **Table**: Basic view (points, shooting, rebounds, assists, turnovers, steals, blocks, fouls) per
  game, as season totals or per 100 possessions, for the team's own stats or what its opponents
  did against it; Advanced view (possessions, pace, ratings, four factors for and against, TS%,
  3PA rate, assist rates, steals + blocks). A league-average row sits underneath, columns sort on
  click, and the current view downloads as CSV.
- **Filters**: season, phase (regular season, play-in, playoffs, Final Four), and games (all, home,
  away, wins, losses, last 5, last 10). They apply to the table and the charts.
- **Charts**: ranked charts against the league average for ratings, pace, scoring, shooting,
  rebounding, assists and turnovers; scatter plots for ORTG vs DRTG and 2P% vs 3P%; and a custom
  builder (any stat per any stat, for either side, with an optional second metric for a
  scatter). Teams can be hidden from the charts.

The page carries one row per team per game and the browser sums them, so every rate is computed
from totals over the selected games, using the formulas in
[docs/ADVANCED_STATS.md](docs/ADVANCED_STATS.md).

## Injuries and availability

The predictions account for missing players. A regular who missed his team's last 2 games counts
as out automatically. To add injury news, add a row to `data/availability.csv` (season, team,
player, status `out` / `doubtful` / `available`, note, optional `until` date) and rebuild with
`python -m elstats pages`. See `elstats/availability.py` for how much an absence is worth.

