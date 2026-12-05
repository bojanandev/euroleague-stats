"""HTTP access to the official EuroLeague APIs (free, no key).

Two hosts are used:
  * api-live.euroleague.net  - v2 schedule/results, v3 standings, season list
  * live.euroleague.net      - legacy "live" feeds: box score, play-by-play, shots
  * feeds.incrowdsports.com  - the same v2 data as api-live, plus light/dark crest variants for clubs

Every response is cached as raw JSON under ``data/raw`` so that re-runs only
download what is new (see ``elstats.pipeline``).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API_V2 = "https://api-live.euroleague.net/v2"
API_V3 = "https://api-live.euroleague.net/v3"
LIVE = "https://live.euroleague.net/api"
FEEDS_V2 = "https://feeds.incrowdsports.com/provider/euroleague-feeds/v2"

COMPETITION = "E"  # EuroLeague (U = EuroCup)

# Game-level feeds on live.euroleague.net, keyed by our short name.
GAME_FEEDS = {
    "boxscore": "Boxscore",
    "pbp": "PlayByPlay",
    "shots": "Points",
}


def _session() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=8,
        backoff_factor=2.0,  # 2, 4, 8 ... capped at 120s; the CDN rate-limits bursts (HTTP 429)
        backoff_max=120,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
    s.headers.update({"User-Agent": "euroleague-stats-pipeline", "Accept": "application/json"})
    return s


class Client:
    def __init__(self, timeout: float = 30.0, min_interval: float = 0.8):
        self.http = _session()
        self.timeout = timeout
        # Global throttle shared by all worker threads: at most ~1.25 requests/second (faster bursts get HTTP 429 from the CDN).
        self.min_interval = min_interval
        self._lock = threading.Lock()
        self._next_at = 0.0

    def _throttle(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self._next_at - now
            self._next_at = max(now, self._next_at) + self.min_interval
        if wait > 0:
            time.sleep(wait)

    def get_json(self, url: str, params: dict | None = None) -> Any:
        self._throttle()
        r = self.http.get(url, params=params, timeout=self.timeout)
        r.raise_for_status()
        if not r.content.strip():
            return None
        return r.json()

    # --- season-level -----------------------------------------------------
    def seasons(self) -> list[dict]:
        return self.get_json(f"{API_V2}/competitions/{COMPETITION}/seasons")["data"]

    def games(self, season: str) -> dict:
        return self.get_json(f"{API_V2}/competitions/{COMPETITION}/seasons/{season}/games")

    def standings(self, season: str, round_number: int) -> dict:
        return self.get_json(
            f"{API_V3}/competitions/{COMPETITION}/seasons/{season}/rounds/{round_number}/basicstandings"
        )

    def clubs(self, season: str) -> dict:
        """The season's clubs, with names and crest image URLs: images.crest, and on the feeds host also
        images.onLightCrest / images.onDarkCrest (null when the club has no separate version)."""
        path = f"/competitions/{COMPETITION}/seasons/{season}/clubs"
        try:
            return self.get_json(FEEDS_V2 + path)
        except Exception:  # feeds host unreachable: plain crests only
            return self.get_json(API_V2 + path)

    def people(self, season: str) -> dict:
        """Everyone registered with a club this season: players (type J) with position, height, birth date."""
        url = f"{API_V2}/competitions/{COMPETITION}/seasons/{season}/people"
        out = self.get_json(url, params={"personType": "J"})
        while len(out["data"]) < out.get("total", 0):  # served in pages
            more = self.get_json(url, params={"personType": "J", "offset": len(out["data"])})["data"]
            if not more:
                break
            out["data"] += more
        return out

    # --- game-level -------------------------------------------------------
    def game_feed(self, feed: str, season: str, game_code: int) -> Any:
        return self.get_json(
            f"{LIVE}/{GAME_FEEDS[feed]}", params={"gamecode": game_code, "seasoncode": season}
        )


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False))
    tmp.replace(path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())
