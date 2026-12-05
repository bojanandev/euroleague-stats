"""Simulation page: ``site/<season>/simulation.html``, the next round played 10,000 times.

Each game is simulated ``RUNS`` times, player by player:

1. Team expectations come from the game model (model.py): pace, and for each side its expected
   turnover rate, offensive rebounding, free-throw rate, 3PA share and shooting against this
   opponent. Shooting is scaled so that a team's average simulated points equal the points the
   predictions page expects, so the two pages agree.
2. Every run draws the pace, then plays each possession: a turnover, a two-shot foul or a shot
   (two or three), with offensive rebounds giving another try. Who acts is drawn in proportion to
   each player's expected minutes and his own per-minute rates; makes follow his own percentages
   (shrunk towards the team's) moved by the opponent's defense. Assists come with makes, steals
   with turnovers, blocks with missed twos.
3. Tied runs go to overtime: a five-minute period with the same machinery, until someone wins.

The rotation is everyone who played in one of the team's last 3 games, with minutes from his last
5 games (scaled to 200). Injuries and rotation news are not known to the model.
"""
from __future__ import annotations

import zlib
from html import escape

import numpy as np
import pandas as pd

from . import model as M
from . import report as R
from .predictions import _date, predict_round

RUNS = 10_000
PACE_SD = 4.0          # possessions
PLAYER_HALF_LIFE = 10  # games
PRIOR_MIN = 60.0       # minutes of team-average rates added to every player's own
PRIOR_ATT = {"fg2": 25.0, "fg3": 30.0, "ft": 15.0}
STATS = ["fg2a", "fg3a", "fta", "tov", "oreb", "dreb", "ast", "stl", "blk", "pf"]
SHOW = ["min", "pts", "reb", "oreb", "ast", "stl", "blk", "tov", "fg2m", "fg2a", "fg3m", "fg3a", "ftm", "fta"]


def rotation(season: str, team: str, before: pd.Timestamp) -> pd.DataFrame:
    """One row per rotation player: expected minutes, per-minute rates and shooting percentages."""
    pb = R.load("player_boxscores", season)
    g = R.load("games", season)[["game_code", "utc_date"]]
    pb = pb[(pb["team_code"] == team)].merge(g, on="game_code")
    pb["utc_date"] = pd.to_datetime(pb["utc_date"], utc=True)
    pb = pb[pb["utc_date"] < before].sort_values("utc_date")
    order = pb["game_code"].drop_duplicates().tolist()
    if not order:
        return pd.DataFrame()
    age = {gc: len(order) - 1 - i for i, gc in enumerate(order)}
    pb["w"] = 0.5 ** (pb["game_code"].map(age) / PLAYER_HALF_LIFE)
    played = pb[pb["minutes"] > 0]
    recent = set(played.loc[played["game_code"].isin(order[-3:]), "player_id"])
    team_min = (played["minutes"] * played["w"]).sum()
    team_rate = {k: (played[k] * played["w"]).sum() / team_min for k in STATS}
    rows = []
    for pid, p in played[played["player_id"].isin(recent)].groupby("player_id"):
        wmin = (p["minutes"] * p["w"]).sum()
        r = {"player_id": pid, "name": R.player_label(p["player_name"].iloc[-1]),
             "exp_min": p.tail(5)["minutes"].mean(), "start": bool(p.tail(1)["is_starter"].iloc[0])}
        for k in STATS:
            r[k] = ((p[k] * p["w"]).sum() + team_rate[k] * PRIOR_MIN) / (wmin + PRIOR_MIN)
        for k, prior in PRIOR_ATT.items():
            made, att = (p[f"{k}m"] * p["w"]).sum(), (p[f"{k}a"] * p["w"]).sum()
            lg = (played[f"{k}m"] * played["w"]).sum() / max((played[f"{k}a"] * played["w"]).sum(), 1)
            r[f"p_{k}"] = (made + lg * prior) / (att + prior)
        rows.append(r)
    rot = pd.DataFrame(rows)
    rot = rot[rot["exp_min"] >= 3].copy()  # garbage-time players
    rot["exp_min"] *= 200 / rot["exp_min"].sum()
    return rot.sort_values(["start", "exp_min"], ascending=False).reset_index(drop=True)


