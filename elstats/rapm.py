"""RAPM: regularized adjusted plus-minus, each player's impact on scoring margin per 100 possessions,
adjusted for the teammates and opponents he shared the court with.

Built on the lineup stints (elstats/lineups.py). Every stint gives two observations, one per team on
offense: the points it scored per 100 possessions, weighted by the possessions. A ridge regression
explains them as the league average plus an offensive rating for each of the five on offense and a
defensive one for each of the five on defense:

    100 × pts ÷ poss ≈ league average + Σ offense of the five − Σ defense of the other five

The ridge penalty (λ) pulls every player toward 0 (average) until the data says otherwise, so players
with few minutes stay near 0. λ is picked per season by 5-fold cross-validation over games.
O-RAPM is points added per 100 possessions on offense, D-RAPM points saved on defense (higher is
better for both), RAPM = O-RAPM + D-RAPM.
"""
from __future__ import annotations

import logging
from functools import lru_cache

import numpy as np
import pandas as pd

from . import lineups as LU

log = logging.getLogger("elstats")

LAMBDAS = [500, 1000, 2000, 3000, 5000, 8000]
FIVE = ["p1", "p2", "p3", "p4", "p5"]


def observations(stints: pd.DataFrame) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(player ids, offense index rows (k × 5), defense index rows (k × 5), y = points per 100, weights = possessions, game codes)."""
    a = stints.merge(stints, left_on=["game_code", "stint", "team_code"], right_on=["game_code", "stint", "opp_code"],
                     suffixes=("", "_d"))
    a = a.assign(pp=(a["poss"] + a["opp_poss"]) / 2)
    a = a[a["pp"] > 0]
    ids = sorted(set(a[FIVE].to_numpy().ravel()) | set(a[[p + "_d" for p in FIVE]].to_numpy().ravel()))
    ix = {p: i for i, p in enumerate(ids)}
    off = np.vectorize(ix.get)(a[FIVE].to_numpy())
    de = np.vectorize(ix.get)(a[[p + "_d" for p in FIVE]].to_numpy())
    return ids, off, de, 100 * a["pts"].to_numpy(float) / a["pp"].to_numpy(), a["pp"].to_numpy(), a["game_code"].to_numpy()


def _design(off, de, n):
    X = np.zeros((len(off), 2 * n))
    r = np.arange(len(off))[:, None]
    X[r, off] = 1
    X[r, n + de] = 1
    return X


def _fit(X, y, w, mu, lam):
    A = X.T @ (X * w[:, None])
    A[np.diag_indices_from(A)] += lam
    return np.linalg.solve(A, X.T @ (w * (y - mu)))


def pick_lambda(X, y, w, games, mu) -> float:
    rng = np.random.default_rng(0)
    ug = np.unique(games)
    fold = dict(zip(ug, rng.integers(0, 5, len(ug))))
    f = np.array([fold[g] for g in games])
    best = None
    for lam in LAMBDAS:
        err = 0.0
        for k in range(5):
            tr = f != k
            b = _fit(X[tr], y[tr], w[tr], mu, lam)
            err += float((w[~tr] * (y[~tr] - mu - X[~tr] @ b) ** 2).sum())
        if best is None or err < best[1]:
            best = (lam, err)
    return best[0]


def season_rapm(season: str, stints: pd.DataFrame | None = None) -> tuple[pd.DataFrame, float]:
    """(one row per player: player_id, orapm, drapm, rapm, poss (on-court possessions), λ)."""
    s = LU.stints(season) if stints is None else stints
    cols = ["player_id", "orapm", "drapm", "rapm", "poss"]
    if s.empty or "stint" not in s:
        return pd.DataFrame(columns=cols), float("nan")
    ids, off, de, y, w, games = observations(s)
    n = len(ids)
    X = _design(off, de, n)
    mu = float((y * w).sum() / w.sum())
    lam = pick_lambda(X, y, w, games, mu)
    b = _fit(X, y, w, mu, lam)
    # on-court possessions: each observation is one team's possessions, a player is on offense or defense in it
    poss = np.bincount(off.ravel(), np.repeat(w, 5), n) + np.bincount(de.ravel(), np.repeat(w, 5), n)
    out = pd.DataFrame({"player_id": ids, "orapm": b[:n], "drapm": -b[n:], "poss": poss / 2})
    out["rapm"] = out["orapm"] + out["drapm"]
    log.info("%s RAPM: %d players, %d observations, lambda %s", season, n, len(y), lam)
    return out[cols], lam


@lru_cache(maxsize=8)
def cached(season: str) -> tuple[pd.DataFrame, float]:
    """season_rapm for the site build, which asks for each season more than once."""
    return season_rapm(season)
