"""Round report pages: helpers, the SVG charts, and an end-to-end site build on the committed tables."""
import json
from pathlib import Path

import pandas as pd
import pytest

from elstats import pipeline as P
from elstats import report as R
from elstats import site as S
from elstats import svg


def test_labels():
    assert R.player_label("MOTLEY, JOHNATHAN") == "Johnathan Motley"
    assert R.player_label("WALKER IV, LONNIE") == "Lonnie Walker IV"
    assert R.player_label("SHORTS, TJ") == "TJ Shorts"
    assert R.last_name("WALKER IV, LONNIE") == "Walker"
    assert R.season_label("E2026") == "2026-27"
    assert R.team_label("OLY") == "Olympiacos"
    assert R.team_label("XYZ", {"XYZ": "Some Club"}) == "Some Club"
    assert R.num(-1.25, 1, sign=True) == "−1.2"


def test_html_table_escapes_headers_and_aligns():
    t = R.html_table(["Team", "W<L"], [["a", 1]], "lr")
    assert "W&lt;L" in t and '<td class="num">1</td>' in t


def test_league_profile_matches_formulas():
    tb = pd.DataFrame({"fg2a": [40, 40], "fg2m": [20, 20], "fg3a": [20, 20], "fg3m": [8, 8]})
    ta = pd.DataFrame({"poss": [75.0, 75.0], "minutes": [200, 200], "pts": [80, 70]})
    p = R.league_profile(tb, ta)
    assert p["pace"] == pytest.approx(75.0)
    assert p["ortg"] == pytest.approx(100.0)
    assert p["fg3a_rate"] == pytest.approx(40 / 120)
    assert p["efg_pct"] == pytest.approx((56 + 8) / 120)


def test_svg_marks_carry_tooltips():
    pts = [{"x": 10, "y": 50, "tip": "A <b>", "label": "A"}, {"x": 30, "y": 60, "tip": "B", "highlight": True}]
    out = svg.scatter(pts, x_label="x", y_label="y", ref_y=55)
    assert out.count("data-tip=") == 2 and "A &lt;b&gt;" in out
    out = svg.dumbbell([{"name": "T", "a": -2, "b": 3, "tip": "t"}], x_label="net")
    assert 'class="bar up"' in out


needs_data = pytest.mark.skipif(not (P.DATA_DIR / "processed" / "E2026" / "games.parquet").exists(),
                                reason="processed E2026 tables not present")


@needs_data
def test_round_page_14():
    html, facts = R.render_round("E2026", 14, nav={"prev": "round-13.html"})
    for heading in ("EuroLeague 2026-27, round 14", ">Results<", ">Standout players<", ">Team form<",
                    ">Compared with past seasons<"):
        assert heading in html
    assert html.count('<svg class="chart"') == 3
    assert "round-13.html" in html and "Round 15" not in html
    results = html.split('id="results"')[1].split("</table>")[0]
    assert results.count("<tr>") == 1 + 10
    assert facts["leader"] and facts["top"]


@needs_data
def test_first_round_page():
    html, _ = R.render_round("E2026", 1)
    assert "Heating up" not in html          # no form trend before 6 games
    assert "movement from round 0" not in html


@needs_data
def test_site_build(tmp_path: Path):
    S.build_rounds("E2026", [13, 14], site_dir=tmp_path)
    assert (tmp_path / "E2026" / "round-14.html").exists()
    assert (tmp_path / "assets" / "site.css").exists() and (tmp_path / "assets" / "site.js").exists()
    facts = json.loads((tmp_path / "E2026" / "rounds.json").read_text())
    assert set(facts) == {"13", "14"}
    index = (tmp_path / "rounds.html").read_text()
    assert 'href="E2026/round-14.html"' in index and index.index("Round 14") < index.index("Round 13")
    # round 13 links forward to 14
    assert 'href="round-14.html"' in (tmp_path / "E2026" / "round-13.html").read_text()