def team_shares(season: str, team: str, before: pd.Timestamp) -> dict:
    """Team-level rates the player data can't give: shares of team rebounds, steals per opponent turnover..."""
    tb = R.load("team_boxscores", season)
    g = R.load("games", season)[["game_code", "utc_date"]]
    tb = tb.merge(g, on="game_code")
    tb = tb[pd.to_datetime(tb["utc_date"], utc=True) < before]
    me = tb[tb["team_code"] == team]
    opp = tb[(tb["opp_code"] == team)]
    s = lambda d, k: float(d[k].sum()) or 1.0
    return {
        "oreb_players": 1 - s(me, "team_oreb") / s(me, "oreb"),
        "dreb_players": 1 - s(me, "team_dreb") / s(me, "dreb"),
        "ast_rate": s(me, "ast") / (s(me, "fg2m") + s(me, "fg3m")),
        "stl_per_opp_tov": s(me, "stl") / s(opp, "tov"),
        "blk_per_miss2": s(me, "blk") / (s(opp, "fg2a") - s(opp, "fg2m")),
        "pf_per_game": s(me, "pf") / max(len(me), 1),
    }


def _expect(m: M.Matchup, side: str, prof: M.Profiles, team: str, rot: pd.DataFrame) -> dict:
    """A team's expected per-game numbers against this opponent, with shooting tuned to the model's points."""
    f = {k: v[0] for k, v in m.factors[side].items()}
    t = prof.teams[team]
    poss = m.pace
    w = rot["exp_min"].to_numpy()
    p2 = float((w * rot["fg2a"] * rot["p_fg2"]).sum() / (w * rot["fg2a"]).sum())
    p3 = float((w * rot["fg3a"] * rot["p_fg3"]).sum() / (w * rot["fg3a"]).sum())
    pft = float((w * rot["fta"] * rot["p_ft"]).sum() / (w * rot["fta"]).sum())
    k = f["efg"] / t["efg"]                       # the opponent's defense moves the shooting
    p2, p3 = p2 * k, p3 * k
    f3r, ftr, tov, oreb = f["f3r"], f["ftr"], f["tov"], f["oreb"]
    fg = (1 - f3r) * p2 + f3r * p3
    fga = poss * (1 - tov) / (1 + 0.44 * ftr - oreb * (1 - fg))
    exp_pts = fga * ((1 - f3r) * 2 * p2 + f3r * 3 * p3) + ftr * fga * pft
    c = (m.pts[side] - ftr * fga * pft) / (exp_pts - ftr * fga * pft)
    return {"fga": fga, "f3r": f3r, "ftr": ftr, "tov": tov, "oreb": oreb, "c": c, "p2": p2 * c, "p3": p3 * c, "pft": pft,
            "fg": fg}


def _share(rot: pd.DataFrame, k: str) -> np.ndarray:
    s = rot["exp_min"].to_numpy() * rot[k].to_numpy()
    return s / s.sum()


def _pick(rng, share: np.ndarray, k: int) -> np.ndarray:
    return rng.choice(len(share), size=k, p=share)


