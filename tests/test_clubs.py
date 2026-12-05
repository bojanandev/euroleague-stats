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
    clubs = (out / "standings.html").read_text()  # Teams view of the standings page
    assert 'href="team-MAD.html"' in clubs and "Offense" in clubs
    first = clubs.index('class="card tcard"')
    logos = CL.crests("E2026")
    if logos:  # crests.json is fetched by refresh
        assert f'<img class="crest tcard-logo" src="{logos["MAD"]}"' in clubs
    dark = CL.crests("E2026", dark=True)
    for code, url in dark.items():  # clubs with a dark-background crest get both, the theme picks one
        assert f'<img class="crest tcard-logo crest-light" src="{logos[code]}"' in clubs
        assert f'<img class="crest tcard-logo crest-dark" src="{url}"' in clubs

    leader = CL.club_table("E2026")[0]["code"]
    assert clubs.index(f'href="team-{leader}.html"') == clubs.index('href="team-', first)
    page = (out / "team-MAD.html").read_text()
    assert '<main data-team="MAD">' in page and 'src="data/players.js' in page
    assert 'href="team-MAD-shots.html"' in page and 'aria-current="page">Player stats' in page
    shots = (out / "team-MAD-shots.html").read_text()
    assert 'src="data/shots.js' in shots and 'aria-current="page">Shot chart' in shots
    assert (out / "data" / "players.js").read_text().startswith("window.EL_PLAYER_DATA = {")
    assert (out / "data" / "shots.js").read_text().startswith("window.EL_SHOT_DATA = (function(d)")
    assert 'url=standings.html' in (out / "clubs.html").read_text()  # old Teams tab redirects
    assert 'clubs.html' not in (out / "teams.html").read_text()  # no Teams tab any more
    assert 'href="standings.html">← All teams' in page and 'aria-current="page">Standings' in page
    assert '"logo":["' in clubs  # the Detailed table gets each team's crests
    assert "race-chart" not in clubs and 'data-mode="detailed"' in clubs and 'id="st-table"' in clubs


def test_logo_html():
    assert 'crest-light' not in CL.logo_html("a.png")
    two = CL.logo_html("a.png", "b.png", cls="row-logo", size=20)
    assert 'class="crest row-logo crest-light" src="a.png"' in two and 'class="crest row-logo crest-dark" src="b.png"' in two
    assert CL.logo_html(None).startswith("<span")
