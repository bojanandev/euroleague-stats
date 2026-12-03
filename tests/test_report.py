"""Round report: helpers, plus an end-to-end build on the committed 2026-27 tables."""
from pathlib import Path

import pandas as pd
import pytest

from elstats import pipeline as P
from elstats import report as R


def test_labels():
    assert R.player_label("MOTLEY, JOHNATHAN") == "Johnathan Motley"
    assert R.player_label("WALKER IV, LONNIE") == "Lonnie Walker IV"
    assert R.season_label("E2026") == "2026-27"
    assert R.team_label("OLY") == "Olympiacos"
    assert R.team_label("XYZ", {"XYZ": "Some Club"}) == "Some Club"


def test_md_table():
    t = R.md_table(pd.DataFrame({"a": ["x"], "b": [1]}))
    assert t.splitlines() == ["| a | b |", "|:---|---:|", "| x | 1 |"]


def test_league_profile_matches_formulas():
    tb = pd.DataFrame({"fg2a": [40, 40], "fg2m": [20, 20], "fg3a": [20, 20], "fg3m": [8, 8]})
    ta = pd.DataFrame({"poss": [75.0, 75.0], "minutes": [200, 200], "pts": [80, 70]})
    p = R.league_profile(tb, ta)
    assert p["pace"] == pytest.approx(75.0)
    assert p["ortg"] == pytest.approx(100.0)
    assert p["fg3a_rate"] == pytest.approx(40 / 120)
    assert p["efg_pct"] == pytest.approx((56 + 8) / 120)


needs_data = pytest.mark.skipif(not (P.DATA_DIR / "processed" / "E2026" / "games.parquet").exists(),
                                reason="processed E2026 tables not present")


@needs_data
def test_build_report_round_14(tmp_path: Path):
    path = R.build_report("E2026", 14, out_dir=tmp_path)
    text = path.read_text()
    for heading in ("# EuroLeague 2026-27, round 14", "## Results", "## Standout players",
                    "## Team form", "## Compared with past seasons"):
        assert heading in text
    for png in ("players.png", "form.png", "league.png"):
        assert (tmp_path / png).stat().st_size > 10_000
        assert f"]({png})" in text
    # one results row per game, 20 teams in the standings table
    results = text.split("## Results")[1].split("##")[0]
    assert results.count("\n| ") == 1 + 10


@needs_data
def test_build_report_first_round(tmp_path: Path):
    text = R.build_report("E2026", 1, out_dir=tmp_path).read_text()
    assert "Heating up" not in text          # no form trend before 6 games
    assert "movement from round 0" not in text
