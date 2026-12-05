"""Injuries and availability: who is likely out of the next games, and what that is worth.

There is no official injury feed, so absences come from two places:

- **automatic**: a regular (at least 40% of his team's games and 12+ minutes a game so far) who
  missed each of his team's last ``AUTO_MISSED`` games is taken to be out, until he plays again;
- **by hand**: ``data/availability.csv`` lists injury news (season, team, player, status, note,
  until). ``out`` and ``doubtful`` (counted half) add a player; ``available`` clears an automatic
  absence, e.g. a player back from injury. Rows whose ``until`` date has passed are ignored.

A missing player costs his team ``PIR_POINTS`` points of expected margin per point of his PIR per
game. That rate was fitted on every 2024-25 to 2026-27 game (882 games): the model's margin error
against the PIR of the regulars each side had just lost (see ``fit``). It is small, about 1 point
for a 15-PIR player: the team profiles weight recent games most, and rotations absorb much of an
absence. The fit's standard error is about 0.04, so the true cost could be roughly twice that.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math

import pandas as pd

from . import model as M
from . import pipeline as P
from . import report as R

AUTO_MISSED = 2      # games in a row
MIN_SHARE = 0.4      # of the team's games, to count as a regular
MIN_MPG = 12.0
PIR_POINTS = 0.07    # points of margin per point of missing PIR per game (fitted 2024-25 to 2026-27, ± 0.04; see fit())
STATUS_WEIGHT = {"out": 1.0, "doubtful": 0.5}


@dataclass
class Absence:
    team: str
    player_id: str
    name: str
    status: str          # out / doubtful
    why: str             # "missed the last 3 games" / the note from the file
    pir: float           # PIR per game so far
    mpg: float
    weight: float
    missed: int = 0      # games already missed in a row

    @property
    def cost(self) -> float:
        """Points of expected margin. The games he already missed are in the team's profile, which
        weights recent games most, so the cost fades with each game missed (half after HALF_LIFE)."""
        return PIR_POINTS * self.pir * self.weight * 0.5 ** (self.missed / M.HALF_LIFE)


def _played(season: str) -> pd.DataFrame:
    pb = R.load("player_boxscores", season)
    g = R.load("games", season)[["game_code", "utc_date"]]
    pb = pb.merge(g, on="game_code")
    pb["utc_date"] = pd.to_datetime(pb["utc_date"], utc=True)
    pb["played"] = pb["did_play"].astype(bool) & (pb["minutes"].fillna(0) > 0)
    return pb


def regulars(pb: pd.DataFrame, before: pd.Timestamp) -> pd.DataFrame:
    """Per team and player, from the games before ``before``: games, minutes and PIR per game played,
    the team's games, and whether he is a regular."""
    d = pb[pb["utc_date"] < before]
    if d.empty:
        return pd.DataFrame(columns=["team_code", "player_id", "name", "gp", "mpg", "pir", "team_games", "regular"])
    team_games = d.groupby("team_code")["game_code"].nunique()
    p = d[d["played"]].groupby(["team_code", "player_id"]).agg(
        name=("player_name", "last"), gp=("game_code", "nunique"), mpg=("minutes", "mean"), pir=("pir", "mean")).reset_index()
    p["team_games"] = p["team_code"].map(team_games)
    p["regular"] = (p["gp"] >= MIN_SHARE * p["team_games"]) & (p["mpg"] >= MIN_MPG) & (p["gp"] >= 3)
    return p


def avail_path():
    return P.DATA_DIR / "availability.csv"


def manual(season: str, on: pd.Timestamp) -> pd.DataFrame:
    """Rows of data/availability.csv for this season that still apply on ``on``."""
    path = avail_path()
    cols = ["season", "team", "player", "status", "note", "until"]
    if not path.exists():
        return pd.DataFrame(columns=cols)
    m = pd.read_csv(path, dtype=str, comment="#").fillna("")
    m = m[m["season"].str.upper() == season]
    until = pd.to_datetime(m["until"], errors="coerce", utc=True)
    return m[until.isna() | (until >= on.floor("D"))]


def _match(player: str, cands: pd.DataFrame) -> pd.Series | None:
    """A file row's player, by id (P012345) or by name ('Nikola Mirotic' or 'MIROTIC, NIKOLA')."""
    key = player.strip().upper()
    hit = cands[cands["player_id"].str.upper() == key]
    if hit.empty:
        lab = cands["name"].map(lambda n: R.player_label(n).upper())
        hit = cands[(cands["name"].str.upper() == key) | (lab == key)]
    if hit.empty:  # a surname alone, when it is unique on the team
        hit = cands[cands["name"].map(lambda n: R.last_name(n).upper()) == key]
    return hit.iloc[0] if len(hit) == 1 else None