def _play(rng, n: int, scale: np.ndarray, sides: list[dict]) -> list[dict]:
    """``n`` runs of one period (scale 1 = 40 minutes, 1/8 = overtime), possession by possession.

    Each possession ends in a turnover, a two-shot foul, or a field goal attempt; a missed attempt
    can be rebounded by the offense for another try. Who shoots, turns it over, rebounds, assists,
    steals or blocks is drawn from each player's share. Returns per-player arrays (runs × players).
    """
    poss = np.round(sides[0]["poss_exp"] * scale).astype(int)
    out = [{k: np.zeros((n, len(s["rot"])), dtype=np.int32) for k in
            ("fg2a", "fg3a", "fta", "fg2m", "fg3m", "ftm", "tov", "oreb", "dreb", "ast", "stl", "blk", "pf")}
           for s in sides]
    for i, s in enumerate(sides):
        e, me, op, de = s["e"], out[i], out[1 - i], sides[1 - i]
        sh, dsh = s["sh"], de["sh"]
        sh_fg2, sh_fg3, sh_fta, sh_tov = (_share(s["rot"], k) for k in ("fg2a", "fg3a", "fta", "tov"))
        sh_oreb, sh_ast = _share(s["rot"], "oreb"), _share(s["rot"], "ast")
        d_dreb, d_stl, d_blk = (_share(de["rot"], k) for k in ("dreb", "stl", "blk"))
        p2, p3, pft = s["p2"], s["p3"], s["pft"]
        q_ft = (e["ftr"] / 2) / (1 + e["ftr"] / 2)
        for k in range(int(poss.max())):
            live = np.flatnonzero(poss > k)
            # turnover?
            to = rng.random(len(live)) < e["tov"]
            r = live[to]
            if len(r):
                np.add.at(me["tov"], (r, _pick(rng, sh_tov, len(r))), 1)
                st = r[rng.random(len(r)) < min(dsh["stl_per_opp_tov"], 0.95)]
                np.add.at(op["stl"], (st, _pick(rng, d_stl, len(st))), 1)
            live = live[~to]
            for _ in range(4):  # an attempt, then offensive rebounds keep the possession alive
                if not len(live):
                    break
                ft = rng.random(len(live)) < q_ft
                r = live[ft]
                if len(r):
                    who = _pick(rng, sh_fta, len(r))
                    np.add.at(me["fta"], (r, who), 2)
                    np.add.at(me["ftm"], (r, who), rng.binomial(2, pft[who]))
                live = live[~ft]
                three = rng.random(len(live)) < e["f3r"]
                miss = np.zeros(len(live), dtype=bool)
                for is3, att, made, share, pp in ((True, "fg3a", "fg3m", sh_fg3, p3), (False, "fg2a", "fg2m", sh_fg2, p2)):
                    m = three if is3 else ~three
                    r = live[m]
                    if not len(r):
                        continue
                    who = _pick(rng, share, len(r))
                    np.add.at(me[att], (r, who), 1)
                    ok = rng.random(len(r)) < pp[who]
                    np.add.at(me[made], (r[ok], who[ok]), 1)
                    a = r[ok][rng.random(ok.sum()) < sh["ast_rate"]]
                    np.add.at(me["ast"], (a, _pick(rng, sh_ast, len(a))), 1)
                    if not is3:
                        b = r[~ok][rng.random((~ok).sum()) < min(dsh["blk_per_miss2"], 0.9)]
                        np.add.at(op["blk"], (b, _pick(rng, d_blk, len(b))), 1)
                    miss[np.flatnonzero(m)[~ok]] = True
                r = live[miss]
                off = rng.random(len(r)) < e["oreb"]
                ro, rd = r[off], r[~off]
                ro_p = ro[rng.random(len(ro)) < sh["oreb_players"]]
                np.add.at(me["oreb"], (ro_p, _pick(rng, sh_oreb, len(ro_p))), 1)
                rd_p = rd[rng.random(len(rd)) < dsh["dreb_players"]]
                np.add.at(op["dreb"], (rd_p, _pick(rng, d_dreb, len(rd_p))), 1)
                live = ro
        pf = rng.poisson(sh["pf_per_game"] * scale)
        me["pf"] += rng.multinomial(pf, _share(s["rot"], "pf")).astype(np.int32)
    for me in out:
        me["pts"] = 2 * me["fg2m"] + 3 * me["fg3m"] + me["ftm"]
    return out


