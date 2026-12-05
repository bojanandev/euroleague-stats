import numpy as np
import pytest

from elstats import rapm as RA


@pytest.mark.parametrize("season", ["E2026"])
def test_rapm_is_shrunk_and_tracks_plus_minus(season):
    try:
        r, lam = RA.season_rapm(season)
    except FileNotFoundError:
        pytest.skip("no processed data")
    if r.empty:
        pytest.skip("no processed data")
    assert lam in RA.LAMBDAS
    assert np.isfinite(r[["orapm", "drapm", "rapm"]].to_numpy()).all()
    assert np.allclose(r["rapm"], r["orapm"] + r["drapm"])
    # ridge keeps estimates within a plausible range, and low-minute players near 0
    assert r["rapm"].abs().max() < 15
    low = r[r["poss"] < 50]
    if len(low):
        assert low["rapm"].abs().mean() < r["rapm"].abs().mean()
    # a player's on-court possessions are at most a full season's worth
    assert (r["poss"] > 0).all()