def absences(season: str, before: pd.Timestamp) -> dict[str, list[Absence]]:
    """Each team's expected absences for games from ``before`` on."""
    pb = _played(season)
    reg = regulars(pb, before)
    out: dict[str, list[Absence]] = {}
    d = pb[pb["utc_date"] < before]
    cleared = set()

    def streak(team: str, pid: str) -> int:
        games = d[d["team_code"] == team].sort_values("utc_date")
        mine = set(games.loc[games["played"] & (games["player_id"] == pid), "game_code"])
        n = 0
        for gc in reversed(games["game_code"].drop_duplicates().tolist()):
            if gc in mine:
                break
            n += 1
        return n

    for r in manual(season, before).itertuples():
        cands = reg[reg["team_code"] == r.team.strip().upper()]
        p = _match(r.player, cands)
        if p is None:
            continue
        status = r.status.strip().lower()
        if status == "available":
            cleared.add(p.player_id)
            continue
        if status not in STATUS_WEIGHT:
            continue
        cleared.add(p.player_id)  # the file's word wins over the automatic guess
        out.setdefault(p.team_code, []).append(Absence(p.team_code, p.player_id, R.player_label(p["name"]), status,
                                                       r.note or "injury report", float(p.pir), float(p.mpg),
                                                       STATUS_WEIGHT[status], streak(p.team_code, p.player_id)))
    for team, games in d.groupby("team_code"):
        last = games.sort_values("utc_date")["game_code"].drop_duplicates().tail(AUTO_MISSED)
        if len(last) < AUTO_MISSED:
            continue
        played_last = set(games.loc[games["game_code"].isin(last) & games["played"], "player_id"])
        for p in reg[(reg["team_code"] == team) & reg["regular"]].itertuples():
            if p.player_id in played_last or p.player_id in cleared:
                continue
            n = streak(team, p.player_id)
            out.setdefault(team, []).append(Absence(team, p.player_id, R.player_label(p.name), "out",
                                                    f"missed the last {n} games", float(p.pir), float(p.mpg), 1.0, n))
    for v in out.values():
        v.sort(key=lambda a: -a.cost)
    return out


def adjust(m: M.Matchup, out: dict[str, list[Absence]]) -> M.Matchup:
    """The matchup with each side's expected points lowered by what its missing players are worth."""
    ch = sum(a.cost for a in out.get(m.home, []))
    ca = sum(a.cost for a in out.get(m.away, []))
    if not ch and not ca:
        return m
    pts = {"home": m.pts["home"] - ch, "away": m.pts["away"] - ca}
    margin = pts["home"] - pts["away"]
    p_home = 0.5 * (1 + math.erf(margin / (M.MARGIN_SD * math.sqrt(2))))
    return replace(m, pts=pts, margin=margin, p_home=p_home)


def fit(seasons: list[str]) -> dict:
    """Fit PIR_POINTS: the model's margin error against the PIR of the regulars each side was missing.

    For every played game, a side's missing PIR is the PIR per game of its regulars (as of the
    game's date) who did not play although they played the team's previous game: fresh absences,
    which the recency-weighted team profile has not seen yet. A least-squares line through the
    origin of (actual − expected margin) on (away missing − home missing) gives points per PIR.
    """
    xs, ys = [], []
    for season in seasons:
        bt = M.backtest([season]).set_index("game_code")
        pb = _played(season)
        gdate = pb.groupby("game_code")["utc_date"].min()
        tg = pb[["team_code", "game_code"]].drop_duplicates()
        tg = tg.assign(d=tg["game_code"].map(gdate)).sort_values("d")
        seq = {t: g["game_code"].tolist() for t, g in tg.groupby("team_code")}
        on = pb[pb["played"]].groupby("game_code")["player_id"].apply(set).to_dict()
        days = gdate.dt.floor("D")
        for day, codes in days.groupby(days):
            reg = regulars(pb, day)
            reg = reg.loc[reg["regular"].astype(bool)]
            for gc in codes.index:
                if gc not in bt.index:
                    continue
                row = bt.loc[gc]
                miss = {}
                for t in (row.home, row.away):
                    i = seq[t].index(gc)
                    prev = on.get(seq[t][i - 1], set()) if i else set()
                    r = reg[(reg["team_code"] == t) & ~reg["player_id"].isin(on.get(gc, set())) & reg["player_id"].isin(prev)]
                    miss[t] = r["pir"].sum()
                xs.append(miss[row.away] - miss[row.home])
                ys.append(row.actual - row.margin)
    x, y = pd.Series(xs, dtype=float), pd.Series(ys, dtype=float)
    k = float((x * y).sum() / (x * x).sum()) if len(x) else float("nan")
    se = float((((y - k * x) ** 2).mean() / (x * x).sum()) ** 0.5) if len(x) else float("nan")
    return {"k": k, "se": se, "games": len(x), "with_absence": int((x != 0).sum()),
            "rmse_before": float((y ** 2).mean() ** 0.5), "rmse_after": float(((y - k * x) ** 2).mean() ** 0.5)}