@needs_data
def test_team_rows_balance():
    from elstats import teams as T
    cols, rows, names = T.team_game_rows("E2026")
    c = {k: i for i, k in enumerate(cols)}
    assert len(names) == 20 and len(rows) % 2 == 0
    # every game appears from both sides, mirrored
    by = {(r[c["team"]], r[c["opp"]], r[c["date"]]): r for r in rows}
    for (t, o, d), r in by.items():
        mirror = by[(o, t, d)]
        assert r[c["pts"]] == mirror[c["o_pts"]] and r[c["o_fg3a"]] == mirror[c["fg3a"]]
    assert sum(r[c["pts"]] for r in rows) == sum(r[c["o_pts"]] for r in rows)


@needs_data
def test_team_page(tmp_path: Path):
    S.build_season_pages(["E2026"], site_dir=tmp_path)
    html = (tmp_path / "E2026" / "teams.html").read_text()
    assert "EuroLeague 2026-27 team stats" in html and 'id="team-data"' in html
    assert (tmp_path / "assets" / "teams.js").exists()
    blob = html.split('id="team-data">')[1].split("</script>")[0]
    data = json.loads(blob)
    assert data["phases"] == [["RS", "Regular season"]] and len(data["teams"]) == 20
    S.build_index(tmp_path)
    assert 'href="E2026/teams.html"' in (tmp_path / "index.html").read_text()


@needs_data
def test_standings_page(tmp_path: Path):
    from elstats import standings as ST
    d = ST.standings_data("E2026")
    last = max(r[0] for r in d["table"])
    final = [r for r in d["table"] if r[0] == last]
    assert sorted(r[2] for r in final) == list(range(1, 21))
    # wins in the official table match the game results through that round
    wins = {}
    for g in d["games"]:
        if g[0] <= last:
            w = g[1] if g[3] > g[4] else g[2]
            wins[w] = wins.get(w, 0) + 1
    assert all(wins.get(r[1], 0) == r[3] for r in final)
    S.build_season_pages(["E2026"], site_dir=tmp_path)
    html = (tmp_path / "E2026" / "standings.html").read_text()
    assert "EuroLeague 2026-27 standings" in html and 'id="standings-data"' in html
    assert (tmp_path / "assets" / "standings.js").exists()
    S.build_index(tmp_path)
    home = (tmp_path / "index.html").read_text()
    # home page = latest season's standings, tabs in order Standings, Team stats, Round reports
    assert "EuroLeague 2026-27 standings" in home and 'src="assets/standings.js?v=' in home
    tabs = home.split('class="tabs"')[1].split("</nav>")[0]
    assert tabs.index("Standings") < tabs.index("Team stats") < tabs.index("Round reports")
    assert 'href="rounds.html"' in tabs and 'aria-current="page">Standings' in tabs


@needs_data
def test_player_page(tmp_path: Path):
    from elstats import players as PL
    d = PL.player_game_rows("E2026")
    c = {k: i for i, k in enumerate(d["cols"])}
    tb = P.load("team_boxscores", "E2026")
    # player points add up to team points
    assert sum(r[c["pts"]] for r in d["rows"]) == tb["pts"].sum()
    assert all(r[c["min"]] > 0 for r in d["rows"])
    S.build_season_pages(["E2026"], site_dir=tmp_path)
    html = (tmp_path / "E2026" / "players.html").read_text()
    assert "EuroLeague 2026-27 player stats" in html and (tmp_path / "assets" / "players.js").exists()
    tabs = html.split('class="tabs"')[1].split("</nav>")[0]
    assert tabs.index("Standings") < tabs.index("Player stats") < tabs.index("Team stats") < tabs.index("Round reports")


@needs_data
def test_shot_page(tmp_path: Path):
    from elstats import shots as SH
    d = SH.shot_data("E2026")
    c = d["cols"]
    n = len(c["x"])
    assert n > 1000 and all(len(v) == n for v in c.values())
    assert set(c["v"]) == {2, 3} and set(c["m"]) <= {0, 1}
    assert min(c["o"]) >= 0                     # every shot has an opponent
    S.build_season_pages(["E2026"], site_dir=tmp_path)
    html = (tmp_path / "E2026" / "shots.html").read_text()
    assert "EuroLeague 2026-27 shot chart" in html and (tmp_path / "assets" / "shots.js").exists()
    tabs = html.split('class="tabs"')[1].split("</nav>")[0]
    assert tabs.index("Team stats") < tabs.index("Shot chart") < tabs.index("Round reports")
