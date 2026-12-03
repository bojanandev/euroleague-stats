"""Fetch + build orchestration.

Layout on disk (``DATA_DIR`` defaults to ``./data``)::

    data/raw/<season>/games.json                    schedule & results (always re-fetched)
    data/raw/<season>/standings/<round>.json        standings after each regular-season round
    data/raw/<season>/{boxscore,pbp,shots}/<game_code>.json
    data/processed/<season>/<table>.parquet         clean tables, one file per season

Incremental by design: a finished game's feeds never change, so they are only
downloaded once. Each run re-downloads the schedule, then fetches feeds for
played games that are not cached yet, plus standings for rounds that are new
or were incomplete last time. Running the same command after every gameday is
therefore the per-round refresh.
"""
from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import transform as T
from .client import GAME_FEEDS, Client, read_json, write_json

log = logging.getLogger("elstats")

DATA_DIR = Path(os.environ.get("ELSTATS_DATA_DIR", "data"))
TABLES = ["games", "team_boxscores", "player_boxscores", "play_by_play", "shots", "standings"]


def raw_dir(season: str) -> Path:
    return DATA_DIR / "raw" / season


def processed_dir(season: str) -> Path:
    return DATA_DIR / "processed" / season


# --------------------------------------------------------------------------
# Season resolution
# --------------------------------------------------------------------------
def current_season(client: Client, today: datetime | None = None) -> str:
    today = today or datetime.now(timezone.utc)
    seasons = client.seasons()
    for s in seasons:
        start = datetime.fromisoformat(s["startDate"]).replace(tzinfo=timezone.utc)
        end = datetime.fromisoformat(s["endDate"]).replace(tzinfo=timezone.utc)
        if start <= today <= end:
            return s["code"]
    return max(seasons, key=lambda s: s["year"])["code"]


def resolve_seasons(client: Client, spec: list[str] | None, history: int) -> list[str]:
    """Turn CLI input into season codes. Default: current season + ``history`` past ones."""
    if spec:
        out = []
        for s in spec:
            if s == "current":
                out.append(current_season(client))
            elif s.isdigit():
                out.append(f"E{s}")
            else:
                out.append(s.upper())
        return out
    cur = current_season(client)
    year = int(cur[1:])
    return [f"E{y}" for y in range(year - history, year + 1)]


# --------------------------------------------------------------------------
# Fetch
# --------------------------------------------------------------------------
def _feed_ok(feed: str, data) -> bool:
    """Reject empty/placeholder responses so they are retried next run."""
    if not data:
        return False
    if feed == "boxscore":
        return bool(data.get("Stats")) and not data.get("Live")
    if feed == "pbp":
        return any(data.get(k) for k in T.PBP_PERIOD_KEYS) and not data.get("Live")
    if feed == "shots":
        return "Rows" in data
    return True


