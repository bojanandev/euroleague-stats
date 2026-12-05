import pandas as pd

from elstats import report as R
from elstats import tracker as TR


def test_record_then_score_uses_logged_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(TR, "log_path", lambda s: tmp_path / f"{s}.csv")
    n = TR.record("E2026")
    log = TR.read_log("E2026")
    assert n == len(log) and n > 0
    played = set(R.load("games", "E2026").query("played")["game_code"])
    assert not set(log["game_code"]) & played  # only games still to play are logged
    # pretend a played game was logged before tip-off: the tracker must use that row, not the backtest
    g = sorted(played)[-1]
    fake = pd.DataFrame([{"game_code": g, "phase": "RS", "round": 0, "home": "X", "away": "Y", "p_home": 0.99,
                          "pts_home": 1, "pts_away": 0, "margin": 1, "made_at": "2026-01-01"}])
    pd.concat([log, fake]).to_csv(tmp_path / "E2026.csv", index=False)
    d = TR.scored("E2026")
    row = d[d["game_code"] == g].iloc[0]
    assert row["source"] == "live" and row["p_home"] == 0.99
    assert (d["source"] == "backtest").sum() == len(d) - 1
    assert TR.render_tracker("E2026", R.available_seasons()).count("<details") == len(d[["phase", "round"]].drop_duplicates())
