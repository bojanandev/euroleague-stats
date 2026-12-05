"""Site-wide search: one small index of every team and player, ``site/assets/search-index.js``.

The search box in the site bar (see ``report.tabs`` and ``site.JS``) loads the index the first
time it opens, so pages pay nothing until someone searches. A team links to its page in the
latest season it played; a player to the player stats page of their latest season, with their
player card open (``players.html#player-<id>``).

    window.EL_SEARCH = {
      "seasons": [["E2026", "2026-27"], ...],                  # newest first
      "teams":   [[code, short name, full name, season index], ...],
      "players": [[name, player id, season index, team short name(s), seasons played], ...],
    }
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache

from . import report as R

FILE = "search-index.js"


@lru_cache(maxsize=1)
def index_js() -> str:
    seasons = sorted(R.available_seasons(), reverse=True)
    si = {s: i for i, s in enumerate(seasons)}
    teams: dict[str, list] = {}
    players: dict[str, list] = {}
    for s in reversed(seasons):  # oldest first, so the latest season wins
        g = R.load("games", s)
        names = dict(zip(g["home_code"], g["home_name"])) | dict(zip(g["away_code"], g["away_name"]))
        for code in sorted(set(g["home_code"]) | set(g["away_code"])):
            teams[code] = [code, R.team_label(code, names), names.get(code, code), si[s]]
        pb = R.load("player_boxscores", s)
        pb = pb[pb["minutes"] > 0].sort_values("game_code")
        for pid, grp in pb.groupby("player_id", sort=False):
            codes = list(dict.fromkeys(grp["team_code"]))
            prev = players.get(pid)
            players[pid] = [R.player_label(grp["player_name"].iloc[-1]), pid, si[s],
                            " / ".join(R.team_label(c, names) for c in codes), (prev[4] if prev else 0) + 1]
    data = {"seasons": [[s, R.season_label(s)] for s in seasons],
            "teams": sorted(teams.values(), key=lambda t: (t[3], t[1])),
            "players": sorted(players.values(), key=lambda p: (p[2], p[0]))}
    return "window.EL_SEARCH = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"


def index_src(up: str = "") -> str:
    """The index's URL from a page ``up`` levels below the site root, with a content hash so browsers refetch it when it changes."""
    try:
        v = hashlib.sha256(index_js().encode()).hexdigest()[:10]
    except Exception:  # no data on disk (some tests): the box still opens, with nothing to find
        return f"{up}assets/{FILE}"
    return f"{up}assets/{FILE}?v={v}"
