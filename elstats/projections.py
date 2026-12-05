"""Season projections: ``site/<season>/projections.html``, the rest of the season played 10,000 times.

Every remaining regular-season game gets its expected margin from the game model (model.py, the
same one behind the predictions page), using each team's profile as of today. Each simulated
season then:

1. gives every team a strength shift drawn once for the whole season (``STRENGTH_SD`` points a
   game), because today's ratings are themselves uncertain and a team that is better than its
   numbers stays better;
2. plays each game as expected margin + the two shifts + game noise (``M.MARGIN_SD``);
3. ranks the final table by wins, then head-to-head wins among the tied teams, then point
   difference (the EuroLeague breaks ties by head-to-head first);
4. plays the play-in (7 v 8, the loser against the winner of 9 v 10), best-of-five playoff series
   (1 v 8, 2 v 7, 3 v 6, 4 v 5, games 1, 2 and 5 at the higher seed) and a Final Four on a neutral
   court.

Counting how often each team lands where gives the projected standings and the odds.
"""
from __future__ import annotations

import zlib
from html import escape

import numpy as np
import pandas as pd

from . import availability as AV
from . import model as M
from . import report as R

SIMS = 10_000
STRENGTH_SD = 3.0  # points per game


def _profiles(season: str) -> M.Profiles:
    seasons = [s for s in (f"E{int(season[1:]) - 1}", season) if s in R.available_seasons()]
    g = R.load("games", season)
    todo = g[~g["played"]]
    cut = pd.to_datetime(todo["utc_date"], utc=True).min().floor("D") if len(todo) else pd.Timestamp.now(tz="UTC")
    return M.profiles(M.team_games(seasons), season, cut)


