"""Teams section: team cards in standings order and each team's player stats / shot chart pages."""
import math
from pathlib import Path

from elstats import clubs as CL
from elstats import site as S


def test_club_table_order_and_ranks():
    teams = CL.club_table("E2026")
    assert len(teams) == 20
    assert [t["pos"] for t in teams] == list(range(1, 21))
    for key in ("ortg_rank", "drtg_rank", "net_rank"):
        assert sorted(t[key] for t in teams) == list(range(1, 21))
    best_off = min(teams, key=lambda t: t["ortg_rank"])
    assert best_off["ortg"] == max(t["ortg"] for t in teams)
    best_def = min(teams, key=lambda t: t["drtg_rank"])
    assert best_def["drtg"] == min(t["drtg"] for t in teams)  # lower DRTG ranks higher
    for t in teams:
        assert math.isclose(t["net"], t["ortg"] - t["drtg"])


def test_team_pages(tmp_path: Path):
    S.build_season_pages(["E2026"], site_dir=tmp_path)
    out = tmp_path / "E2026"
    clubs = (out / "clubs.html").read_text()
    assert 'href="team-MAD.html"' in clubs and "Offense" in clubs
    first = clubs.index('class="card tcard')
    assert 'style="--tc:#ffffff;--tc-accent:#5d2e8c;--tc-ink:#111111"' in clubs  # Real Madrid: white tile, dark text
    assert CL.team_style("ULK").endswith('--tc-ink:#ffffff"') and CL.team_style("XXX") == ""
    leader = CL.club_table("E2026")[0]["code"]
    assert clubs.index(f'href="team-{leader}.html"') == clubs.index('href="team-', first)
    page = (out / "team-MAD.html").read_text()
    assert '<main data-team="MAD">' in page and 'src="data/players.js' in page
    assert 'href="team-MAD-shots.html"' in page and 'aria-current="page">Player stats' in page
    shots = (out / "team-MAD-shots.html").read_text()
    assert 'src="data/shots.js' in shots and 'aria-current="page">Shot chart' in shots
    assert (out / "data" / "players.js").read_text().startswith("window.EL_PLAYER_DATA = {")
    assert (out / "data" / "shots.js").read_text().startswith("window.EL_SHOT_DATA = (function(d)")
    assert 'href="../E2026/clubs.html"' in (out / "teams.html").read_text()  # Teams tab
