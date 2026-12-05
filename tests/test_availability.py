from elstats import availability as AV
from elstats import report as R
from elstats import model as M


def _when():
    return M.cutoff(M.upcoming("E2026"))


def test_file_rows_add_clear_and_expire(tmp_path, monkeypatch):
    before = _when()
    auto = AV.absences("E2026", before)
    team, gone = next((t, v[0]) for t, v in auto.items() if v)
    reg = AV.regulars(AV._played("E2026"), before)
    healthy = reg[(reg["team_code"] == team) & reg["regular"].astype(bool)
                  & ~reg["player_id"].isin([a.player_id for a in auto[team]])].iloc[0]
    f = tmp_path / "availability.csv"
    f.write_text("# comment\nseason,team,player,status,note,until\n"
                 f"E2026,{team},{gone.player_id},available,back,\n"
                 f"E2026,{team},{R.player_label(healthy['name'])},doubtful,knee,\n"
                 f"E2026,{team},{healthy['player_id']},out,old news,2020-01-01\n")
    monkeypatch.setattr(AV, "avail_path", lambda: f)
    got = {a.player_id: a for a in AV.absences("E2026", before).get(team, [])}
    assert gone.player_id not in got                      # cleared by hand
    assert got[healthy["player_id"]].status == "doubtful"  # added by name; the expired row is ignored
    assert got[healthy["player_id"]].weight == 0.5


def test_absences_lower_the_missing_side():
    before = _when()
    prof = M.profiles(M.team_games(["E2025", "E2026"]), "E2026", before)
    a, b = sorted(prof.teams)[:2]
    m = M.matchup(prof, a, b)
    fake = AV.Absence(a, "P1", "X", "out", "test", pir=15.0, mpg=30.0, weight=1.0)
    adj = AV.adjust(m, {a: [fake]})
    assert adj.margin < m.margin and adj.p_home < m.p_home
    assert abs((m.margin - adj.margin) - fake.cost) < 1e-9