def simulate(season: str, sims: int = SIMS, seed: int | None = None) -> dict | None:
    """Run the season ``sims`` times. None when the regular season is over or not yet scheduled."""
    g = R.load("games", season)
    rs = g[(g["phase"] == "RS") & g["home_code"].notna() & g["away_code"].notna()]
    todo = rs[~rs["played"]]
    if todo.empty:
        return None
    done = rs[rs["played"]]
    teams = sorted(set(rs["home_code"]) | set(rs["away_code"]))
    n = len(teams)
    ix = {t: i for i, t in enumerate(teams)}
    prof = _profiles(season)
    missing = [t for t in teams if t not in prof.teams]
    if missing:
        return None
    # expected margins: home court, and neutral (Final Four)
    MH = np.zeros((n, n)); MN = np.zeros((n, n))
    for a in teams:
        for b in teams:
            if a != b:
                MH[ix[a], ix[b]] = M.matchup(prof, a, b).margin
                MN[ix[a], ix[b]] = M.matchup(prof, a, b, neutral=True).margin
    seed = seed if seed is not None else zlib.crc32(f"{season}-{len(done)}".encode())  # same data, same numbers
    rng = np.random.default_rng(seed)

    # played games, fixed
    w0 = np.zeros(n, int); pd0 = np.zeros(n); h2h0 = np.zeros((n, n), int)
    for r in done.itertuples():
        h, a, m = ix[r.home_code], ix[r.away_code], int(r.home_score) - int(r.away_score)
        win, lose = (h, a) if m > 0 else (a, h)
        w0[win] += 1; h2h0[win, lose] += 1; pd0[h] += m; pd0[a] -= m
    hi = np.array([ix[t] for t in todo["home_code"]]); ai = np.array([ix[t] for t in todo["away_code"]])
    base = MH[hi, ai].copy()
    # known absences (availability.py) only change the next round's games: by later rounds most
    # players are back, and the team profiles will have caught up with the rest
    first = todo.sort_values("utc_date").iloc[0]
    nxt = ((todo["phase"] == first["phase"]) & (todo["round"] == first["round"])).to_numpy()
    out = AV.absences(season, pd.to_datetime(todo["utc_date"], utc=True).min().floor("D"))
    cost = np.array([sum(a.cost for a in out.get(t, [])) for t in teams])
    base[nxt] -= cost[hi[nxt]] - cost[ai[nxt]]
    shift = rng.normal(0, STRENGTH_SD, (sims, n))
    margin = base + shift[:, hi] - shift[:, ai] + rng.normal(0, M.MARGIN_SD, (sims, len(base)))
    home_won = margin > 0
    wins = np.tile(w0, (sims, 1)).astype(float)
    np.add.at(wins.T, hi, home_won.T)
    np.add.at(wins.T, ai, ~home_won.T)
    pdiff = np.tile(pd0, (sims, 1))
    np.add.at(pdiff.T, hi, margin.T)
    np.add.at(pdiff.T, ai, -margin.T)
    games = len(rs) * 2 // n

    pos = np.zeros((n, n), int)        # team x final position
    ff = np.zeros(n, int); title = np.zeros(n, int); po = np.zeros(n, int)
    noise = lambda k: rng.normal(0, M.MARGIN_SD, k)  # noqa: E731
    for s in range(sims):
        W, PD, sh = wins[s], pdiff[s], shift[s]
        # head-to-head between tied teams, from the real and this simulation's games
        H = h2h0.copy()
        hw = home_won[s]
        np.add.at(H, (hi[hw], ai[hw]), 1)
        np.add.at(H, (ai[~hw], hi[~hw]), 1)
        order = sorted(range(n), key=lambda t: (-W[t], 0, -PD[t]))
        table = []
        k = 0
        while k < n:  # rank each group of teams level on wins by their games against each other
            j = k
            while j < n and W[order[j]] == W[order[k]]:
                j += 1
            grp = order[k:j]
            if len(grp) > 1:
                grp = sorted(grp, key=lambda t: (-sum(H[t, u] for u in grp), -PD[t]))
            table += grp
            k = j
        for p, t in enumerate(table):
            pos[t, p] += 1
        # play-in and playoffs
        def game(home, away, neutral=False):
            m = (MN if neutral else MH)[home, away] + sh[home] - sh[away] + noise(1)[0]
            return (home, away) if m > 0 else (away, home)
        s7, s8, s9, s10 = table[6:10]
        w78, l78 = game(s7, s8)
        w910, _ = game(s9, s10)
        w8, _ = game(l78, w910)
        seeds = table[:6] + [w78, w8]
        for t in seeds:
            po[t] += 1
        winners = []
        for a, b in ((0, 7), (3, 4), (1, 6), (2, 5)):  # bracket order: 1/8 meets 4/5, 2/7 meets 3/6
            top, low = seeds[a], seeds[b]
            wt = wl = 0
            for gno in range(5):
                home, away = (top, low) if gno in (0, 1, 4) else (low, top)
                if game(home, away)[0] == top:
                    wt += 1
                else:
                    wl += 1
                if wt == 3 or wl == 3:
                    break
            winners.append(top if wt == 3 else low)
        for t in winners:
            ff[t] += 1
        f1, _ = game(winners[0], winners[1], neutral=True)
        f2, _ = game(winners[2], winners[3], neutral=True)
        champ, _ = game(f1, f2, neutral=True)
        title[champ] += 1

    names = dict(zip(g["home_code"], g["home_name"])) | dict(zip(g["away_code"], g["away_name"]))
    rows = []
    for t in teams:
        i = ix[t]
        rows.append({"code": t, "name": R.team_label(t, names), "w": int(w0[i]),
                     "l": int(((done["home_code"] == t) | (done["away_code"] == t)).sum() - w0[i]),
                     "proj_w": wins[:, i].mean(), "proj_l": games - wins[:, i].mean(),
                     "w10": np.percentile(wins[:, i], 10), "w90": np.percentile(wins[:, i], 90),
                     "avg_pos": (pos[i] * np.arange(1, n + 1)).sum() / sims,
                     "top6": pos[i, :6].sum() / sims, "top10": pos[i, :10].sum() / sims,
                     "playoffs": po[i] / sims, "ff": ff[i] / sims, "title": title[i] / sims,
                     "pos": pos[i] / sims})
    rows.sort(key=lambda r: (r["avg_pos"]))
    return {"teams": rows, "sims": sims, "games": games, "left": len(todo), "played": len(done),
            "round": int(done["round"].max()) if len(done) else 0, "n": n}


# --------------------------------------------------------------------------
# page
# --------------------------------------------------------------------------
def _p(x: float) -> str:
    if x <= 0:
        return "–"
    if x < 0.01:
        return "&lt;1%"
    if x > 0.995 and x < 1:
        return "&gt;99%"
    return f"{100 * x:.0f}%"


def _cell(x: float) -> str:
    """A table cell shaded by probability (0 = none, 1 = full accent)."""
    a = min(1.0, x) * 0.85
    style = f' style="background: color-mix(in srgb, var(--accent) {a * 100:.0f}%, transparent)"' if x >= 0.005 else ""
    ink = " pj-strong" if x >= 0.5 else ""
    return f'<td class="num pj{ink}"{style}>{_p(x)}</td>'