def simulate_game(m: M.Matchup, prof: M.Profiles, season: str, before: pd.Timestamp, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    sides = []
    for side, team in (("home", m.home), ("away", m.away)):
        rot = rotation(season, team, before)
        e = _expect(m, side, prof, team, rot)
        w = rot["exp_min"].to_numpy()
        base2 = float((w * rot["fg2a"] * rot["p_fg2"]).sum() / (w * rot["fg2a"]).sum())
        base3 = float((w * rot["fg3a"] * rot["p_fg3"]).sum() / (w * rot["fg3a"]).sum())
        sides.append({"team": team, "side": side, "rot": rot, "e": e, "sh": team_shares(season, team, before),
                      "poss_exp": m.pace, "pft": np.clip(rot["p_ft"].to_numpy(), 0.3, 0.98),
                      "p2": np.clip(rot["p_fg2"].to_numpy() * e["p2"] / base2, 0.05, 0.95),
                      "p3": np.clip(rot["p_fg3"].to_numpy() * e["p3"] / base3, 0.02, 0.9)})
    # tune the shooting so each team's average points match the model (pilot runs, then rescale)
    for _ in range(2):
        pilot = _play(np.random.default_rng(seed + 1), 3000, np.ones(3000), sides)
        for i, s in enumerate(sides):
            b = pilot[i]
            fg_pts = (2 * b["fg2m"] + 3 * b["fg3m"]).sum(1).mean()
            ft_pts = b["ftm"].sum(1).mean()
            c = (m.pts[s["side"]] - ft_pts) / fg_pts
            s["p2"] = np.clip(s["p2"] * c, 0.05, 0.95)
            s["p3"] = np.clip(s["p3"] * c, 0.02, 0.9)
    pace = np.clip(rng.normal(m.pace, PACE_SD, RUNS), 55, 100)
    box = _play(rng, RUNS, pace / m.pace, sides)
    keys = [k for k in box[0] if not k.startswith("_")]
    mins = [np.repeat(s["rot"]["exp_min"].to_numpy()[None, :], RUNS, 0) for s in sides]
    ot = np.zeros(RUNS, dtype=int)
    for _ in range(6):  # overtimes until every run has a winner
        tied = box[0]["pts"].sum(1) == box[1]["pts"].sum(1)
        if not tied.any():
            break
        idx = np.flatnonzero(tied)
        extra = _play(rng, len(idx), pace[idx] / m.pace / 8, sides)
        for i in range(2):
            for k in keys:
                box[i][k][idx] += extra[i][k]
            mins[i][idx] += sides[i]["rot"]["exp_min"].to_numpy() / 8
        ot[idx] += 1
    hp, ap = box[0]["pts"].sum(1), box[1]["pts"].sum(1)
    still = hp == ap  # vanishingly rare: settle with a free throw
    hp = hp + (still & (rng.random(RUNS) < 0.5))
    ap = ap + (still & (hp == ap))
    teams = []
    for i, s in enumerate(sides):
        rot, b = s["rot"], box[i]
        b["reb"] = b["oreb"] + b["dreb"]
        b["min"] = mins[i]
        pts_team = hp if i == 0 else ap
        top = b["pts"].argmax(1)
        players = []
        for j, r in rot.iterrows():
            players.append({"name": r["name"], "start": r["start"]} | {k: float(b[k][:, j].mean()) for k in SHOW}
                           | {"p20": float((b["pts"][:, j] >= 20).mean()), "top": float((top == j).mean())})
        tot = {k: float(b[k].sum(1).mean()) for k in SHOW if k != "min"}
        teams.append({"team": s["team"], "players": players, "tot": tot, "pts": pts_team})
    margin = hp - ap
    return {"home": teams[0], "away": teams[1], "p_home": float((margin > 0).mean()), "margin": margin,
            "ot": float((ot > 0).mean()), "hp": hp, "ap": ap}


def _hist(margin: np.ndarray, home: str, away: str) -> str:
    """Bars of the final margin in 5-point bins, home wins to the right."""
    edges = np.arange(-40, 45, 5)
    m = np.clip(margin, -39, 39)
    counts, _ = np.histogram(m, bins=edges)
    W, H, pad = 520, 120, 20
    bw = W / len(counts)
    top = counts.max() or 1
    bars = []
    for i, c in enumerate(counts):
        lo, hi = edges[i], edges[i + 1]
        h = (H - pad) * c / top
        cls = "up" if lo >= 0 else "down"
        who = home if lo >= 0 else away
        rng_ = f"{abs(hi) if lo < 0 else lo + 1}–{abs(lo) if lo < 0 else hi}" if lo != -40 and hi != 40 else (
            f"{abs(lo + 5)}+" if lo == -40 else f"{lo + 1}+")
        tip = f"{who} by {rng_}: {100 * c / len(margin):.1f}% of runs"
        bars.append(f'<g class="mark" tabindex="0" data-tip="{escape(tip)}"><rect class="hbar {cls}" x="{i * bw + 1:.1f}" '
                    f'y="{H - pad - h:.1f}" width="{bw - 2:.1f}" height="{h:.1f}"/></g>')
    labels = (f'<text x="0" y="{H - 4}">{escape(away)} by 40</text>'
              f'<text x="{W / 2}" y="{H - 4}" text-anchor="middle">0</text>'
              f'<text x="{W}" y="{H - 4}" text-anchor="end">{escape(home)} by 40</text>'
              f'<line class="zero" x1="{W / 2}" x2="{W / 2}" y1="0" y2="{H - pad}"/>')
    return (f'<svg class="chart margin-hist" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="Final margin over {RUNS:,} runs">{"".join(bars)}{labels}</svg>')


def _box(t: dict, names: dict) -> str:
    rows = []
    for p in t["players"]:
        rows.append([escape(p["name"]) + (" <small>S</small>" if p["start"] else ""), f"{p['min']:.0f}",
                     f"<strong>{p['pts']:.1f}</strong>", f"{p['reb']:.1f}", f"{p['ast']:.1f}", f"{p['stl']:.1f}",
                     f"{p['blk']:.1f}", f"{p['tov']:.1f}", f"{p['fg2m']:.1f}–{p['fg2a']:.1f}",
                     f"{p['fg3m']:.1f}–{p['fg3a']:.1f}", f"{p['ftm']:.1f}–{p['fta']:.1f}",
                     f"{100 * p['p20']:.0f}%", f"{100 * p['top']:.0f}%"])
    T = t["tot"]
    rows.append(["<strong>Team</strong>", "200", f"<strong>{T['pts']:.1f}</strong>", f"{T['reb']:.1f}", f"{T['ast']:.1f}",
                 f"{T['stl']:.1f}", f"{T['blk']:.1f}", f"{T['tov']:.1f}", f"{T['fg2m']:.1f}–{T['fg2a']:.1f}",
                 f"{T['fg3m']:.1f}–{T['fg3a']:.1f}", f"{T['ftm']:.1f}–{T['fta']:.1f}", "", ""])
    return R.html_table(["Player", "Min", "Pts", "Reb", "Ast", "Stl", "Blk", "TOV", "2PM–A", "3PM–A", "FTM–A",
                         "20+ pts", "Team top scorer"], rows, "l" + "r" * 12, cls="sortable simbox")


def render_simulation(season: str, seasons: list[str]) -> str | None:
    P = predict_round(season)
    if P is None:
        return None
    names = P["names"]
    summary, sections = [], []
    for x in P["games"]:
        g, m = x["g"], x["m"]
        seed = zlib.crc32(f"{season}-{g.game_code}".encode())
        S = simulate_game(m, P["prof"], season, P["before"], seed)
        hn, an = R.team_label(g.home_code, names), R.team_label(g.away_code, names)
        ph = S["p_home"]
        hp, ap = S["hp"], S["ap"]
        hm, am = hp.mean(), ap.mean()
        q = lambda a: f"{np.percentile(a, 10):.0f}–{np.percentile(a, 90):.0f}"
        gid = f"sim-{escape(str(g.game_code))}"
        summary.append([f'<a href="#{gid}">{escape(hn)} vs {escape(an)}</a>', f"{100 * ph:.0f}%", f"{hm:.0f}–{am:.0f}",
                        f"{100 * S['ot']:.1f}%", f"{100 * m.p_home:.0f}%"])
        best = max(S["home"]["players"] + S["away"]["players"], key=lambda p: p["pts"])
        sections.append(f"""
<section id="{gid}" class="simgame">
  <h2>{escape(hn)} vs {escape(an)}</h2>
  <p class="meta">{escape(_date(g.utc_date))} · {RUNS:,} runs</p>
  <div class="tiles">
    <div class="tile"><div class="tile-label">{escape(hn)} win</div><div class="tile-value">{100 * ph:.1f}%</div>
      <div class="tile-sub">{int(round(ph * RUNS)):,} of {RUNS:,} runs</div></div>
    <div class="tile"><div class="tile-label">{escape(an)} win</div><div class="tile-value">{100 * (1 - ph):.1f}%</div>
      <div class="tile-sub">{int(round((1 - ph) * RUNS)):,} of {RUNS:,} runs</div></div>
    <div class="tile"><div class="tile-label">Average score</div><div class="tile-value">{hm:.0f}–{am:.0f}</div>
      <div class="tile-sub">80% of runs: {q(hp)} and {q(ap)}</div></div>
    <div class="tile"><div class="tile-label">Overtime</div><div class="tile-value">{100 * S['ot']:.1f}%</div>
      <div class="tile-sub">of runs</div></div>
  </div>
  <figure><h3>Final margin</h3>{_hist(S['margin'], hn, an)}
    <figcaption>Share of runs by final margin, in 5-point bins. Top projected scorer: {escape(best['name'])},
    {best['pts']:.1f} points on average.</figcaption></figure>
  <h3>{escape(hn)}</h3>{_box(S['home'], names)}
  <h3>{escape(an)}</h3>{_box(S['away'], names)}
</section>""")
    table = R.html_table(["Game", "Home win (sim)", "Average score", "Overtime", "Home win (model)"], summary, "lrrrr")
    body = f"""
{R.tabs("Simulation", up="../", season=season)}
<header class="page-head">
  <h1>Round {P['round']} simulated</h1>
  <p class="meta">EuroLeague {R.season_label(season)} · every game played {RUNS:,} times ·
    from games through {(P['before'] - pd.Timedelta(days=1)):%Y-%m-%d}</p>
  <nav class="toc"><a href="#games">Games</a><a href="predictions.html">Predictions</a></nav>
</header>
<main>
<section id="games">
  <h2>Games</h2>
  <p class="lede">Each game is played {RUNS:,} times, possession counts, shots, makes, rebounds and the rest drawn
  for every player in the rotation. Box scores below are averages over all runs; 20+ pts and Top scorer are the
  share of runs in which it happened. Model win chances (from the predictions page) are shown for comparison:
  average scores match, but simulated games spread a little wider than real ones (possessions are drawn
  independently, with no slowing down in blowouts), so simulated favourites win a few points less often.</p>
  {table}
</section>
{''.join(sections)}
</main>
<footer>
  <p>Rotation: everyone who played in one of the team's last 3 games, with his average minutes over his last 5
  (scaled to 200). Player rates are per minute, weighted to recent games (half-life {PLAYER_HALF_LIFE} games) and
  shrunk towards the team's; shooting percentages are shrunk towards the team's and moved by the opponent's
  defense. Team pace, turnovers, rebounding and free-throw rate against this opponent come from the game model,
  and shooting is tuned so average points match the predictions page. Box scores leave out team rebounds.
  Injuries and rotation news are not included. Built from the official EuroLeague box scores by
  <code>python -m elstats refresh</code>.</p>
</footer>"""
    return R.page(f"Round {P['round']} simulation · EuroLeague {R.season_label(season)}", body, depth=1)
