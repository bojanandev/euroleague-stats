# euroleague-stats

Personal EuroLeague analysis: round-by-round (gameday) look at the current season,
with past seasons for context.

This repo currently holds **step 1: the data pipeline**. It pulls from the official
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

Column definitions: [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md).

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

python -m elstats sync                       # current season + 3 past ones (first run takes about an hour)
python -m elstats sync --seasons current     # refresh just this season after a gameday
python -m elstats sync --seasons 2025 2026   # specific seasons
python -m elstats build                      # rebuild tables from the local raw cache, no network
```

`sync` is incremental. Raw API responses are cached in `data/raw/` (git-ignored); a finished
game's box score, play-by-play and shots never change, so they are downloaded once. Each run
re-reads the schedule, fetches only newly played games, refreshes standings for any round that
was incomplete, then rebuilds the season's tables. That makes `sync --seasons current` the
one-command per-round refresh.

The EuroLeague CDN rate-limits bursts (HTTP 429), so requests are throttled to just over one per
second and retried with backoff. Any game whose feeds still fail is reported at the end and
picked up again on the next run.

## Layout

```
elstats/
  client.py      HTTP client for api-live.euroleague.net and live.euroleague.net
  transform.py   raw JSON -> tidy DataFrames
  pipeline.py    incremental fetch, table build, load()
  __main__.py    CLI
tests/           unit tests on saved API responses (pytest)
docs/            data dictionary
data/processed/  output tables (committed)
data/raw/        API cache (not committed)
```

## Tests

```bash
python -m pytest
```