def render_projections(season: str, seasons: list[str]) -> str | None:
    S = simulate(season)
    if S is None:
        return None
    head = ("<tr><th scope='col'>Team</th><th class='num' scope='col'>Now</th><th class='num' scope='col' "
            "title='Average final record over the simulations'>Projected</th><th class='num' scope='col' "
            "title='80% of simulations end in this range of wins'>Wins range</th><th class='num' scope='col'>Avg. place</th>"
            "<th class='num' scope='col' title='Finish 1st to 6th: straight to the playoffs'>Top 6</th>"
            "<th class='num' scope='col' title='Finish 1st to 10th: at least the play-in'>Top 10</th>"
            "<th class='num' scope='col' title='Reach the playoffs, directly or through the play-in'>Playoffs</th>"
            "<th class='num' scope='col'>Final Four</th><th class='num' scope='col'>Title</th></tr>")
    body_rows = []
    for t in S["teams"]:
        body_rows.append(
            f"<tr><td><a href='team-{t['code']}.html'>{escape(t['name'])}</a></td><td class='num'>{t['w']}–{t['l']}</td>"
            f"<td class='num'>{t['proj_w']:.1f}–{t['proj_l']:.1f}</td><td class='num'>{t['w10']:.0f}–{t['w90']:.0f}</td>"
            f"<td class='num'>{t['avg_pos']:.1f}</td>" + _cell(t["top6"]) + _cell(t["top10"]) + _cell(t["playoffs"])
            + _cell(t["ff"]) + _cell(t["title"]) + "</tr>")
    odds = (f"<div class='table-wrap'><table class='sortable'><thead>{head}</thead>"
            f"<tbody>{''.join(body_rows)}</tbody></table></div>")
    n = S["n"]
    pos_head = "<tr><th scope='col'>Team</th>" + "".join(
        f"<th class='num pj-pos{' pj-po' if k <= R.DIRECT_PLAYOFF else ' pj-pi' if k <= R.PLAY_IN else ''}' scope='col'>{k}</th>"
        for k in range(1, n + 1)) + "</tr>"
    pos_rows = "".join(f"<tr><td>{escape(t['name'])}</td>" + "".join(_cell(x) for x in t["pos"]) + "</tr>" for t in S["teams"])
    grid = f"<div class='table-wrap'><table class='pj-grid'><thead>{pos_head}</thead><tbody>{pos_rows}</tbody></table></div>"
    body = f"""
{R.tabs("Projections", up="../", season=season)}
<header class="page-head">
  <h1>Season projections <span class="muted">{R.season_label(season)}</span></h1>
  <p class="meta">After round {S['round']} · {S['left']} regular-season games left · the rest of the season simulated
  {S['sims']:,} times</p>
  <nav class="toc"><a href="#odds">Odds</a><a href="#places">Final places</a></nav>
</header>
<main>
<section id="odds">
  <h2>Projected standings and odds</h2>
  <p class="lede">Teams in order of their average final place. Top 6 go straight to the playoffs, 7th to 10th play the
  play-in, and the four playoff winners meet at the Final Four. Click a column to sort.</p>
  {odds}
</section>
<section id="places">
  <h2>Final places</h2>
  <p class="lede">How often each team finished in each place of the regular season. Darker means more often.</p>
  <div class="legend"><span><i class="sw zone-po"></i>Playoffs (1–{R.DIRECT_PLAYOFF})</span>
  <span><i class="sw zone-pi"></i>Play-in ({R.DIRECT_PLAYOFF + 1}–{R.PLAY_IN})</span></div>
  {grid}
</section>
</main>
<footer>
  <p>Each remaining game's expected margin comes from the prediction model (team form weighted by recency, home court,
  ratings and style matchups, see the Predictions page), with today's team profiles. In each simulated season every team
  also gets a strength shift drawn once (standard deviation {STRENGTH_SD:g} points a game), since today's ratings are
  uncertain, and every game adds noise with a {M.MARGIN_SD}-point standard deviation. Ties in wins are broken by
  head-to-head wins among the tied teams, then point difference. Play-in: 7 v 8 (winner is 7th), the loser hosts the
  winner of 9 v 10 for 8th. Playoffs: best of five, games 1, 2 and 5 at the higher seed. Final Four on a neutral court.
  Known absences (see the Predictions page) lower a team's chances in the next round's games only. Built by <code>python -m elstats refresh</code>.</p>
</footer>"""
    return R.page(f"Season projections · EuroLeague {R.season_label(season)}", body, depth=1)