def fetch_season(
    client: Client,
    season: str,
    rounds: set[int] | None = None,
    force: bool = False,
    workers: int = 3,
) -> dict:
    """Download whatever is missing for one season. Returns a small summary."""
    rdir = raw_dir(season)
    games_raw = client.games(season)
    write_json(rdir / "games.json", games_raw)
    games = T.games_table(games_raw)
    played = games[games["played"]]
    if rounds:
        played = played[played["round"].isin(rounds)]

    # --- game feeds -------------------------------------------------------
    jobs = []
    for code in played["game_code"]:
        for feed in GAME_FEEDS:
            path = rdir / feed / f"{code}.json"
            if force or not path.exists():
                jobs.append((feed, int(code), path))

    fetched, failed = 0, []

    def work(feed, code, path):
        data = client.game_feed(feed, season, code)
        if not _feed_ok(feed, data):
            raise ValueError("empty or live response")
        write_json(path, data)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(work, *j): j for j in jobs}
        for f in as_completed(futs):
            feed, code, _ = futs[f]
            try:
                f.result()
                fetched += 1
            except Exception as e:  # keep going; report at the end
                failed.append((feed, code, str(e)))
    for feed, code, err in failed:
        log.warning("%s %s game %s: %s", season, feed, code, err)

    # --- standings (regular season, after each round) ----------------------
    rs = games[games["phase"] == "RS"]
    by_round = rs.groupby("round")["played"].agg(["any", "all"])
    std_dir = rdir / "standings"
    std_fetched = 0
    for rnd, flags in by_round.iterrows():
        if not flags["any"] or (rounds and rnd not in rounds):
            continue
        path = std_dir / f"{int(rnd)}.json"
        meta = std_dir / f"{int(rnd)}.partial"
        # re-fetch if new, forced, or the round wasn't complete last time
        if force or not path.exists() or meta.exists():
            try:
                write_json(path, client.standings(season, int(rnd)))
                std_fetched += 1
                if flags["all"]:
                    meta.unlink(missing_ok=True)
                else:
                    meta.touch()
            except Exception as e:
                log.warning("%s standings round %s: %s", season, rnd, e)

    summary = {
        "season": season,
        "games_played": int(games["played"].sum()),
        "games_total": len(games),
        "feeds_fetched": fetched,
        "feeds_failed": len(failed),
        "standings_rounds_fetched": std_fetched,
    }
    log.info("fetched %s", summary)
    return summary


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------
def build_season(season: str) -> dict[str, int]:
    """Rebuild every processed table for one season from the raw cache."""
    rdir = raw_dir(season)
    games = T.games_table(read_json(rdir / "games.json"))
    home_of = dict(zip(games["game_code"], games["home_code"]))

    players, teams, pbp, shots = [], [], [], []
    for code in games.loc[games["played"], "game_code"]:
        code = int(code)
        home = home_of.get(code)
        p = rdir / "boxscore" / f"{code}.json"
        if p.exists():
            pdf, tdf = T.boxscore_tables(read_json(p), season, code, home)
            players.append(pdf)
            teams.append(tdf)
        p = rdir / "pbp" / f"{code}.json"
        if p.exists():
            pbp.append(T.pbp_table(read_json(p), season, code, home))
        p = rdir / "shots" / f"{code}.json"
        if p.exists():
            shots.append(T.shots_table(read_json(p), season, code, home))

    std = []
    for p in sorted((rdir / "standings").glob("*.json"), key=lambda x: int(x.stem)):
        std.append(T.standings_table(read_json(p), season, int(p.stem)))

    def cat(parts):
        parts = [x for x in parts if not x.empty]
        return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

    tables = {
        "games": games,
        "team_boxscores": cat(teams),
        "player_boxscores": cat(players),
        "play_by_play": cat(pbp),
        "shots": cat(shots),
        "standings": cat(std),
    }
    # tag rows with phase/round so every table can be filtered per gameday
    gkey = games[["game_code", "phase", "round"]]
    for name in ("team_boxscores", "player_boxscores", "play_by_play", "shots"):
        df = tables[name]
        if not df.empty:
            df = df.merge(gkey, on="game_code", how="left")
            front = ["season", "game_code", "phase", "round"]
            tables[name] = df[front + [c for c in df.columns if c not in front]]

    out = processed_dir(season)
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, df in tables.items():
        df.to_parquet(out / f"{name}.parquet", index=False)
        counts[name] = len(df)
    log.info("built %s %s", season, counts)
    return counts


# --------------------------------------------------------------------------
# Loading (for analysis code / notebooks)
# --------------------------------------------------------------------------
def load(table: str, seasons: list[str] | str | None = None) -> pd.DataFrame:
    """Load a processed table across seasons, e.g. ``load("shots", "E2026")``."""
    if table not in TABLES:
        raise ValueError(f"unknown table {table!r}; choose from {TABLES}")
    if isinstance(seasons, str):
        seasons = [seasons]
    base = DATA_DIR / "processed"
    dirs = [base / s for s in seasons] if seasons else sorted(p for p in base.iterdir() if p.is_dir())
    parts = [pd.read_parquet(d / f"{table}.parquet") for d in dirs if (d / f"{table}.parquet").exists()]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
